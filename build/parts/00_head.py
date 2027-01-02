#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
otp - a one-time password server: RADIUS, TOTP and the enrolment of tokens,
in one Python file.

A VPN concentrator asks over RADIUS whether somebody may come in. otp answers:
it checks the six digits against the token the person enrolled, looks the
person up in Active Directory, holds them against the groups the realm asks
for, and says yes or no - with the reasons written down, every one of them,
and sent on to isemon in the very shape isemon already reads from a token
server.

Everything is here: the RADIUS server, the token arithmetic (RFC 4226 / 6238),
the QR codes the phones scan, the one-off recovery codes, Active Directory over
LDAP, the database, the JSON API the web pages ask and the command line. The
web pages (PHP) only relay to the API; they hold nothing and decide nothing.

    otp --status              what it is doing, in one screen
    otp --tokens              who has a token
    otp --enroll NAME         make one, and show the QR code in the terminal
    otp --radtest NAME CODE   ask this server the way the VPN does
    otp --log                 the RADIUS requests, newest first
    otp --help                all of it

With nothing at all on the command line it runs the daemon in the foreground.

The Python standard library and nothing else, except the driver of a database
server where one is chosen instead of the file on this machine.
"""
from __future__ import annotations

import argparse
import base64
import bisect
import calendar
import binascii
import collections
import contextlib
import errno
import getpass
import hashlib
import heapq
import hmac
import html

import io
import ipaddress
import json
import math
import os
import queue
import random
import re
import secrets
import select

import shutil
import signal
import smtplib
import socket

import sqlite3
import ssl
import string
import struct
import subprocess
import sys
import tempfile
import unicodedata

import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# No proxy from the environment (1.0.201): http_proxy, https_proxy and the like
# in /etc/environment or a shell are not for otp - the proxy is for the updates
# only (Settings → Proxy, handed over by itself). Gone before anything opens a
# connection, and from what otp runs too (smbclient, nsupdate, openssl…), so a
# proxy never stands between RADIUS, the VIP address's check, ACME or SMS and
# what they ask.
for _pk in ('http_proxy', 'https_proxy', 'ftp_proxy', 'all_proxy', 'no_proxy',
            'HTTP_PROXY', 'HTTPS_PROXY', 'FTP_PROXY', 'ALL_PROXY', 'NO_PROXY'):
    os.environ.pop(_pk, None)

__version__ = '1.0.380'
# The oldest version this one may go back to (1.0.143): one that reads what
# this one writes into the database and config.json the same, and has every
# security fix that matters. Raised whenever a version writes something an
# older one would misread, or fixes a hole an older one has. install.sh keeps
# the highest of these in a file of root's (downgrade-floor); each node keeps
# its own in the database.
# 1.0.226: 1.0.224 - names of tokens in one form of their letters (an older version finds a
# name sent decomposed no more), and one person never signed in as another.
# 1.0.249: 1.0.249 - holes of the root helper fixed in 1.0.248 and 1.0.249 (a report written
# through a link, PostgreSQL's files read through one, a FIFO): the otp account could have root put
# a signed older version in, and with it the hole.
# 1.0.252: 1.0.252 - holes of the root helper fixed in 1.0.252 (pg_hba.conf as whatever answered on
# PostgreSQL's socket named it - /etc/shadow too) and the admin's second step guessed without end.
# 1.0.280: 1.0.278 - root wrote pg_hba.conf through a link, a CRL's address of anybody's certificate was
# fetched before its chain was checked, any text could be put on the sign-in page as a refusal.
DOWNGRADE_FLOOR = '1.0.278'

# ---------------------------------------------------------------------------
# Paths and defaults
# ---------------------------------------------------------------------------
CONFIG_FILE = Path(os.environ.get('OTP_CONFIG', '/etc/otp/config.json'))
STATE_DIR = Path(os.environ.get('OTP_STATE', '/var/lib/otp'))
DB_FILE = STATE_DIR / 'otp.db'
BACKUP_DIR = STATE_DIR / 'backups'
RUN_DIR = Path(os.environ.get('OTP_RUN', '/run/otp'))
TOKEN_FILE = RUN_DIR / 'api-token'
LOG_DIR = Path(os.environ.get('OTP_LOGDIR', '/var/log/otp'))
SERVICE_USER = 'otp'
WEB_GROUP = 'otp-web'

# Who may do what on the administration pages. `tokenadmin` is the help
# desk: it may look at everything and look after people's tokens - make one,
# switch one off, give new recovery codes, take one away - and nothing else:
# no setting, no RADIUS client, no realm, no account.
ROLES_ALL = ('fulladmin', 'tokenadmin', 'readonly')
ROLE_WORDS = {'fulladmin': 'full admin', 'tokenadmin': 'token admin',
              'readonly': 'read only'}

DEFAULTS = {
    # --- the RADIUS server ------------------------------------------------
    'radius_bind': '0.0.0.0',
    'radius_auth_port': 1812,
    'radius_acct_port': 1813,
    'radius_status_server': 1,
    'radius_reply_ma': 1,
    'radius_dup_window_s': 30,
    'radius_workers': 16,
    'radius_unknown_log': 1,
    'radius_reject_delay_ms': 0,
    'radius_reject_reason': 0,
    'radius_ma_sticky': 1,
    # --- sign-in protection (1.0.137) ----------------------------------------
    'radius_guard': 0,
    # Wrong directory passwords per person on the pages, for the whole cluster (1.0.230): 0 -
    # no cap of its own, as until now (the counts of each sign-in, on each node).
    'dir_pw_tries': 0,
    'dir_pw_window_min': 30,
    'radius_guard_tries': 20,
    'radius_guard_names': 5,
    'radius_guard_window_min': 15,
    'radius_guard_block_min': 30,
    'radius_guard_trusted': '',
    'net_confirm_min': 10,
    'fw_confirm_min': 5,
    'web_proxy': 0,
    'web_proxy_from': '',
    'web_proxy_header': 'X-Forwarded-For',
    'web_proxy_recursive': 1,
    # The balancer's own port on each node (1.0.259): the enrolment pages only. 0: none, as before.
    'web_proxy_port': 0,
    # --- the tokens ---------------------------------------------------------
    'totp_issuer': 'OTP',
    'totp_label': '{user}',
    'totp_digits': 6,
    'totp_period': 30,
    'totp_algorithm': 'SHA1',
    'totp_window': 1,
    'admin_show_key': 1,
    # A token taken away waits in the trash this many days, to be put back (1.0.344); 0 - taken
    # away for good at once, as until now.
    'token_trash_days': 30,
    # How often each token owner's account is looked at in the directory (1.0.344), in hours:
    # in the background, at most 10 a second, a directory not answering left be. 0: never.
    'dir_check_hours': 4,
    # Looked at by itself at all (1.0.352): off, only Look now on the Tokens page looks.
    'dir_check': 1,
    'high_security': 0,
    # Root's actions only from rows of the database otp signed (1.0.231): a setting of this
    # node's config.json, never of the database. 0 - as until now.
    'db_guard': 0,
    'totp_disallow_reuse': 1,
    # --- upgrades from the web (1.0.123) ----------------------------------
    'upgrade_check': 1,
    'upgrade_downgrade': 0,
    'upgrade_url': 'https://github.com/falco81/OTP/tree/main/release',
    'rate_limit_tries': 3,
    'lockout_after': 10,
    'lockout_min': 15,
    'rate_limit_s': 30,
    'scratch_count': 5,
    'scratch_digits': 8,
    'token_names_case': 'lower',
    'names_czsk_letters': 0,
    'names_any_letters': 0,
    # --- the enrolment pages -------------------------------------------------
    'portal': 1,
    'portal_title': '',
    'portal_realm': '',
    'default_realm': '',
    'portal_hint': '',
    'portal_who': 'realm_groups',
    'portal_groups': '',
    # A one-time code before the first token (1.0.228): off - as until now.
    'portal_first_code': 'off',
    # Where its SMS may go (1.0.255): '' - the mobile number as the directory's card reads it
    # (mobile, telephoneNumber unless changed there), as until now.
    'portal_first_sms_attr': '',
    'portal_confirm': 1,
    'portal_reissue': 1,
    'portal_show_secret': 1,
    'portal_scratch': 1,
    'portal_codes_view': 0,
    'portal_session_min': 15,
    'portal_help': '',
    # Signed in by a load balancer or WAF in front (1.0.239): NetScaler, F5 - off by default.
    'portal_sso': 0,
    'portal_sso_from': '',
    'portal_sso_header': 'X-Otp-User',
    'portal_sso_key': '',
    'portal_sso_logout': '',
    'portal_tries': 5,
    'portal_wait_min': 15,
    # --- the administration pages -------------------------------------------
    'session_hours': 12,
    'session_idle_min': 120,
    'login_tries': 5,
    'login_wait_min': 15,
    'admin_directory': '',
    'admin_group_full': '',
    'admin_group_token': '',
    'admin_group_readonly': '',
    # --- signing in to these pages with Windows (Kerberos, SPNEGO) (1.0.274): off --
    'admin_kerberos': 0,
    'admin_kerberos_auto': 0,
    'admin_kerberos_realm': '',
    'admin_password_off': 0,
    # --- signing in to these pages with a client certificate (1.0.275): off --------
    'admin_cert': 0,
    'admin_cert_auto': 0,
    'admin_cert_port': 8443,
    'admin_cert_map': 'compat',
    'admin_cert_crl': 1,
    'admin_cert_crl_ldap': 0,
    'admin_cert_ocsp': 'off',
    'admin_cert_ocsp_url': '',
    # The card (or the YubiKey) a sign-in with a certificate was made with, watched while the pages are
    # open (1.0.285): off - nothing changes, nginx is written as before.
    'admin_cert_card': 'off',
    'admin_cert_card_s': 15,
    'admin_cert_card_grace_s': 30,
    # A browser whose checks have never once found the card (1.0.286): an iPad's Safari signs nothing
    # in the background - allow: that sign-in is not watched (said in the events); signout: as a card out.
    'admin_cert_card_unable': 'allow',
    # --- a second step for the administration (1.0.125) -------------------
    'admin_2fa': 0,
    'admin_2fa_app': 1,
    'admin_2fa_mail': 1,
    'admin_2fa_sms': 1,
    # A passkey as the second step (1.0.254): Face ID, Touch ID, Windows Hello - off until set.
    'admin_2fa_passkey': 0,
    # --- isemon ---------------------------------------------------------------
    'isemon': 0,
    'isemon_targets': '',
    'isemon_hostname': '',
    'isemon_detail': 1,
    'isemon_events': 0,
    'isemon_max_bytes': 1800,
    'isemon_ca': '',
    # --- Prometheus (1.0.173) ----------------------------------------------------
    'metrics': 0,
    'ssh_gate_port': 18129,
    'metrics_token': '',
    'metrics_from': '',
    # --- SNMPv3 (1.0.182) ------------------------------------------------------
    'snmp': 0,
    'snmp_port': 161,
    'snmp_bind': '',
    'snmp_from': '',
    'snmp_user': '',
    'snmp_auth': 'SHA-256',
    'snmp_auth_pass': '',
    'snmp_priv': 'AES-128',
    'snmp_priv_pass': '',
    'snmp_contact': '',
    'snmp_location': '',
    'snmp_traps': 0,
    'snmp_trap_to': '',
    'isemon_verify': 1,
    'isemon_mtls': 0,
    'ship_files': 1,
    # --- sending mail (1.0.20) ----------------------------------------------
    'mail_mode': 'off',
    'smtp_host': '',
    'smtp_port': 0,
    'smtp_security': 'starttls',
    'smtp_auth': 'auto',
    'smtp_user': '',
    'smtp_password': '',
    'smtp_verify': 1,
    'smtp_timeout_s': 20,
    'mail_from': '',
    'mail_from_name': '',
    'mail_reply_to': '',
    'mail_helo': '',
    'mail_direct_port': 25,
    'mail_direct_tls': 'if-offered',
    'mail_dns': '',
    'mail_lang': 'cs',
    'mail_codes': 1,
    'mail_retry_hours': 24,
    'mail_keep_days': 14,
    # --- codes sent by mail or SMS (1.0.76) -------------------------------------
    'code_digits': 6,
    'code_ttl_s': 300,
    'code_tries': 3,
    'code_send_max': 5,
    'code_send_window_min': 15,
    'code_lang': '',
    'code_mail_fmt': 'html',
    'sms_mode': 'off',
    'sms_url': '',
    'sms_method': 'POST',
    'sms_body': '',
    'sms_headers': '',
    'sms_token': '',
    'sms_spool_dir': '/var/spool/sms/outgoing',
    'sms_prefix': '+420',
    'sms_ok_status': '',
    # Teltonika (TRB140 and its kin, RutOS), as zigmon speaks to it (1.0.81).
    'sms_tel_host': '',
    'sms_tel_https': 1,
    'sms_tel_verify': 0,
    'sms_tel_user': 'admin',
    'sms_tel_password': '',
    'sms_tel_api': 'rest',
    'sms_tel_modem': '',
    'sms_plain': 1,
    # --- keeping things -------------------------------------------------------
    'retain_radius_days': 180,
    'retain_otp_days': 180,
    'retain_events_days': 365,
    'backup_daily': 1,
    'backup_keep': 14,
    'backup_at': '03:30',
    # --- backups to another machine (1.0.109) -------------------------------------
    'rbackup': 0,
    'rbackup_at': '04:15',
    'rbackup_every': 'daily',
    'rbackup_day': 7,
    'rbackup_keep': 30,
    'rbackup_keep_days': 0,
    'rbackup_verify': 'off',
    'rbackup_password': '',
    # --- alerts by mail, and the report (1.0.162) -----------------------------
    'alerts': 0,
    'alerts_to': '',
    'alerts_delay_min': 5,
    'alerts_repeat_h': 24,
    'alerts_resolved': 1,
    'alerts_nodes': 1,
    'alerts_db': 1,
    'alerts_vrrp': 1,
    'alerts_backup': 1,
    'alerts_cert_days': 21,
    'alerts_disk_pct': 85,
    'alerts_time': 1,
    'alerts_updates': 1,
    'alerts_dir': 1,
    'alerts_sms': 1,
    'alerts_guard': 0,
    # Everything the nodes see, mailed (1.0.242).
    'alerts_shipping': 1,
    'alerts_snmp': 1,
    'alerts_acme': 1,
    'alerts_upgrade': 1,
    'alerts_trial': 1,
    'alerts_dbguard': 1,
    'alerts_mailq': 1,
    'alerts_split': 1,
    'alerts_clock': 1,
    'alerts_repl_behind_mb': 0,
    'alerts_selinux': 0,
    'alerts_hisec': 0,
    'alerts_sso': 0,
    'alerts_url': '',
    'alerts_lang': '',
    'report_lang': '',
    'report': 0,
    'report_to': '',
    'report_every': 'weekly',
    'report_day': '1',
    'report_at': '07:30',
    # --- the directory report (1.0.352): the token owners' accounts ----------
    'dirrep': 0,
    'dirrep_to': '',
    'dirrep_every': 'weekly',
    'dirrep_day': '1',
    'dirrep_at': '07:45',
    'dirrep_missing': 1,
    'dirrep_disabled': 1,
    'dirrep_locked': 1,
    'dirrep_pw_expired': 1,
    'dirrep_expired': 1,
    'dirrep_pw_soon': 14,
    'dirrep_acct_soon': 14,
    'dirrep_idle': 90,
    'dirrep_unchecked': 1,
    'dirrep_quiet': 0,
    # --- updates and restarts on a schedule (1.0.164) ----------------------
    'osup_check': 0,
    'osup_check_at': '06:15',
    'osup_auto': 0,
    'osup_auto_what': 'security',
    'osup_auto_every': 'weekly',
    'osup_auto_day': '7',
    'osup_auto_at': '04:45',
    'osup_auto_reboot': 'auto',
    'power_auto': 0,
    'power_auto_every': 'weekly',
    'power_auto_day': '7',
    'power_auto_at': '05:40',
    'power_auto_needed': 1,
    'siem': 0,
    'siem_targets': '',
    'siem_format': 'json',
    'siem_events': 1,
    'siem_signins': 1,
    'siem_facility': 13,
    'siem_hostname': '',
    'siem_verify': 1,
    'siem_ca': '',
    'proxy': 0,
    'proxy_url': '',
    'proxy_user': '',
    'proxy_password': '',
    'proxy_no': 'localhost, 127.0.0.1, ::1',
    'proxy_update': 0,
    'proxy_os': 0,
    'proxy_acme': 0,
    'proxy_acme_dns': 0,
    'proxy_sms': 0,
    'logs_journal_mb': 0,
    'logs_journal_days': 0,
    'logs_keep': 30,
    'logs_max_mb': 200,
    'acme': 0,
    'acme_email': '',
    'acme_ca': 'letsencrypt',
    'acme_url': '',
    'acme_ca_pem': '',
    'acme_for': 'vip',
    'acme_node_name': '',
    'acme_days': 30,
    'acme_key': 'dual',
    'acme_account_key': 'ec',
    'acme_profile': '',
    'acme_challenge': 'http-01',
    'acme_dns': 'manual',
    'acme_dns_server': '',
    'acme_dns_zone': '',
    'acme_dns_tsig_name': '',
    'acme_dns_tsig_alg': 'hmac-sha256',
    'acme_dns_tsig_secret': '',
    'acme_dns_token': '',
    'acme_dns_url': '',
    'acme_dns_user': '',
    'acme_dns_key': '',
    'acme_dns_subdomain': '',
    'acme_desec_domain': '',
    'acme_desec_token': '',
    'acme_dns_alias': '',
    'acme_dns_wait': 30,
    'acme_resolvers': '',
    # --- the database ---------------------------------------------------------
    'db_engine': 'sqlite',
    'db_host': '',
    'db_port': 0,
    'db_name': 'otp',
    'db_user': 'otp',
    'db_password': '',
    'db_timeout_s': 10,
    'db_tls': '',
    'db_tls_ca': '',
    # --- this installation ----------------------------------------------------
    'node_name': '',
    'ha_mode': '',
    'ha_slot': 0,
    'ha_peer': '',
    'ha_peer_port': 5432,
    # When the two nodes lose each other (1.0.218, docs/split-brain.md).
    'split_mode': 'off',
    'split_prefer': '',
    'split_arbiter': '',
    'split_after_s': 20,
    'split_scratch': 0,
    'split_halve': 0,
    'split_freeze': 0,
    'split_report': 0,
    # A node put back to an older copy of its disk (1.0.360, docs/snapshots.md): warn only, or
    # also step aside until it is rebuilt (only while the other node answers).
    'revert_mode': 'warn',
    # The clocks and the health of the nodes (1.0.222, docs/clock-guard.md).
    'clock_mode': 'off',
    'clock_warn_s': 2,
    'clock_aside_s': 20,
    'clock_ref': '',
    'clock_codes': 0,
    'clock_beat': 0,
    'clock_locks': 0,
    'health_dir': 0,
    'ha_address': '',
    # The link to the other node's PostgreSQL, its own (1.0.104): set by the
    # High availability page's button, apart from Database → TLS.
    'ha_tls': '',
    'ha_tls_ca': '',
    'site_name': '',
    'ui_lang': 'cs',
    # The pages' look (1.0.365): classic, as they always were, or Spectro; and Spectro's colours.
    'ui_look': 'classic',
    'ui_theme': 'dark',
    # The performance meter in the header (1.0.253): off, nothing is read.
    'perf_meter': False,
    # This machine's PostgreSQL or MariaDB drawn as a database server (1.0.292, off: as before)
    'db_local_card': False,
    'api_port': 9861,
    'debug': False,
    'debug_radius': 1,
    'debug_ldap': 1,
    'debug_api': 0,
    'debug_codes': 1,
}

# The settings that are a database's own address. A database cannot hold the
# address of itself, so these live in config.json and are written there.
DB_KEYS = ('db_engine', 'db_host', 'db_port', 'db_name', 'db_user', 'db_password',
           'db_timeout_s', 'db_tls', 'db_tls_ca')

# ...and the name of this node of a cluster, which is this machine's own.
FILE_ONLY_KEYS = DB_KEYS + ('node_name', 'ha_mode', 'ha_slot', 'ha_peer', 'ha_peer_port',
                             'ha_address', 'ha_tls', 'ha_tls_ca', 'db_guard')

# Settings of one node of a cluster, not of the cluster (1.0.37): saved as
# `key@node` and read only by that node; without one it takes the cluster's.
# The address RADIUS listens on is this machine's own, and so are the port
# the pages ask the daemon on, the name it greets mail servers with, the
# name isemon files its lines under and the debug switches.
# The looks of the performance meter (1.0.253), kept with each account.
LOAD_LOOKS = ('graphs', 'pills', 'line', 'rings', 'off')
LOAD_PANELS = ('tiles', 'table', 'map', 'wide', 'off')

NODE_KEYS = ('radius_bind', 'radius_auth_port', 'radius_acct_port', 'api_port', 'mail_helo',
             'isemon_hostname', 'siem_hostname', 'acme_node_name', 'backup_daily', 'backup_at', 'backup_keep', 'debug',
             'debug_radius', 'debug_ldap', 'debug_api', 'debug_codes', 'snmp_bind',
             'split_arbiter', 'clock_ref')
# 1.0.67: the RADIUS ports (a node behind its own NAT, or a second instance),
# and its copies of the database - each node keeps its own on its own disk:
# when, whether, how many.


def this_node_name(conf=None):
    said = str((conf or CONFIG).get('node_name') or '').strip()
    return said or (socket.gethostname().split('.')[0] or 'otp')


METRICS_TOKEN_RE_HEAD = re.compile(r'^[A-Za-z0-9_.~+/=-]{24,200}\Z')
SECRET_KEYS = ('db_password', 'smtp_password', 'sms_token', 'sms_tel_password',
               'rbackup_password', 'proxy_password', 'acme_dns_tsig_secret', 'acme_dns_token',
               'acme_dns_key', 'acme_desec_token', 'metrics_token', 'snmp_auth_pass',
               'snmp_priv_pass', 'portal_sso_key')
# Secrets kept in the database, sealed with the key that seals the tokens.
SEALED_KEYS = ('smtp_password', 'sms_token', 'sms_tel_password', 'rbackup_password',
               'proxy_password', 'acme_dns_tsig_secret', 'acme_dns_token', 'acme_dns_key',
               'acme_desec_token', 'metrics_token', 'snmp_auth_pass', 'snmp_priv_pass',
               'portal_sso_key')

# Saved as a row even when equal to the default (1.0.238): what they were before tells "switched
# off" from "never switched on".
KEPT_OFF_KEYS = ('proxy_update', 'proxy_os', 'web_proxy', 'portal_sso', 'web_proxy_port', 'admin_cert')

# What each setting may be: a list of words, or the lowest and highest number.
TUNABLE = {
    'radius_auth_port': (1, 65535), 'radius_acct_port': (0, 65535),
    'radius_status_server': (0, 1), 'radius_reply_ma': (0, 1),
    'radius_dup_window_s': (0, 600), 'radius_workers': (1, 256),
    'radius_unknown_log': (0, 1), 'radius_reject_delay_ms': (0, 10000),
    'totp_digits': (6, 8), 'totp_period': (15, 120),
    'totp_algorithm': ('SHA1', 'SHA256', 'SHA512'),
    'totp_window': (0, 10), 'admin_show_key': (0, 1), 'token_trash_days': (0, 3650), 'dir_check_hours': (0, 168), 'dir_check': (0, 1), 'high_security': (0, 1), 'db_guard': (0, 1), 'totp_disallow_reuse': (0, 1),
    'upgrade_check': (0, 1), 'upgrade_downgrade': (0, 1),
    'rate_limit_tries': (0, 100), 'rate_limit_s': (1, 86400),
    'lockout_after': (0, 1000), 'lockout_min': (1, 10080),
    'radius_reject_reason': (0, 1), 'radius_ma_sticky': (0, 1),
    'radius_guard': (0, 1), 'radius_guard_tries': (2, 10000), 'radius_guard_names': (0, 1000),
    'dir_pw_tries': (0, 100), 'dir_pw_window_min': (1, 1440),
    'radius_guard_window_min': (1, 1440), 'radius_guard_block_min': (1, 10080),
    'net_confirm_min': (0, 120), 'fw_confirm_min': (0, 120),
    'web_proxy': (0, 1), 'web_proxy_recursive': (0, 1), 'portal_sso': (0, 1),
    'web_proxy_port': (0, 65535),
    'scratch_count': (0, 20), 'scratch_digits': (6, 12),
    'token_names_case': ('lower', 'as-typed'),
    'names_czsk_letters': (0, 1),
    'names_any_letters': (0, 1),
    'portal': (0, 1), 'portal_who': ('realm_groups', 'groups', 'anyone'),
    'portal_first_code': ('off', 'mail', 'sms', 'sms_mail', 'mail_sms'),
    'portal_confirm': (0, 1), 'portal_reissue': (0, 1), 'portal_show_secret': (0, 1),
    'portal_scratch': (0, 1), 'portal_codes_view': (0, 1), 'portal_session_min': (1, 240),
    'portal_tries': (1, 100), 'portal_wait_min': (1, 1440),
    'session_hours': (1, 168), 'session_idle_min': (5, 1440),
    'login_tries': (1, 100), 'login_wait_min': (1, 1440),
    'admin_kerberos': (0, 1), 'admin_kerberos_auto': (0, 1), 'admin_password_off': (0, 1),
    'admin_cert': (0, 1), 'admin_cert_auto': (0, 1), 'admin_cert_port': (1025, 65535), 'admin_cert_map': ('compat', 'strong', 'upn'),
    'admin_cert_crl': (0, 1), 'admin_cert_crl_ldap': (0, 1),
    'admin_cert_ocsp': ('off', 'first', 'only', 'both'),
    'admin_cert_card': ('off', 'signout', 'grace'), 'admin_cert_card_s': (5, 300),
    'admin_cert_card_grace_s': (5, 600), 'admin_cert_card_unable': ('allow', 'signout'),
    'admin_2fa': (0, 1), 'admin_2fa_app': (0, 1), 'admin_2fa_mail': (0, 1), 'admin_2fa_sms': (0, 1), 'admin_2fa_passkey': (0, 1),
    'isemon': (0, 1), 'isemon_detail': (0, 1), 'isemon_events': (0, 1),
    'isemon_verify': (0, 1), 'isemon_mtls': (0, 1), 'metrics': (0, 1),
    'ssh_gate_port': (1025, 65535),
    'snmp': (0, 1), 'snmp_port': (1, 65535), 'snmp_auth': ('SHA-256', 'SHA-512', 'SHA-1'),
    'snmp_priv': ('AES-128', 'AES-256'), 'snmp_traps': (0, 1),
    'isemon_max_bytes': (480, 65000), 'ship_files': (0, 1),
    'retain_radius_days': (0, 36500), 'retain_otp_days': (0, 36500),
    'retain_events_days': (0, 36500), 'backup_daily': (0, 1), 'backup_keep': (1, 365),
    'rbackup': (0, 1), 'rbackup_every': ('daily', 'weekly'), 'rbackup_day': (1, 7),
    'rbackup_keep': (1, 1000), 'rbackup_keep_days': (0, 3650),
    'rbackup_verify': ('off', 'after', 'weekly'),
    'alerts': (0, 1), 'alerts_delay_min': (0, 120), 'alerts_repeat_h': (0, 168),
    'alerts_resolved': (0, 1), 'alerts_nodes': (0, 1), 'alerts_backup': (0, 1),
    'alerts_db': (0, 1), 'alerts_vrrp': (0, 1),
    'alerts_cert_days': (0, 120), 'alerts_disk_pct': (0, 99), 'alerts_time': (0, 1),
    'alerts_updates': (0, 1), 'alerts_dir': (0, 1), 'alerts_sms': (0, 1), 'alerts_guard': (0, 1),
    'alerts_shipping': (0, 1), 'alerts_snmp': (0, 1), 'alerts_acme': (0, 1), 'alerts_upgrade': (0, 1), 'alerts_trial': (0, 1), 'alerts_dbguard': (0, 1), 'alerts_mailq': (0, 1), 'alerts_split': (0, 1), 'alerts_clock': (0, 1), 'alerts_repl_behind_mb': (0, 100000), 'alerts_selinux': (0, 1), 'alerts_hisec': (0, 1), 'alerts_sso': (0, 1),
    'report': (0, 1), 'report_every': ('daily', 'weekly', 'monthly'),
    'report_day': ('1', '2', '3', '4', '5', '6', '7'),
    'dirrep': (0, 1), 'dirrep_every': ('daily', 'weekly', 'monthly'),
    'dirrep_day': ('1', '2', '3', '4', '5', '6', '7'),
    'dirrep_missing': (0, 1), 'dirrep_disabled': (0, 1), 'dirrep_locked': (0, 1),
    'dirrep_pw_expired': (0, 1), 'dirrep_expired': (0, 1), 'dirrep_pw_soon': (0, 90),
    'dirrep_acct_soon': (0, 90), 'dirrep_idle': (0, 3650), 'dirrep_unchecked': (0, 1),
    'dirrep_quiet': (0, 1),
    'alerts_lang': ('', 'cs', 'en'), 'report_lang': ('', 'cs', 'en'),
    'osup_check': (0, 1), 'osup_auto': (0, 1), 'osup_auto_what': ('security', 'all'),
    'osup_auto_every': ('daily', 'weekly', 'monthly'),
    'osup_auto_day': ('1', '2', '3', '4', '5', '6', '7'), 'osup_auto_reboot': ('ask', 'auto'),
    'power_auto': (0, 1), 'power_auto_every': ('weekly', 'monthly'),
    'power_auto_day': ('1', '2', '3', '4', '5', '6', '7'), 'power_auto_needed': (0, 1),
    'siem': (0, 1), 'siem_format': ('json', 'cef', 'rfc5424'), 'siem_events': (0, 1),
    'siem_signins': (0, 1), 'siem_facility': (0, 23), 'siem_verify': (0, 1),
    'proxy': (0, 1), 'proxy_update': (0, 1), 'proxy_os': (0, 1), 'proxy_acme': (0, 1),
    'proxy_acme_dns': (0, 1), 'proxy_sms': (0, 1),
    'logs_journal_mb': (0, 100000), 'logs_journal_days': (0, 3650), 'logs_keep': (1, 3650),
    'logs_max_mb': (1, 100000),
    'acme': (0, 1), 'acme_ca': ('letsencrypt', 'letsencrypt-staging', 'custom'),
    'split_mode': ('off', 'arbiter', 'priority'), 'split_after_s': (5, 300),
    'revert_mode': ('warn', 'aside'),
    'split_scratch': (0, 1), 'split_halve': (0, 1), 'split_freeze': (0, 1), 'split_report': (0, 1),
    'clock_mode': ('off', 'watch', 'guard'), 'clock_warn_s': (1, 60), 'clock_aside_s': (5, 600),
    'clock_codes': (0, 1), 'clock_beat': (0, 1), 'clock_locks': (0, 1), 'health_dir': (0, 1),
    'acme_for': ('vip', 'node', 'both'), 'acme_days': (7, 60), 'acme_key': ('dual', 'dual-strong', 'ec', 'ec384', 'rsa2048', 'rsa3072', 'rsa4096'),
    'acme_account_key': ('ec', 'ec384', 'rsa2048', 'rsa3072', 'rsa4096'),
    'acme_profile': ('', 'classic', 'tlsserver', 'shortlived'),
    'acme_challenge': ('http-01', 'dns-01'), 'acme_dns': ('manual', 'rfc2136', 'cloudflare', 'acmedns',
                                                                             'desec'),
    'acme_dns_tsig_alg': ('hmac-sha256', 'hmac-sha512', 'hmac-sha384', 'hmac-sha224', 'hmac-sha1',
                          'hmac-md5'),
    'acme_dns_wait': (0, 600),
    'db_engine': ('sqlite', 'mariadb', 'postgres'), 'db_port': (0, 65535),
    'db_timeout_s': (1, 300), 'ui_lang': ('cs', 'en'), 'ui_look': ('classic', 'spectro'),
    'ui_theme': ('dark', 'light', 'system'), 'api_port': (1024, 65535),
    'debug_radius': (0, 1), 'debug_ldap': (0, 1), 'debug_api': (0, 1), 'debug_codes': (0, 1),
    'mail_mode': ('off', 'smtp', 'direct'), 'smtp_port': (0, 65535),
    'smtp_security': ('starttls', 'tls', 'starttls-if', 'none'),
    'db_tls': ('', 'require', 'verify-ca', 'verify-full'),
    'mail_direct_tls': ('if-offered', 'required'),
    'smtp_auth': ('none', 'auto', 'plain', 'login', 'cram-md5', 'xoauth2'),
    'smtp_verify': (0, 1), 'smtp_timeout_s': (3, 300), 'mail_direct_port': (1, 65535),
    'mail_lang': ('cs', 'en'), 'mail_codes': (0, 1),
    'mail_retry_hours': (1, 168), 'mail_keep_days': (1, 365),
    'code_digits': (4, 10), 'code_ttl_s': (60, 1800), 'code_tries': (1, 10),
    'code_send_max': (1, 100), 'code_send_window_min': (1, 1440), 'code_lang': ('', 'cs', 'en'),
    'code_mail_fmt': ('html', 'text'),
    'sms_mode': ('off', 'http', 'spool', 'teltonika'), 'sms_method': ('POST', 'GET'),
    'sms_tel_https': (0, 1), 'sms_tel_verify': (0, 1), 'sms_tel_api': ('rest', 'cgi'),
    'sms_plain': (0, 1),
}

CHOICE_WORDS = {
    'admin_cert_ocsp': {'off': 'off - the CRLs alone', 'first': 'first - OCSP, its CRL when it does not answer',
                        'only': 'only - OCSP alone, no answer no sign-in', 'both': 'both - OCSP and the CRL'},
    'admin_cert_card': {'off': 'off', 'signout': 'signout', 'grace': 'grace'},
    'admin_cert_card_unable': {'allow': 'allow', 'signout': 'signout'},
    'acme_challenge': {'http-01': 'HTTP-01 - the CA asks port 80 of the name',
                       'dns-01': 'DNS-01 - a TXT record in DNS (no port open to the internet)'},
    'acme_dns': {'manual': 'by hand - the record is shown here, you put it in',
                 'rfc2136': 'RFC 2136 dynamic update with a TSIG key (BIND, PowerDNS, Knot...)',
                 'cloudflare': 'Cloudflare, with an API token', 'acmedns': 'an acme-dns server',
                 'desec': 'deSEC.io (free), with an API token - a CNAME in your DNS'},
    'acme_ca': {'letsencrypt': 'Let\u2019s Encrypt', 'letsencrypt-staging': 'Let\u2019s Encrypt - staging (to try it)',
                'custom': 'another ACME CA (step-ca, an internal CA...)'},
    'acme_for': {'vip': 'the VIP address (or this node, where there is none)',
                 'node': 'each node\u2019s own name', 'both': 'the VIP address and each node'},
    'acme_key': {'dual': 'Both: RSA 2048 + ECDSA P-256 (advised)',
                 'dual-strong': 'Both: RSA 4096 + ECDSA P-384',
                 'ec': 'ECDSA P-256', 'ec384': 'ECDSA P-384',
                 'rsa2048': 'RSA 2048', 'rsa3072': 'RSA 3072', 'rsa4096': 'RSA 4096'},
    'acme_account_key': {'ec': 'ECDSA P-256 (ES256)', 'ec384': 'ECDSA P-384 (ES384)',
                         'rsa2048': 'RSA 2048 (RS256)', 'rsa3072': 'RSA 3072 (RS256)',
                         'rsa4096': 'RSA 4096 (RS256)'},
    'acme_profile': {'': 'the CA\u2019s own (classic at Let\u2019s Encrypt)',
                     'classic': 'classic - 90 days', 'tlsserver': 'tlsserver - 90 days, for TLS servers only',
                     'shortlived': 'shortlived - 6 days'},
    'rbackup_verify': {'off': 'only by hand', 'after': 'after every backup, the one just sent',
                       'weekly': 'once a week, the newest one'},
    'mail_mode': {'off': 'off - no mail is sent',
                  'smtp': 'through a mail server (SMTP relay)',
                  'direct': 'straight to the recipient’s mail server (MX), no relay'},
    'mail_direct_tls': {'if-offered': 'encrypted where the server offers it',
                        'required': 'encrypted, or not sent at all'},
    'smtp_security': {'starttls': 'STARTTLS - plain, then encrypted (587)',
                      'tls': 'TLS from the start - SMTPS (465)',
                      'starttls-if': 'STARTTLS if the server offers it',
                      'none': 'none - plain text (25)'},
    'smtp_auth': {'none': 'none - the server lets this machine send',
                  'auto': 'whatever the server offers best (PLAIN, LOGIN, CRAM-MD5)',
                  'plain': 'PLAIN', 'login': 'LOGIN', 'cram-md5': 'CRAM-MD5',
                  'xoauth2': 'XOAUTH2 - an OAuth access token as the password'},
    'mail_lang': {'cs': 'Čeština', 'en': 'English'},
    'code_lang': {'': 'as the mail (Language of the mail)', 'cs': 'Čeština', 'en': 'English'},
    'code_mail_fmt': {'html': 'HTML, as a token’s mail looks - with the plain text beside it',
                      'text': 'plain text only'},
    'sms_mode': {'off': 'off - no SMS is sent',
                 'http': 'an SMS gateway with an HTTP API',
                 'spool': 'a modem on this machine - a file into the spool of smstools / gammu',
                 'teltonika': 'a Teltonika gateway (TRB140, RUT…) on the network - as zigmon uses it'},
    'sms_tel_api': {'rest': 'RutOS’s own API (/api, RutOS 7 - the default)',
                    'cgi': 'the older Post/Get SMS service (/cgi-bin/sms_send)'},
    'sms_method': {'POST': 'POST', 'GET': 'GET'},
    'totp_algorithm': {'SHA1': 'SHA-1 (what every phone app understands)',
                       'SHA256': 'SHA-256', 'SHA512': 'SHA-512'},
    'token_names_case': {'lower': 'small letters - Novak and novak are one person',
                         'as-typed': 'exactly as written'},
    'portal_who': {'realm_groups': 'whoever passes the realm’s group filter',
                   'groups': 'members of the groups named below',
                   'anyone': 'anybody the directory lets sign in'},
    'portal_first_code': {'off': 'no - the directory password is enough (as until now)',
                          'mail': 'yes, by e-mail',
                          'sms': 'yes, by SMS',
                          'sms_mail': 'yes, by SMS - by e-mail when the directory has no mobile number',
                          'mail_sms': 'yes, by e-mail - by SMS when the directory has no address'},
    'db_engine': {'sqlite': 'a file on this machine (SQLite)', 'mariadb': 'MariaDB / MySQL',
                  'postgres': 'PostgreSQL'},
    'ui_lang': {'cs': 'Čeština', 'en': 'English'},
    'ui_look': {'classic': 'Classic', 'spectro': 'Spectro'},
    'ui_theme': {'dark': 'dark', 'light': 'light', 'system': 'as the device'},
    'report_every': {'daily': 'every day, of the day before',
                     'weekly': 'every week, of the week before',
                     'monthly': 'every month, of the month before'},
    'alerts_lang': {'': 'as the mails (Settings → Mail)', 'cs': 'Čeština', 'en': 'English'},
    'report_lang': {'': 'as the alerts', 'cs': 'Čeština', 'en': 'English'},
    'osup_auto_what': {'security': 'only the security updates', 'all': 'every update'},
    'osup_auto_every': {'daily': 'every day', 'weekly': 'every week, on the day below',
                        'monthly': 'on the first of every month'},
    'osup_auto_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday', '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
    'osup_auto_reboot': {'auto': 'restarted by itself where an update needs it',
                         'ask': 'a restart offered on the page'},
    'power_auto_every': {'weekly': 'every week, on the day below',
                         'monthly': 'on the first of every month'},
    'power_auto_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday', '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
    'siem_format': {'json': 'JSON - one object to a line (Graylog, Splunk, Elastic, Wazuh)',
                    'cef': 'CEF - ArcSight, QRadar, Sentinel',
                    'rfc5424': 'RFC 5424 with structured data, key="value"'},
    'report_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday',
                   '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
    'dirrep_every': {'daily': 'every day', 'weekly': 'every week, on the day below',
                     'monthly': 'on the first of every month'},
    'dirrep_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday',
                   '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
}

NAMES = {
    'mail_mode': 'Sending mail',
    'smtp_host': 'Mail server',
    'smtp_port': 'Port',
    'smtp_security': 'Encryption',
    'smtp_auth': 'Signing in',
    'smtp_user': 'Account',
    'smtp_password': 'Password',
    'smtp_verify': 'Check the server’s certificate',
    'smtp_timeout_s': 'Wait for the server (s)',
    'mail_from': 'From (address)',
    'mail_from_name': 'From (name)',
    'mail_reply_to': 'Replies to',
    'mail_helo': 'This machine calls itself (EHLO)',
    'mail_direct_port': 'Port of the recipients’ servers',
    'mail_direct_tls': 'Encryption to the recipients’ servers',
    'mail_dns': 'DNS servers for the recipients’ domains',
    'mail_lang': 'Language of the mail',
    'mail_codes': 'Recovery codes in the mail',
    'mail_retry_hours': 'Try a mail not delivered for (hours)',
    'mail_keep_days': 'Keep the list of mails sent for (days)',
    'code_digits': 'Digits of a code sent by mail or SMS',
    'code_ttl_s': 'A sent code is good for (seconds)',
    'code_tries': 'Wrong codes before it has to be sent again',
    'code_send_max': 'Codes sent to one person at most',
    'code_send_window_min': '… in (minutes)',
    'code_lang': 'Language of the codes and of the VPN’s question',
    'code_mail_fmt': 'A mail with a code is',
    'sms_mode': 'How SMS is sent',
    'sms_url': 'The gateway’s address (URL)',
    'sms_method': 'HTTP method',
    'sms_body': 'What is sent (body)',
    'sms_headers': 'Headers',
    'sms_token': 'The gateway’s key ({token})',
    'sms_spool_dir': 'The spool folder',
    'sms_prefix': 'Country code for numbers written without one',
    'sms_ok_status': 'The gateway said it was sent when the answer holds',
    'sms_tel_host': 'The Teltonika’s address',
    'sms_tel_https': 'Over HTTPS',
    'sms_tel_verify': 'Check its certificate',
    'sms_tel_user': 'Its user',
    'sms_tel_password': 'Its password',
    'sms_tel_api': 'Its interface',
    'sms_tel_modem': 'Its modem',
    'sms_plain': 'Without accents (one SMS, not two)',
    'radius_bind': 'Listen on the address',
    'dir_pw_tries': 'Wrong directory passwords per person, on these pages and the enrolment pages',
    'dir_pw_window_min': '...counted over (min)',
    'radius_auth_port': 'Authentication port',
    'radius_acct_port': 'Accounting port',
    'radius_status_server': 'Answer Status-Server',
    'radius_reply_ma': 'Sign every answer (Message-Authenticator)',
    'radius_dup_window_s': 'A repeated request is the same one for (s)',
    'radius_workers': 'Requests answered at once',
    'radius_unknown_log': 'Write down requests from unknown clients',
    'radius_reject_delay_ms': 'Wait before a refusal (ms)',
    'totp_issuer': 'The issuer, as the phone shows it',
    'totp_label': 'The account name, as the phone shows it',
    'totp_digits': 'Digits in a code',
    'totp_period': 'A code lasts (s)',
    'totp_algorithm': 'The hash',
    'totp_window': 'Steps of clock drift allowed',
    'admin_show_key': 'Administrators may show a token\'s QR code and key',
    'token_trash_days': 'Days a token taken away stays in the trash',
    'dir_check': 'Look at the owners\' accounts in the directory by itself',
    'dir_check_hours': 'Look at the owners\' accounts in the directory every (hours)',
    'high_security': 'High security',
    'db_guard': 'Guard against writes to the database',
    'upgrade_check': 'Look for a new version every day',
    'upgrade_downgrade': 'Offer going back to an older version',
    'upgrade_url': 'Where new versions are looked for',
    'totp_disallow_reuse': 'A code works only once',
    'rate_limit_tries': 'Wrong codes before a pause',
    'lockout_after': 'Wrong codes in a row before a lockout',
    'lockout_min': 'Locked out for (min)',
    'radius_reject_reason': 'Say why in a refusal',
    'radius_ma_sticky': 'Hold a client to the Message-Authenticator',
    'radius_guard': 'Block a place that keeps guessing',
    'radius_guard_tries': 'Wrong sign-ins from one place before it is blocked',
    'radius_guard_names': 'Different names refused from one place before it is blocked',
    'radius_guard_window_min': '...counted over (min)',
    'radius_guard_block_min': 'Blocked for (min)',
    'radius_guard_trusted': 'Never blocked',
    'net_confirm_min': 'A new network goes back unless kept within (min)',
    'fw_confirm_min': 'A firewall change goes back unless kept within (min)',
    'web_proxy': 'Behind a load balancer or WAF',
    'web_proxy_from': 'The load balancers and WAFs',
    'web_proxy_header': 'The header with the client\'s address',
    'web_proxy_recursive': 'Through more than one of them',
    'web_proxy_port': 'The balancer\'s own port on the nodes',
    'rate_limit_s': '...counted over (s)',
    'scratch_count': 'Recovery codes per token',
    'scratch_digits': 'Digits in a recovery code',
    'token_names_case': 'Names of tokens are kept in',
    'names_czsk_letters': 'Czech and Slovak letters in names',
    'names_any_letters': 'Letters of other languages in names',
    'portal': 'The enrolment pages are open',
    'portal_title': 'The title of the enrolment pages',
    'portal_realm': 'Realm added to a name signed in without one',
    'default_realm': 'The default realm',
    'portal_hint': 'What to type as the name (shown on the sign-in)',
    'portal_who': 'Who may enrol a token',
    'portal_groups': 'Groups that may enrol',
    'portal_first_code': 'A one-time code before the first token',
    'portal_first_sms_attr': 'Its SMS only to a number in these attributes',
    'portal_confirm': 'A new token must be confirmed with a code',
    'portal_reissue': 'People may replace their own token',
    'portal_show_secret': 'Show the key as text beside the QR code',
    'portal_scratch': 'Show the recovery codes',
    'portal_codes_view': 'People may look at their recovery codes again',
    'portal_session_min': 'An enrolment sign-in lasts (min)',
    'portal_help': 'Help text on the enrolment pages',
    'portal_sso': 'Signed in by the load balancer or WAF (SSO)',
    'portal_sso_from': 'The balancers that sign people in',
    'portal_sso_header': 'The header with who signed in',
    'portal_sso_key': 'The key the balancer sends',
    'portal_sso_logout': 'Where signing out goes',
    'portal_tries': 'Wrong passwords on the enrolment pages before a pause',
    'portal_wait_min': '...and the pause (min)',
    'session_hours': 'A sign-in lasts (h)',
    'session_idle_min': '...and may sit untouched (min)',
    'login_tries': 'Wrong passwords before a pause',
    'login_wait_min': '...and the pause (min)',
    'admin_directory': 'Sign administrators in against the directory',
    'admin_group_full': 'Group of full administrators',
    'admin_group_token': 'Group of token administrators',
    'admin_group_readonly': 'Group of read-only accounts',
    'admin_kerberos': 'Sign administrators in with Windows (Kerberos)',
    'admin_kerberos_auto': '...by itself when the sign-in page opens',
    'admin_kerberos_realm': 'Kerberos realm',
    'admin_password_off': 'No password at all - only Windows or a certificate',
    'admin_cert': 'Sign administrators in with a certificate (a smart card, a YubiKey)',
    'admin_cert_auto': '...by itself when the sign-in page opens',
    'admin_cert_port': 'The certificate\u2019s own port',
    'admin_cert_map': 'Which account a certificate is',
    'admin_cert_crl': 'Check that a certificate is not revoked (CRL)',
    'admin_cert_crl_ldap': 'CRLs from the directory (LDAP) too',
    'admin_cert_ocsp': 'Ask an OCSP responder',
    'admin_cert_ocsp_url': 'OCSP responder of its own',
    'admin_cert_card': 'When the card is taken out',
    'admin_cert_card_s': 'Checked every (seconds)',
    'admin_cert_card_grace_s': '...put back within (seconds)',
    'admin_cert_card_unable': 'A browser that cannot be checked',
    'admin_2fa': 'A second step when signing in to these pages',
    'admin_2fa_app': '...with an authenticator app',
    'admin_2fa_mail': '...with a code by e-mail',
    'admin_2fa_sms': '...with a code by SMS',
    'admin_2fa_passkey': '...with Face ID, Touch ID or Windows Hello (a passkey)',
    'isemon': 'Send the logs to isemon',
    'isemon_targets': 'isemon’s syslog receivers',
    'isemon_hostname': 'The name this machine is written under',
    'isemon_detail': 'Send the RADIUS packets as well (radius-detail)',
    'isemon_events': 'Send this daemon’s own events as well',
    'isemon_max_bytes': 'Longest message (bytes)',
    'isemon_ca': 'isemon’s certificate authority (TLS)',
    'metrics': 'Prometheus metrics (/metrics)',
    'metrics_token': 'Its token (Bearer)',
    'metrics_from': 'Only from',
    'ssh_gate_port': 'otp\u2019s gate for SSH: the port tried first',
    'snmp': 'SNMPv3',
    'snmp_port': 'Port (UDP)',
    'snmp_bind': 'Listen on',
    'snmp_from': 'SNMP only from',
    'snmp_user': 'User',
    'snmp_auth': 'Authentication',
    'snmp_auth_pass': 'Its passphrase (authentication)',
    'snmp_priv': 'Encryption',
    'snmp_priv_pass': 'Its passphrase (encryption)',
    'snmp_contact': 'Contact (sysContact)',
    'snmp_location': 'Location (sysLocation)',
    'snmp_traps': 'Traps when something is wrong',
    'snmp_trap_to': 'Where traps go',
    'isemon_verify': 'Check isemon’s certificate (TLS)',
    'isemon_mtls': 'Each node shows isemon a certificate of its own (TLS)',
    'ship_files': 'Write the same lines into files here too',
    'retain_radius_days': 'Keep the RADIUS requests (days)',
    'retain_otp_days': 'Keep the token checks (days)',
    'retain_events_days': 'Keep the events (days)',
    'backup_daily': 'A copy of the database every day',
    'backup_keep': 'Copies kept',
    'rbackup': 'Backups to the destinations on a schedule',
    'rbackup_at': 'At',
    'rbackup_every': 'How often',
    'rbackup_day': 'On (1 Monday - 7 Sunday)',
    'rbackup_keep': 'Backups kept at each destination',
    'rbackup_keep_days': 'And none older than (days)',
    'rbackup_verify': 'Try the backups',
    'rbackup_password': 'The password of the backups',
    'alerts': 'Alerts by mail',
    'alerts_to': 'Send them to',
    'alerts_delay_min': 'Only once it has lasted (min)',
    'alerts_repeat_h': 'Remind every (hours)',
    'alerts_resolved': 'Say when it is over',
    'alerts_nodes': 'A node or RADIUS down, or the tokens\' key missing',
    'alerts_db': 'The database and its replication',
    'alerts_vrrp': 'The VIP address (VRRP)',
    'alerts_backup': 'A backup that failed or did not come',
    'alerts_cert_days': 'A certificate running out within (days)',
    'alerts_disk_pct': 'A disk fuller than (%)',
    'alerts_time': 'A clock that is off',
    'alerts_updates': 'Security updates and a restart waiting',
    'alerts_dir': 'Active Directory out of reach',
    'alerts_sms': 'The SMS gateway failing',
    'alerts_guard': 'A source blocked for guessing',
    'alerts_shipping': 'Logs not reaching isemon or the syslog servers',
    'alerts_snmp': 'The SNMP agent not listening',
    'alerts_acme': 'A certificate the CA did not renew',
    'alerts_upgrade': 'An upgrade of otp that failed, or left to be done by hand',
    'alerts_trial': 'A change on trial that went back',
    'alerts_dbguard': 'Rows of the database not written by otp',
    'alerts_mailq': 'Mails that do not go',
    'alerts_split': 'The nodes apart',
    'alerts_clock': 'The clock guard',
    'alerts_repl_behind_mb': 'Replication behind by more than (MB)',
    'alerts_selinux': 'SELinux refusing',
    'alerts_hisec': 'The security check finding something',
    'alerts_sso': 'Sign-ins by the load balancer refused',
    'alerts_url': 'The administration’s address in the mails',
    'alerts_lang': 'Language of the alerts',
    'report_lang': 'Language of the report',
    'osup_check': 'Look for updates every day',
    'osup_check_at': 'At',
    'osup_auto': 'Updates on a schedule',
    'osup_auto_what': 'Which',
    'osup_auto_every': 'How often',
    'osup_auto_day': 'On the day',
    'osup_auto_at': 'At',
    'osup_auto_reboot': 'After the update',
    'power_auto': 'A restart on a schedule',
    'power_auto_every': 'How often',
    'power_auto_day': 'On the day',
    'power_auto_at': 'At',
    'power_auto_needed': 'Only the nodes that need one',
    'siem': 'Send to a syslog server or a SIEM',
    'siem_targets': 'Where to send them',
    'siem_format': 'In the shape of',
    'siem_events': 'Every event',
    'siem_signins': 'Every sign-in, let in or refused',
    'siem_facility': 'Syslog facility',
    'siem_hostname': 'The name this machine is written under',
    'siem_verify': 'Check the server’s certificate (TLS)',
    'siem_ca': 'The certificate authority of the server (TLS)',
    'proxy': 'Go out through a proxy',
    'proxy_url': 'The proxy',
    'proxy_user': 'User name at the proxy',
    'proxy_password': 'Password at the proxy',
    'proxy_no': 'Straight, not through the proxy',
    'proxy_update': 'The new versions of otp',
    'proxy_os': 'The system updates (dnf, apt)',
    'proxy_acme': 'ACME: the CA (Let’s Encrypt)',
    'proxy_acme_dns': 'ACME: the DNS APIs (deSEC, Cloudflare, acme-dns)',
    'proxy_sms': 'The SMS gateway',
    'logs_journal_mb': 'The system journal at most (MB)',
    'logs_journal_days': 'The system journal kept for (days)',
    'logs_keep': 'otp’s own logs kept (files)',
    'logs_max_mb': 'A log file at most (MB)',
    'acme': 'Certificates from an ACME CA',
    'acme_email': 'Mail of the account at the CA',
    'acme_ca': 'The CA',
    'acme_url': 'Its ACME directory',
    'acme_ca_pem': 'The CA\u2019s own certificate',
    'acme_for': 'For',
    'split_mode': 'Who answers while the nodes are apart',
    'split_prefer': 'The preferred node',
    'split_arbiter': 'The arbiter',
    'split_after_s': 'Apart after',
    'split_scratch': 'Recovery codes only with the other node asked',
    'split_halve': 'Half the tries while apart',
    'split_freeze': 'Changes only on the preferred node while apart',
    'split_report': 'Warn while apart, report afterwards',
    'revert_mode': 'A node put back to a snapshot',
    'clock_mode': 'The clocks of the nodes',
    'clock_warn_s': 'Warn when off by more than',
    'clock_aside_s': 'Step aside when off by more than',
    'clock_ref': 'Reference time servers',
    'clock_codes': 'Codes by the corrected time',
    'clock_beat': 'Heartbeats by the measured difference',
    'clock_locks': 'Pauses and lockouts by the corrected time',
    'health_dir': 'Step aside when the directory cannot be reached',
    'acme_node_name': 'The node\u2019s DNS name',
    'acme_days': 'Renewed when fewer days are left than',
    'acme_key': 'The key of the certificate',
    'acme_account_key': 'The key of the ACME account',
    'acme_profile': 'The profile of the certificate',
    'acme_challenge': 'How the CA checks the name',
    'acme_dns': 'Who puts the TXT record in DNS',
    'acme_dns_server': 'The DNS server taking the updates',
    'acme_dns_zone': 'The zone',
    'acme_dns_tsig_name': 'The name of the TSIG key',
    'acme_dns_tsig_alg': 'Its algorithm',
    'acme_dns_tsig_secret': 'The TSIG secret',
    'acme_dns_token': 'The Cloudflare API token',
    'acme_dns_url': 'The acme-dns server',
    'acme_dns_user': 'acme-dns user',
    'acme_dns_key': 'acme-dns key',
    'acme_dns_subdomain': 'acme-dns subdomain',
    'acme_dns_wait': 'Wait for DNS to carry it (s)',
    'acme_resolvers': 'DNS servers for ACME',
    'acme_desec_domain': 'The domain at deSEC',
    'acme_desec_token': 'The deSEC API token',
    'acme_dns_alias': 'The TXT records go into',
    'report': 'A report by mail',
    'report_to': 'Send it to',
    'report_every': 'How often',
    'report_day': 'On the day',
    'report_at': 'At',
    'dirrep': 'A directory report by mail',
    'dirrep_to': 'Send it to',
    'dirrep_every': 'How often',
    'dirrep_day': 'On the day',
    'dirrep_at': 'At',
    'dirrep_missing': 'Gone from the directory',
    'dirrep_disabled': 'Account switched off',
    'dirrep_locked': 'Locked out',
    'dirrep_pw_expired': 'Password expired',
    'dirrep_expired': 'Account expired',
    'dirrep_pw_soon': 'Password expiring within (days)',
    'dirrep_acct_soon': 'Account expiring within (days)',
    'dirrep_idle': 'Tokens not used for (days)',
    'dirrep_unchecked': 'Accounts not looked at',
    'dirrep_quiet': 'Not sent when all is well',
    'backup_at': 'At',
    'db_engine': 'The database',
    'db_host': 'Server',
    'db_port': 'Port',
    'db_name': 'Database name',
    'db_user': 'Account',
    'db_password': 'Password',
    'db_timeout_s': 'Connect timeout (s)',
    'db_tls': 'Encryption to the database server',
    'db_tls_ca': 'Its certificate authority (file)',
    'node_name': 'The name of this node',
    'site_name': 'What to call this installation',
    'ui_lang': 'Language of the pages',
    'ui_look': 'Look of the pages',
    'ui_theme': 'Colours of the Spectro look',
    'perf_meter': 'The performance meter in the header',
    'db_local_card': 'Show this machine’s database as a database server',
    'api_port': 'API port (localhost)',
    'debug': 'Debug log',
    'debug_radius': '...every RADIUS request step by step',
    'debug_ldap': '...every question asked of the directory',
    'debug_api': '...every API call',
    'debug_codes': '...every code sent by e-mail and SMS',
}

SAYS = {
    'mail_mode': 'How a token’s mail leaves this machine: through your mail server, or '
                 'straight to the server of each recipient’s domain (its MX record) with no '
                 'relay - which only works where port 25 may go out and the receiving side '
                 'trusts this machine (SPF, a reverse DNS name).',
    'smtp_host': 'The mail server’s name or address: smtp.example.cz, or a relay in your '
                 'network. Its name is what its certificate is checked against.',
    'smtp_port': '0 picks the usual one for the encryption: 587 for STARTTLS, 465 for TLS, '
                 '25 for none.',
    'smtp_security': 'STARTTLS on 587 is what most servers want; SMTPS on 465 is TLS from '
                     'the first byte; none sends everything - the password too - in the '
                     'clear, for a relay inside your own network only.',
    'smtp_auth': 'How this machine signs in to the server. None where the relay lets this '
                 'address send by itself. XOAUTH2 (Microsoft 365, Google): the password is '
                 'an access token.',
    'smtp_user': 'The account it signs in with - often the whole address.',
    'smtp_password': 'Its password (or the OAuth access token for XOAUTH2). Kept in the '
                     'database sealed with the key that seals the tokens.',
    'smtp_verify': 'Off is for a test: a server whose certificate is not checked is one '
                   'anybody on the path can pretend to be. A certificate signed by your own '
                   'authority is trusted once that authority is added below.',
    'smtp_timeout_s': 'How long to wait for the server to answer.',
    'mail_from': 'The sender’s address. Your mail server may allow only its own '
                 'addresses; going direct, the domain should have this machine in its SPF.',
    'mail_from_name': 'The name beside it, as the recipient sees it. Empty: the name of '
                      'this installation.',
    'mail_reply_to': 'Where a reply goes - a helpdesk, say. Empty: back to the sender.',
    'mail_helo': 'The name this machine greets the server with. Empty: its own full name. '
                 'Going direct, it should be the name its address resolves back to.',
    'mail_dns': 'Going direct: the DNS servers asked where each recipient’s domain takes its mail '
                '(its MX record), separated by commas - 1.1.1.1, 8.8.8.8. Empty: the ones in '
                '/etc/resolv.conf. Only for a machine whose own resolver will not answer that.',
    'mail_direct_tls': 'Going direct: whether a server that offers no STARTTLS still gets the '
                       'mail, in the clear. Required is safer - a token\'s mail holds its key, '
                       'and anybody on the way can strip the offer - but a domain whose server '
                       'has no TLS then gets nothing.',
    'mail_direct_port': 'Going direct: the port of the recipients’ servers. It is 25 '
                        'everywhere; another only to test against a server of your own.',
    'mail_lang': 'The language a token’s mail is written in unless it is chosen when the '
                 'token is made.',
    'mail_retry_hours': 'A mail the receiving side did not take yet - greylisting (a first '
                        '"try again later"), a server away, a full mailbox - waits in the '
                        'outgoing mail and is tried again: after 1, 2, 5, 10, 15 and 30 min, '
                        'then every hour, for this long. A code to sign in with is tried only '
                        'while it is good (Codes by e-mail and SMS).',
    'mail_keep_days': 'How long the outgoing mail keeps a mail that went, or that was given '
                      'up, in its list - what it said and when. What a mail held (a QR code, '
                      'a key, a code) is never kept once it went.',
    'mail_codes': 'Whether the recovery codes go in the mail as well unless chosen when '
                  'the token is made. Each signs in once in place of a code from the phone.',
    'code_digits': 'How long a code sent by mail or SMS is - for signing in through the VPN '
                   'and for proving an address or a number on the enrolment pages.',
    'code_ttl_s': 'How long a sent code can be typed. A mail can take a while; 300 s is '
                  'usual. The VPN (ASA/FTD) has to wait as long: its RADIUS timeout 30-60 s '
                  'is for the first answer, not for typing.',
    'code_tries': 'Wrong codes typed into the VPN\'s second window before that code is gone '
                  'and the person has to sign in again (and gets a new one). Every wrong code '
                  'also counts towards the token\'s lockout, as a wrong code from the phone does.',
    'code_send_max': 'So nobody fills a mailbox or a phone with codes by signing in again and '
                     'again: past this many in the time below, no more are sent until it '
                     'passes.',
    'code_send_window_min': 'The time the number above is counted over.',
    'code_lang': 'The language of the mail or SMS with the code and of the words the VPN '
                 'shows in its second window ("Type the code sent to…") - for a token that has '
                 'no language of its own. A token enrolled on the enrolment pages takes the '
                 'language of the page; an administrator changes it in the token\'s window.',
    'code_mail_fmt': 'For a token that does not say otherwise (its window can): HTML in the '
                     'look of a token\'s mail, the plain text always beside it - or plain text '
                     'alone, for mail systems that strip HTML or people who want it so.',
    'sms_mode': 'An SMS gateway with an HTTP API (most operators and services), or a GSM '
                'modem on this machine run by smstools3 or gammu-smsd: otp writes each message '
                'as a file into its spool folder, or a Teltonika gateway (TRB140, RUT…) on the '
                'network through its own API, the way zigmon sends its texts. Off: SMS cannot '
                'be chosen on the enrolment pages.',
    'sms_url': 'Where the message is sent. {to} is the number (+420…), {to_digits} the '
               'number without + , {text} the message, {token} the key below - each written '
               'as an address needs it. https://sms.example.cz/api/send?to={to}&text={text}',
    'sms_method': 'POST sends the body below; GET only the address.',
    'sms_body': 'For POST. Starting with { it is JSON and the values are written as JSON '
                'strings: {"to": "{to}", "text": "{text}"}; otherwise a form: to={to}&text={text}. '
                'Empty: the address alone.',
    'sms_headers': 'One a line, Name: value - Authorization: Bearer {token}. Content-Type is '
                   'set by itself.',
    'sms_token': 'The gateway\'s API key or password, kept sealed in the database and put '
                 'where {token} is written. Never shown again.',
    'sms_spool_dir': 'smstools3: /var/spool/sms/outgoing. A file "To: 420…" and the text is '
                     'written there and the modem\'s daemon sends it. The service runs as '
                     'otp: that user needs to be able to write into the folder (a group, '
                     'chmod g+w).',
    'sms_prefix': 'A number typed as 603 123 456 becomes +420603123456. Empty: a number has '
                  'to be typed with its country code.',
    'sms_tel_host': 'The gateway on the network: 192.168.1.1, or host:port. The same box zigmon '
                    'sends its texts through can send these too.',
    'sms_tel_https': 'A TRB serves both; HTTPS keeps its password and the codes off the wire.',
    'sms_tel_verify': 'Checked against the certificates imported below - the gateway\'s own '
                      '(read from it with one click) or the authority and chain that signed '
                      'it; with none imported, against the authorities this machine trusts. '
                      'Off: any certificate is taken.',
    'sms_tel_user': 'An account of the gateway that may use its API (admin, or one made for '
                    'this under System → Administration → User settings).',
    'sms_tel_password': 'Its password, kept sealed in the database. Never shown again.',
    'sms_tel_api': 'RutOS 7 offers its own API out of the box; the older Post/Get service has '
                   'to be switched on by hand under Services → Mobile Utilities → SMS gateway.',
    'sms_tel_modem': 'Which modem sends - 1-1, 3-1… Empty: the one the gateway names first.',
    'sms_plain': 'A letter with an accent makes the whole SMS the wide alphabet, 70 '
                 'characters a part instead of 160: the code goes in one message when the '
                 'accents are left out (kód → kod).',
    'sms_ok_status': 'Some gateways answer 200 to everything: a word their answer holds only '
                     'when it was sent - "ok", "\"status\":\"sent\"". Empty: any 2xx answer.',
    'default_realm': 'The realm a name written without one belongs to: novak is taken as '
                     'novak@ this, on the enrolment pages and in RADIUS requests from a client '
                     'that adds no realm of its own - and novak@this works as well. Every other '
                     'realm still needs its @domain. Empty: a name has to be written whole.',
    'upgrade_check': 'Once a day (and when Look now is pressed) the address below is asked for '
                     'otp-X.Y.Z.tar.gz packages; a newer one than runs here is offered on this '
                     'page - put in with one click, after its signature has been checked like '
                     'any package sent by hand. Nothing is put in by itself.',
    'upgrade_downgrade': 'Off: nothing on these pages offers going back to an older version. '
                         'On: Settings → Upgrades shows <i>Going back to an older version</i> - '
                         'only the versions it is safe to go back to, each with what changed in '
                         'it. On the server, root can always: otp --downgrade.',
    'upgrade_url': 'A GitHub folder (<code>https://github.com/OWNER/REPO/tree/BRANCH/FOLDER</code>), '
                   'a web page or folder listing that links to the packages, or one package\'s '
                   'own address. HTTPS only; a proxy is taken from https_proxy in the '
                   'service\'s environment.',
    'db_guard': 'Protects this node against anybody who can write its database but not log in to it - '
                'the database server, a db_password found out, a copy put back. On: rows of the '
                'database that would make this node act as root (the firewall, SSH keys, sshd, '
                'updates, restarts, certificates, the VIP), or let somebody into these pages, are '
                'taken only when otp itself signed them. RADIUS and the tokens are never affected. '
                'Worth it with a cluster or a database on another machine - switch it on on every '
                'node; with SQLite on this machine it adds little. Off: as until now.',
    'high_security': 'Every way of doing something less safely switched off - plain LDAP, unencrypted '
                     'mail, syslog and backups, certificates not checked, weak TLS, SSH with '
                     'passwords, exports not locked and the rest listed above. Switched on only '
                     'once nothing stands against it; off by default.',
    'token_trash_days': 'A token taken away - on these pages, one or many, or on the command line - '
                        'waits in the trash (Tokens - Trash) this many days, with its key, recovery '
                        'codes and settings, and is put back as it was with a click: the same QR '
                        'code, nobody enrols again. Who took it away and when is kept with it. '
                        'After that it is gone for good. 0: taken away for good at once, as '
                        'before 1.0.344.',
    'dir_check_hours': 'Whether each token\'s owner is still in the directory, and whether their '
                       'account is switched off, locked out, or its password or itself expired - '
                       'shown as flags in the list of tokens and found by its ready-made filters. '
                       'Looked at in the background, gently: at most 10 accounts a second, only '
                       'those not looked at within these hours, a directory that does not answer '
                       'left be until the next hour (what was known stays). Signing in never '
                       'waits for it. 0: never looked at.',
    'dir_check': 'On: each token\'s owner is looked up in the directory of their realm in the '
                 'background, every so many hours as set below. Off: only when Look now is pressed '
                 'on the Tokens page - the flags, the filters and the directory report then say '
                 'what that last look found.',
    'admin_show_key': 'A full administrator may open a token and show its QR code and key - '
                      'for somebody whose phone cannot scan the page, or to set the same '
                      'token up again. Whoever has the key can make the codes, so every look '
                      'is written down as an event. Off: nobody sees a key after it is made.',
    'radius_bind': 'The address the RADIUS server listens on. <code>0.0.0.0</code> is every '
                   'IPv4 address this machine has; <code>::</code> every IPv6 one as well. '
                   'Changed, the server starts listening on the new one at once.',
    'radius_auth_port': 'UDP port for Access-Request. 1812 is the standard one; the old '
                        '1645 still turns up on Cisco kit.',
    'radius_acct_port': 'UDP port for Accounting-Request. The records are written down and '
                        'sent to isemon with the rest; 0 does not listen for them at all.',
    'radius_status_server': 'Answer Status-Server (RFC 5997), which is how an ASA or a '
                            'load balancer asks whether this server is alive without signing '
                            'anybody in.',
    'radius_reply_ma': 'Put a Message-Authenticator on every answer. It protects the answer '
                       'against the BlastRADIUS forgery (CVE-2024-3596) and costs nothing; '
                       'only a client too old to know the attribute minds it.',
    'radius_dup_window_s': 'A client that hears nothing sends the same request again, with '
                           'the same identifier. Within this window it gets the same answer '
                           'again rather than a second check of the code - which would '
                           'fail, because a code works only once.',
    'radius_workers': 'How many requests are worked on side by side. A request that waits '
                      'for a slow domain controller does not hold up the others. A change '
                      'starts or stops workers at once, no restart needed.',
    'radius_unknown_log': 'A request from an address that is not one of the clients is '
                          'dropped without an answer, as RADIUS says it must be. Switched '
                          'on, it is also written down - once a minute per address - so '
                          'that a VPN pointed here before it was added says so.',
    'radius_reject_delay_ms': 'How long to wait before sending a refusal. A little slows '
                              'down somebody guessing; 0 answers at once.',
    'totp_issuer': 'The name above the code in the phone application - the company, usually. '
                   'Only a token enrolled after a change carries the new one.',
    'totp_label': 'The account name under it. <code>{user}</code> is the whole name as it '
                  'was enrolled (<code>novak@example.cz</code>), <code>{name}</code> the part '
                  'before the @.',
    'totp_digits': 'Six is what everybody expects and what every application shows. Only for '
                   'tokens made from now on: each token keeps the length it was made with, so '
                   'imported and older ones go on working beside new ones. Microsoft '
                   'Authenticator shows six whatever this says - with 8 its codes are refused.',
    'totp_period': 'Thirty seconds is the standard, and Google Authenticator knows no other. '
                   'Only for tokens made from now on; each keeps its own.',
    'totp_algorithm': 'SHA-1 is what RFC 6238 says and what every application implements - and '
                      'it is not weak here: the key is 160 random bits. Only for tokens made '
                      'from now on; each keeps its own, so imported SHA-1 tokens go on working '
                      'beside new ones. Microsoft Authenticator and Google Authenticator on '
                      'Android ignore SHA-256 and SHA-512 and make SHA-1 codes, which are then '
                      'refused: those two are for hardware tokens and applications that take '
                      'them (FreeOTP, Google Authenticator on iPhone).',
    'totp_window': 'How many periods either side of now a code is still taken in. 1 is '
                   'thirty seconds of a phone’s clock being wrong either way; 0 takes '
                   'only the code of this very period. A code from a neighbouring period '
                   'is written down as such, so a phone whose clock is drifting shows up.',
    'totp_disallow_reuse': 'Once a code has been used it is refused if it comes again - even '
                           'inside its thirty seconds. This is what makes the code one-time; '
                           'switched off it can be replayed by anybody who saw it.',
    'rate_limit_tries': 'This many wrong codes for one token inside the time below, and every '
                        'code - right ones included - is refused until it has passed. 0 '
                        'switches it off.',
    'lockout_after': 'Wrong codes one after another - however slowly they come - after which '
                     'the token takes no code at all for the time below, and again after each '
                     'further one. The pause above stops a quick guesser; this one stops a slow '
                     'one, who would otherwise get thousands of guesses a day. A right code '
                     'starts the count again; Forget them on the token ends it at once. 0 '
                     'switches it off.',
    'lockout_min': 'How long a token takes no code once it has been locked out.',
    'radius_reject_reason': 'Off: a refusal goes back with no reason in it, and the reason is '
                            'only in the log here. On: the reason goes back as a Reply-Message, '
                            'which a VPN may show to whoever is signing in - telling a '
                            'stranger whether a name has a token, or that the code was right '
                            'and the password not.',
    'radius_guard': 'Off: only each token counts its own wrong codes (and locks itself) - from '
                    'one place somebody may still try every name a few times a day, or lock '
                    'everybody\'s token on purpose. On: the place each request comes from - the '
                    'address the person connects to the VPN from, as the VPN sends it '
                    '(Calling-Station-Id) - is counted too. Too many refusals from one place, '
                    'or too many different names refused from it, and it is blocked for a '
                    'while: its requests are refused at once, nothing of them is checked, and '
                    'nobody\'s token counts them. A request without a Calling-Station-Id is not '
                    'counted. Each node counts what reaches it; who is counted and who is '
                    'blocked is below, each cleared by hand.',
    'radius_guard_tries': 'Refusals from one place within the time below after which it is '
                          'blocked - wrong passwords, wrong codes, names nobody has. Not '
                          'counted: refusals that are this server\'s trouble (a directory away, '
                          'a realm not set up).',
    'radius_guard_names': 'Different names refused from one place within the time below after '
                          'which it is blocked - somebody trying many people\'s codes. 0: not '
                          'counted.',
    'radius_guard_window_min': 'The time over which the refusals of one place are counted.',
    'radius_guard_block_min': 'How long a place is blocked. Clear it by hand below to let it '
                              'in at once.',
    'radius_guard_trusted': 'Addresses or networks never blocked, one or more, separated by '
                            'spaces or commas: an office whose people all come from one '
                            'address, a monitor that signs in now and then. Example: '
                            '198.51.100.7 203.0.113.0/24',
    'net_confirm_min': 'A node\'s new network (Settings - Network) is put in, the node '
                       'restarts with it - and the old one comes back by itself unless '
                       'somebody presses Keep it within these minutes: a typo in the gateway '
                       'or the prefix does not leave the node unreachable. 0: kept at once, as '
                       'before.',
    'web_proxy': 'The pages published through a load balancer or a WAF (NetScaler, F5, HAProxy...): '
                 'nginx takes the client\'s own address from the header below - only when the '
                 'request comes from one of the addresses below, never from anybody else - so '
                 'that the sign-in pause, the caps, who may reach which page and every log see '
                 'the client and not the balancer. For this node\'s address and the VIP '
                 'address\'s alike, on every node. RADIUS is not concerned. Off: nginx as until '
                 'now (what otp --trusted-proxy put in stays as it is).',
    'web_proxy_from': 'Their addresses or networks, as nginx sees them come in - one or more, '
                      'separated by spaces. Needed to switch it on: the header of anybody else '
                      'is never believed.',
    'web_proxy_header': 'Where the balancer puts the client\'s address: X-Forwarded-For (the '
                        'usual), X-Real-IP, True-Client-IP, X-Client-IP, CF-Connecting-IP...',
    'web_proxy_recursive': 'On: in a chain (a WAF in front of a balancer), the last address in the '
                           'header that is not one of them is taken. Off: the last one, whoever '
                           'put it there.',
    'web_proxy_port': 'A port of each node for the balancer alone (8443, say): it serves the '
                      'enrolment pages and nothing else - not the administration, /metrics or '
                      '/healthz - whatever the balancer passes on, and only to the addresses '
                      'above (the firewall opens it to them alone, where otp looks after it). '
                      'The header above is believed on it; proxy_protocol as the header: the '
                      'balancer passes TLS through and says who the client is in the PROXY '
                      'protocol (L4), on this port only. 443 stays as it is, for everybody '
                      'else. SELinux lets nginx use 8443; another port needs semanage port -a '
                      '-t http_port_t -p tcp PORT. 0: none, as before.',
    'fw_confirm_min': 'A change of the firewall or of who may reach the pages is put in - and '
                      'what was there before comes back by itself unless somebody presses Keep '
                      'it within these minutes: a rule that shuts SSH, the pages or RADIUS out '
                      'does not stay. 0: kept at once, as before.',
    'radius_ma_sticky': 'A client that has once sent a right Message-Authenticator must send '
                        'one with every request from then on: one that arrives without is '
                        'dropped (BlastRADIUS, CVE-2024-3596). Remembered until the service '
                        'restarts; Must send a Message-Authenticator on the client holds it '
                        'always.',
    'rate_limit_s': 'The time over which the wrong codes are counted, and which has to pass '
                    'before the token takes codes again.',
    'scratch_count': 'One-off codes made with each token, for the day the phone is lost. '
                     'Each works once, in place of a code from the phone. 0 makes none.',
    'scratch_digits': 'How long a recovery code is. Longer than a code from the phone, so '
                      'the two are never mistaken for each other.',
    'token_names_case': 'Whether <code>Novak@example.cz</code> and <code>novak@example.cz'
                        '</code> are one token. Active Directory does not care, and neither '
                        'should this, unless something else forces it to.',
    'names_czsk_letters': 'The letters of Czech and Slovak with their accents (á č ď é ě í ľ ĺ ň ó ô '
                          'ŕ ř š ť ú ů ý ž ä) in the names of people, tokens and accounts. With '
                          'both this and the one beside it off, a name takes letters without '
                          'accents, digits, . _ - and @ only, and one with any other letter is '
                          'refused: at the VPN before anything is asked, on the enrolment pages, '
                          'when a token or an account is made and when an administrator from the '
                          'directory signs in. Most directories keep their sign-in names so '
                          '(novak), and only the display names have accents - those are never '
                          'checked.',
    'names_any_letters': 'Letters of every other language in names - Cyrillic, Greek, Polish ł, '
                         'German ß and ö, and the rest. A name that only looks like another (a '
                         'Cyrillic а for a Latin a) is one way to pass for somebody: switch it on '
                         'only where such names are really used. On, it takes the Czech and '
                         'Slovak letters too.',
    'portal': 'The pages where people enrol their own token. Switched off they say so and '
              'let nobody in; administrators can still enrol anybody here.',
    'portal_title': 'The heading on every enrolment page and the title of the browser tab. Empty: One-time passwords, in the language of the page.',
    'portal_realm': 'A name typed without an @ gets this added before it is looked up: '
                    '<code>novak</code> becomes <code>novak@example.cz</code>. Empty: the '
                    'name has to be typed whole.',
    'portal_hint': 'One line under the sign-in boxes saying what to type, such as '
                   '<code>login@example.cz</code>.',
    'portal_who': 'Who may enrol a token. <b>The realm’s group filter</b> is the same '
                  'test the VPN applies, so nobody can enrol a token they could never use.',
    'portal_groups': 'With <i>members of the groups named below</i>: the groups, by name '
                     '(<code>VPN_USERS</code>) or by whole DN, separated by semicolons or new '
                     'lines.',
    'dir_pw_tries': 'A directory password is tried against Active Directory at each sign-in to the '
                    'enrolment pages, at each new token there, and at each sign-in to these pages '
                    'of an administrator from the directory. Each of them counts on its own and on '
                    'each node alone - together, with many addresses, enough wrong ones for a name '
                    'reach the directory to lock the account there: e-mail, the VPN and the PC with '
                    'it. Set below the directory\'s own lockout threshold (3 for a threshold of 5 '
                    'to 10): after so many wrong passwords for one name within the time below, from '
                    'anywhere, on any node, the directory is no longer asked for that name - only '
                    'these pages wait, the account in the directory stays unlocked. Cleared under '
                    'Locked out. 0: no cap of its own (as until now). RADIUS is not affected.',
    'dir_pw_window_min': 'The count goes back to 0 once this long has gone by since the last wrong '
                         'password - as the directory counts it ("Reset account lockout counter after"). '
                         'As long as that, or longer.',
    'portal_first_code': 'Somebody who has no token yet signs in with their directory name and '
                         'password, and then gets a one-time code to the e-mail address or the '
                         'mobile number the directory has for them - read from it at the sign-in, '
                         'nothing typed. Only with that code typed may they make their token: the '
                         'directory password alone - guessed, or found out - no longer gives anybody '
                         'a token of another person. An account the directory has no address or '
                         'number for cannot enrol here then; an administrator makes its token. '
                         'Needs the mail (Settings → Mail) or the SMS gateway (Settings → SMS) '
                         'set up. Somebody who has a token already signs in as before.',
    'portal_first_sms_attr': 'The attributes of the directory the one-time code by SMS may go to - '
                             'one to four names, such as extensionAttribute5 or employeeMobile: '
                             'the first with a number is taken, read from the person\'s entry at the '
                             'sign-in. Empty: the mobile number as the directory\'s card reads it '
                             '(mobile, then telephoneNumber, unless changed there) - as until now. '
                             'In Active Directory everybody may change mobile and telephoneNumber '
                             'of their own account (Personal Information): somebody who found out a '
                             'password could put their own number there first, and the code went to '
                             'them. Name an attribute only the administrators write. The e-mail '
                             'address is not affected.',
    'portal_confirm': 'A token made on the enrolment page is not in use until the person has '
                      'typed a code from it. Without this a QR code scanned badly - or not '
                      'at all - is a token that locks its owner out on the next sign-in.',
    'portal_reissue': 'Somebody who already has a token may replace it themselves, with '
                      'their password and a code from the old one (or a recovery code). '
                      'Somebody who lost both has to ask an administrator.',
    'portal_show_secret': 'The key written out as letters as well, for typing into an '
                          'application on a machine with no camera.',
    'portal_codes_view': 'After signing in, a person may look at their recovery codes again - which are left and which are used - after proving they have the token: a code from the app, or one sent to them now. The directory password alone never shows them. Off: they are shown once, when the token is made.',
    'portal_scratch': 'Show the recovery codes to the person who enrolled. Off: they are '
                      'still made, and only an administrator can see new ones.',
    'portal_session_min': 'How long somebody stays signed in on the enrolment pages. Short, '
                          'because the page holds a key that is somebody’s second factor.',
    'portal_sso': 'The enrolment pages published through a NetScaler, an F5 or another balancer '
                  'or WAF that signs people in against the directory first: who it signed in '
                  'comes in a header, and the pages ask no password again. Only from the '
                  'balancers\' own addresses below, and only with the key below - nobody else\'s '
                  'header is believed. The directory is still asked who it is, the realm\'s groups '
                  'and who may enrol still decide, and the one-time code by mail or SMS before '
                  'the first token is still sent. The administration pages are not concerned. '
                  'Off: the pages as until now.',
    'portal_sso_from': 'The balancers\' own addresses or networks, as this node sees the '
                       'connection come in (not the client\'s) - one or more, separated by '
                       'spaces. Needed to switch it on.',
    'portal_sso_header': 'Where the balancer puts the name it signed in: X-Otp-User, or the '
                         'one it already sends. The name as people type it - novak, '
                         'novak@example.cz or EXAMPLE\\novak - as on the sign-in of these pages.',
    'portal_sso_key': 'Sent by the balancer in X-Otp-Sso-Key with every request, so that a '
                      'header put in by anybody else is never taken. Made below (Make a key), '
                      'shown once; kept sealed.',
    'portal_sso_logout': 'Where Sign out sends the browser afterwards - the balancer\'s own '
                         'sign-out (NetScaler: /cgi/tmlogout, F5: /vdesk/hangup.php3), so that it '
                         'does not sign the person in again at once. Empty: the sign-in of these '
                         'pages, with a button to sign in through the balancer again.',
    'portal_help': 'Words shown on the enrolment pages under the title: where to get the '
                   'application, whom to ring. Plain text; an empty line starts a new '
                   'paragraph.',
    # Said as it is counted (1.0.313): since 1.0.265 one address waits after ten times this many
    # (at least 50) and one name after four times - "from one address" was no longer so.
    'portal_tries': 'Wrong passwords on the enrolment pages before a pause: one name waits after '
                    'four times this many, one address after ten times this many and at least 50 '
                    '(a whole office may come from one address).',
    'portal_wait_min': 'How long it waits.',
    'session_hours': 'How long an administrator stays signed in, however busy.',
    'session_idle_min': 'How long a sign-in may sit without anything being asked before it '
                        'has to be done again.',
    'login_tries': 'Wrong passwords (and wrong codes of the second step) before a pause: one name '
                   'waits after four times this many, one address after ten times this many and '
                   'at least 50 (a whole office may come from one address). Locked out shows '
                   'each count as it stands.',
    'login_wait_min': 'How long it waits.',
    'admin_directory': 'The directory (by its name under <i>Active Directory</i>) the '
                       'administration pages sign people in against. Empty: only the '
                       'accounts made here. Whoever signs in from it gets the role of the '
                       'first group below they are in, and nobody in none of them gets in.',
    'admin_group_full': 'Members may change everything. By name or by whole DN.',
    'admin_group_token': 'Members may look at everything and look after people’s tokens.',
    'admin_group_readonly': 'Members may look at everything and change nothing.',
    'admin_kerberos': 'A browser on a computer in the domain signs its person in without a password: it '
                      'sends a Kerberos ticket for the name it opened, checked against the keytab put in '
                      'below. Only accounts of the directory above, with the role of their groups; the '
                      'second step, when it is on, is still asked. NTLM is never taken. Off: as until now.',
    'admin_kerberos_auto': 'On: the sign-in page tries Windows at once, silently, and shows the form only '
                           'when it did not work. A browser that had no ticket (outside the domain, its '
                           'window of name and password cancelled) is not tried by itself again for 30 '
                           'days - its button stays, and a sign-in with Windows forgets it; computers in '
                           'the domain sign in silently as before. Off: a button "Sign in with Windows" '
                           'under the form. After signing out it is never tried by itself in that tab.',
    'admin_kerberos_realm': 'The realm whose people may sign in, in capitals (CORP.EXAMPLE). Empty: taken '
                            'from the base DN of the directory above (DC=corp,DC=example).',
    'admin_password_off': 'On: no field for a password anywhere on these pages - nobody signs in with a '
                          'password, local accounts neither; only Windows (Kerberos) or a certificate, '
                          'then the second step when it is on. Switched on only from a sign-in made '
                          'that way (so it is known to work). Kerberos and certificates both off: '
                          'passwords are taken again. Locked out: as root, otp --set admin_password_off=0.',
    'admin_cert': 'A certificate of the domain\u2019s authority - on a smart card, a YubiKey or in the '
                  'computer - signs its person in without a password: nginx asks for it on a port of its '
                  'own (below), never on 443. Checked here: the chain to an authority put in below, its '
                  'dates, a key usage for signing in, not revoked, the UPN in it looked up in the '
                  'directory above (the role of the groups). The second step, when it is on, is still '
                  'asked. Off: as until now.',
    'admin_cert_auto': 'On: the sign-in page goes to the certificate\u2019s port at once - the browser offers its '
                       'certificate, the card asks for its PIN - and shows the form only when that did not '
                       'work. With Windows tried by itself as well, Windows goes first and the certificate only '
                       'when this computer has no Windows ticket (not in the domain). Off: a button "Sign in with '
                       'a certificate" under the form. Never tried by itself again in a tab after Sign out or '
                       'after a refusal.',
    'admin_cert_port': 'Where nginx asks the browser for a certificate (8443: SELinux lets nginx have it '
                       'already) - a port of its own, not the balancer\u2019s own port (web_proxy_port). '
                       'Opened in the firewall for the administrators\u2019 networks.',
    'admin_cert_map': 'compat: the SID an AD CS writes into a certificate since KB5014754 must be the '
                      'account\u2019s when it is there; strong: it must be there (Microsoft\u2019s full '
                      'enforcement); upn: the UPN alone.',
    'admin_cert_crl': 'The CRL at the certificate\u2019s CRL Distribution Point (http), kept until its next '
                      'update: no CRL to be had, no sign-in. Off: revocation is not checked - a lost card '
                      'signs in until its account is switched off in AD.',
    'admin_cert_crl_ldap': 'A CRL Distribution Point in the directory (ldap:///CN=...,CN=CDP,CN=Public Key '
                           'Services,...) is read too - after the http ones - with the connection of the '
                           'directory set for administrators, never the host written in the address; only '
                           'a CDP object of the configuration\u2019s Public Key Services, only its CRL. '
                           'Off: only http.',
    'admin_cert_ocsp': 'off: the CRLs alone (as before). first: the OCSP responder (AD CS Online Responder) '
                       'of each certificate - and of each authority above it but the root - and its CRL '
                       'when it does not answer. only: OCSP alone - no answer, no sign-in. both: OCSP and '
                       'the CRL, both must say good. An answer is checked by openssl against the '
                       'authorities put in and used ten minutes at most.',
    'admin_cert_ocsp_url': 'An http address asked for every certificate instead of the one each names '
                           '(Authority Information Access) - for certificates issued before the responder '
                           'was there. Empty: each certificate\u2019s own.',
    'admin_cert_card': 'Only for a sign-in made with a certificate. off: nothing is watched. signout: the page '
                       'checks the card every few seconds - a new connection to the certificate\'s port the card '
                       'has to sign - and the first time it is not there the session ends and the sign-in page '
                       'comes. grace: the page says the card is out and waits; the session ends unless it is back '
                       'in time. Another card than the one signed in with ends it at once. The server ends a '
                       'watched session too when the card stays out; a page that stops asking (a tablet '
                       'asleep) is held - nothing answered - until a check finds the card again.',
    'admin_cert_card_s': 'How often the card is checked. Each check is a signature by the card (no PIN while it '
                         'stays in; a YubiKey with touch or PIN policy "always" asks every time - leave this off '
                         'for one). A tab in the background is checked about once a minute.',
    'admin_cert_card_grace_s': 'With grace: how long the card may be out before the session ends.',
    'admin_cert_card_unable': 'A browser whose very first check in the background does not find the card cannot '
                              'be checked at all - some browsers sign nothing for a page in the background, '
                              'though the card is in. allow: that sign-in is simply not watched, and Events say so '
                              'and why. signout: it is signed out as if the card were out - such a browser cannot '
                              'stay signed in with this on. Once a check has found the card, a later one that does '
                              'not is a card taken out, whatever this says.',
    'admin_2fa': 'After the password, every account - local or from the directory - gives a '
                 'code too. Its own, not a VPN token: the first time, the account chooses how '
                 'and sets it up (an authenticator app, a code sent to an address or a phone '
                 'it proves it has, or a passkey - Face ID, Touch ID, Windows Hello). Accounts → Reset the second step, or otp --reset-2fa NAME, '
                 'makes it choose again. Sign-ins already open stay open.',
    'admin_2fa_app': 'Offered when the second step is set up: a code from an app (Google or '
                     'Microsoft Authenticator…). With nothing else on, it is offered anyway.',
    'admin_2fa_mail': 'Offered only while mail is set up (Settings → Mail).',
    'admin_2fa_sms': 'Offered only while sending SMS is set up (Settings → Codes by e-mail and '
                     'SMS).',
    'admin_2fa_passkey': 'The face, a finger or the PIN of the device, after the password - never '
                         'instead of it: the device keeps the key (an iPad and an iPhone in the '
                         'iCloud Keychain, so on the person\'s other Apple devices too), this '
                         'server only its public half. Offered on these pages opened by a name '
                         'with a certificate the browser trusts (https://name/), not by an '
                         'address; the passkey works on that name only. Set up at the next '
                         'sign-in, as the other ways; reset the same way.',
    'isemon': 'Send every check of a code and every RADIUS packet to isemon, as syslog, in '
              'the very shape a totpcgi token server and its FreeRADIUS write - so isemon '
              'reads it with what it already has (<i>Settings → The OTP logs</i>, with '
              '<i>RADIUS detail</i> switched on).',
    'isemon_targets': 'Where to send them: <code>host</code>, <code>host:port</code>, '
                      'and <code>/udp</code>, <code>/tcp</code> or <code>/tls</code> after it - '
                      '<code>10.1.2.3:514/tcp</code>, <code>isemon.example.cz:6514/tls</code>. '
                      'Several, separated by commas. UDP is the default; TCP does not lose a line '
                      'when the network does; TLS is TCP encrypted - <i>Encrypted sending</i> '
                      'above sets it up.',
    'metrics': 'Each node answers <code>https://NODE/metrics</code> in Prometheus\u2019 format - '
               'RADIUS, the tokens, the database, the cluster, the certificates, the mail, the '
               'alerts. Asked with the token below.',
    'metrics_token': 'What Prometheus sends as <code>Authorization: Bearer ...</code>. Kept sealed; '
                     '<i>Make a token</i> below makes one and shows it once.',
    'metrics_from': 'The addresses or networks Prometheus asks from, <code>10.0.5.0/24, '
                    '2001:db8::/64</code>. Empty: from anywhere that reaches the pages, with the '
                    'token.',
    'ssh_gate_port': 'pam_radius of each node asks otp on 127.0.0.1 at this port, never from '
                     'the network - nothing to open in the firewall. Where something else has it, '
                     'each node takes the next free one of 18129-18199 by itself and tells its '
                     'pam_radius; each node\u2019s card above says which.',
    'snmp': 'Each node answers SNMPv3 itself - an agent of otp, no snmpd: the system group and '
            'otp\u2019s own objects (OTP-MIB, <code>deploy/OTP-MIB.txt</code>), read only. '
            'authPriv only: a user with a passphrase for each.',
    'snmp_port': '161 is SNMP\u2019s. Another where snmpd of the system has it already.',
    'snmp_bind': 'Empty: every address of the node. Or one of its addresses.',
    'snmp_from': 'The addresses or networks the monitoring asks from, <code>10.0.5.0/24, '
                 '192.0.2.7</code>. Empty: anybody with the user and its passphrases. The '
                 'firewall lets in these only.',
    'snmp_user': 'The SNMPv3 user (securityName) the monitoring asks as - the same on every '
                 'node.',
    'snmp_auth': 'HMAC of every message. SHA-256 or SHA-512; SHA-1 only for old monitoring.',
    'snmp_auth_pass': '12 characters at least. Kept sealed.',
    'snmp_priv': 'Every message encrypted. AES-256 is net-snmp\u2019s and Zabbix\u2019s '
                 '(\u201cAES256\u201d, not Cisco\u2019s \u201cAES256C\u201d).',
    'snmp_priv_pass': '12 characters at least - best not the same as the other. Kept sealed.',
    'snmp_contact': 'Who looks after it - as sysContact.0 says.',
    'snmp_location': 'Where it is - as sysLocation.0 says.',
    'snmp_traps': 'An SNMPv2 trap (authPriv) when something goes wrong - what the alerts see - '
                  'and when it is right again, from the node that sends the alerts.',
    'snmp_trap_to': 'host or host:port (162 by default), separated by commas. The receiver '
                    'knows the user with each node\u2019s engine ID (shown below).',
    'isemon_ca': 'The CA certificate (PEM) isemon’s certificate is signed by - otp’s own '
                 'authority when <i>Encrypted sending</i> made it. Empty: the system’s.',
    'isemon_verify': 'isemon’s certificate checked against the authority and its name against the '
                     'address it is sent to. Off: encrypted, but whoever answers is taken.',
    'isemon_mtls': 'Each node shows isemon a certificate from otp’s own authority (made and '
                   'renewed by the node itself), so isemon can take lines from otp’s nodes only.',
    'isemon_hostname': 'The host name on every line, which is the folder isemon’s rsyslog '
                       'files them under: <code>/var/log/remote/<this>/totp.cgi.log</code>. '
                       'isemon looks in <code>/var/log/remote/otp</code> unless told otherwise, '
                       'so <code>otp</code> needs nothing changed there. Empty: this machine’s '
                       'own short name.',
    'isemon_detail': 'The RADIUS packet behind every check - the person’s own address, '
                     'the device, the tunnel group - as <code>radius-detail</code> lines. isemon '
                     'puts them beside the check of the code.',
    'isemon_events': 'This daemon’s own events as well (a token made, a setting '
                     'changed), as <code>otp</code> lines. isemon does not read those; they '
                     'are for whatever else collects the syslog.',
    'isemon_max_bytes': 'A message longer than this is cut, with <code>...TRUNCATED</code> at '
                        'the end. rsyslog cuts at 2048 bytes over UDP unless '
                        '<code>$MaxMessageSize</code> says more on both machines.',
    'ship_files': 'The very same lines go into <code>/var/log/otp/totp.cgi.log</code> and '
                  '<code>/var/log/otp/radius-detail.log</code> as well, whether or not they are '
                  'sent. Something on this machine can then forward them, and they are there '
                  'to read when the network is not.',
    'retain_radius_days': 'How long every RADIUS request is kept. 0 keeps them for ever.',
    'retain_otp_days': 'How long every check of a code is kept. 0 keeps them for ever.',
    'retain_events_days': 'How long the events are kept. 0 keeps them for ever.',
    'backup_daily': 'A copy of the database once a day, into <code>/var/lib/otp/backups'
                    '</code>, with the key that opens the tokens beside it.',
    'backup_keep': 'How many of those copies are kept; the oldest goes first.',
    'rbackup': 'Each node makes its backup and sends it to every destination switched on, at '
               'the time below. Without it, only Back up now sends one.',
    'rbackup_at': 'When, as <code>HH:MM</code> on this machine’s clock.',
    'rbackup_every': 'daily, or weekly on the day below.',
    'rbackup_day': 'The day of a weekly backup: 1 is Monday, 7 Sunday.',
    'rbackup_keep': 'How many of this node’s backups each destination keeps; the oldest go '
                    'first, the newest never.',
    'rbackup_keep_days': 'Older ones are taken away too - 0: only the count above decides.',
    'rbackup_verify': 'The newest backup fetched back, opened with the password, every file checked, '
                      'the database read through and the tokens tried against the key in it - '
                      'nothing is put back. After every backup, or once a week.',
    'rbackup_password': 'Every backup is locked with it (AES-256, opened with otp or with openssl '
                        'alone). Keep it apart from the backups as well - in a password vault: '
                        'without it nobody, you included, opens them. Empty: the backups are '
                        'not locked, and anybody with one has every token.',
    'backup_at': 'When, as <code>HH:MM</code> on this machine’s clock.',
    'alerts': 'A mail when something is wrong - a node, the replication, a backup, a '
              'certificate, a disk, the clock, the directory, the SMS gateway - and when it is '
              'over. One node of a cluster sends them for both. Off until switched on.',
    'alerts_to': 'Addresses, separated by commas. The mail goes the way Settings → Mail says.',
    'alerts_delay_min': 'A problem shorter than this is not mailed - a node restarted by an '
                        'update is back in a few minutes. 0: at once.',
    'alerts_repeat_h': 'While it lasts, said again this often. 0: once only.',
    'alerts_resolved': 'A mail when what was mailed is over.',
    'alerts_nodes': 'The other node not heard from, a node not listening for RADIUS or in trouble '
                    'with it, the key that opens the tokens missing, two nodes under one name, the '
                    'nodes on different versions. (The replication and the database: their own, '
                    'below.)',
    'alerts_db': 'The replication stopped, or the database of a node in trouble. Not while a node '
                 'is in maintenance, being upgraded, updated or restarted, nor 10 min after - '
                 'the same outside of them is mailed.',
    'alerts_vrrp': 'The VIP address on no node or on both, a node whose keepalived gave it up '
                   '(FAULT) or is not running. Not during maintenance, upgrades, updates or '
                   'restarts, nor 10 min after.',
    'alerts_backup': 'A nightly copy older than 36 hours; a backup to the destinations that '
                     'failed, or none that went in time.',
    'alerts_cert_days': 'A certificate of a node or of the VIP address running out within so '
                        'many days. 0: never.',
    'alerts_disk_pct': 'A file system otp lives on fuller than this. 0: never.',
    'alerts_time': 'chrony out of sync, or the clock off by more than half a second - the codes '
                   'from the phones are worked out from it.',
    'alerts_updates': 'Security updates waiting, or a restart an update left - as System '
                      'updates last found them.',
    'alerts_dir': 'None of the servers of a directory answers a node.',
    'alerts_sms': 'Three SMS in a row that did not go.',
    'alerts_guard': 'Each source Sign-in protection blocks, as it is blocked.',
    'alerts_shipping': 'Sending to isemon or to the syslog servers (SIEM) failing on a node - not reached, refused, or lines dropped.',
    'alerts_snmp': 'SNMPv3 switched on and its agent on a node not listening (the port taken, refused), or its traps not going out.',
    'alerts_acme': 'ACME ordered a certificate and none came - said at once, not only once it is about to run out.',
    'alerts_upgrade': 'An upgrade of otp (Settings → Upgrades) that failed on a node, or one left stuck - and what an update left to be done by hand (To be done by hand, there).',
    'alerts_trial': 'A change of the network, the firewall or the SSH server on trial that was not kept and went back by itself - whoever made it may have lost the way in.',
    'alerts_dbguard': 'With the guard against writes to the database on: rows that reach root not as otp wrote them, refused - somebody may be writing to the database.',
    'alerts_mailq': 'Codes or tokens by mail that failed or ran out in the outgoing queue (Settings → Outgoing mail).',
    'alerts_split': 'A node that cannot reach the other one, or stepped aside, and codes let in on both while they were apart - with What the nodes do when they lose each other set to report it.',
    'alerts_clock': 'What the clock guard (Settings → Time) sees: a node stepped aside, no reference time server, a clock off, two clocks apart, the directory out of reach.',
    'alerts_repl_behind_mb': 'The replication running, but the other node this many MB behind - or apply or sync errors. 0: never (only a replication that stopped is mailed).',
    'alerts_selinux': 'A node where the SELinux card finds something not as otp needs it - a refusal, a label, a boolean, the module.',
    'alerts_hisec': 'What Settings → High security finds less safe than it could be - said once a day while it stays so.',
    'alerts_sso': 'Each sign-in by the load balancer or WAF the enrolment pages refuse, as it is refused - wrong key, not from a balancer, a name the directory does not know.',
    'alerts_url': 'Where the links in the mails lead, <code>https://otp.example.cz/admin/</code>. '
                  'Empty: this machine’s name.',
    'report': 'A report of the period by mail: the sign-ins by day, who was refused and why, '
              'who signed in most, the clients, the blocked sources, the sign-ins to the '
              'administration, the events worth a look, the tokens, the servers and what is '
              'wrong now. One node of a cluster sends it.',
    'report_to': 'Addresses, separated by commas. Empty: the ones the alerts go to.',
    'alerts_lang': 'Czech or English, for the alerts and the test. Empty: the language of the mails.',
    'report_lang': 'Czech or English, for the report. Empty: the language of the alerts.',
    'dirrep': 'A report by mail of the accounts in the directory (Active Directory, LDAP) that own a '
              'token and are not as they should be: gone from the directory while the token is '
              'still here, switched off, locked out, the password or the account expired or about '
              'to, the tokens not used for long, the accounts that could not be looked at. As '
              'they are at the time it is made - from what the background look at the accounts '
              'found (Tokens, every few hours as set there). Its own addresses, schedule and '
              'contents below. One node of a cluster sends it.',
    'dirrep_to': 'Addresses, separated by commas - the people who look after the accounts. Empty: '
                 'the ones the report goes to, else the alerts\u2019.',
    'dirrep_every': 'A day, a week or a month - each one says how the accounts are then, and marks '
                    'what is new since the one before.',
    'dirrep_day': 'The day a weekly directory report goes.',
    'dirrep_at': 'When, as <code>HH:MM</code> on this machine\u2019s clock.',
    'dirrep_missing': 'The account is no longer in the directory - deleted or renamed - but its '
                      'token is still here.',
    'dirrep_disabled': 'The account is switched off in the directory.',
    'dirrep_locked': 'The directory has locked the account out (too many wrong passwords).',
    'dirrep_pw_expired': 'The account\u2019s password has expired - a sign-in with it fails until '
                         'it is changed.',
    'dirrep_expired': 'The account itself has expired (accountExpires).',
    'dirrep_pw_soon': 'The password expires within so many days (Active Directory\u2019s '
                      'msDS-UserPasswordExpiryTimeComputed). 0: not in the report.',
    'dirrep_acct_soon': 'The account expires within so many days. 0: not in the report.',
    'dirrep_idle': 'Tokens not used to sign in for so many days, or never since they were made - '
                   'whether or not their realm has a directory. 0: not in the report.',
    'dirrep_unchecked': 'Tokens of a realm with a directory whose owner could not be looked at, or '
                        'not lately - a directory that did not answer, or the look switched off.',
    'dirrep_quiet': 'On: when none of the above holds an account, the report is not sent. Off: it '
                    'goes all the same and says all is well.',
    'osup_check': 'Each node looks what dnf (or apt) has waiting, every day at the time below - '
                  'for the cards here, the alerts and the report. Nothing is put in.',
    'osup_check_at': 'When, as <code>HH:MM</code> on this machine’s clock.',
    'osup_auto': 'The updates put in by themselves in the window below, one node at a time as '
                 'by hand - each out of service while it is updated, the VIP address on the '
                 'other. Off until switched on.',
    'osup_auto_what': 'Only the security updates (dnf --security, unattended-upgrade on apt), '
                      'or every update.',
    'osup_auto_every': 'A day, a week or a month.',
    'osup_auto_day': 'The day a weekly update goes.',
    'osup_auto_at': 'When, as <code>HH:MM</code> - a quiet hour, away from the backups.',
    'osup_auto_reboot': 'A node that needs a restart after the update - restarted by itself, '
                        'one after the other, or offered on the page.',
    'power_auto': 'The nodes restarted in the window below, one after the other, each out of '
                  'service while it is. Off until switched on.',
    'power_auto_every': 'A week or a month.',
    'power_auto_day': 'The day a weekly restart goes.',
    'power_auto_at': 'When, as <code>HH:MM</code> on this machine’s clock.',
    'power_auto_needed': 'Only the nodes an update left waiting for a restart; off: every node, '
                         'every time.',
    'siem': 'Every event and every sign-in, as syslog (RFC 5424), to the servers below - '
            'from each node, as it happens. Sent by a thread of its own: a sign-in never waits '
            'for it. Off until switched on.',
    'siem_targets': '<code>tls://siem.example.cz:6514</code>, <code>tcp://host:514</code> or '
                    '<code>udp://host:514</code>, separated by commas.',
    'siem_format': 'What the message is, after the syslog header.',
    'siem_events': 'All that the Events page lists: a setting changed, a token made, a node '
                   'gone, a source blocked.',
    'siem_signins': 'Each Access-Request: who, from where, let in or refused and why. The code '
                    'typed is never sent.',
    'siem_facility': '13 (log audit) is the usual; 16-23 are local0-local7, 10 authpriv.',
    'siem_hostname': 'The host name on every line. Empty: the node’s name.',
    'siem_verify': 'Off only for a test: anyone between could read and change the lines.',
    'siem_ca': 'The CA certificate (PEM) the server’s certificate is signed by, where it is not '
               'one the system trusts already.',
    'proxy': 'An HTTP proxy for what is switched on below, and for nothing else; all of them '
             'off, it is used nowhere. Mail, Active Directory, the database, syslog, isemon, '
             'the backups, the other node and the VIP address’s check never use it.',
    'proxy_url': '<code>http://proxy.example.cz:3128</code>',
    'proxy_user': 'Where the proxy asks for one. Empty: none.',
    'proxy_password': 'Kept sealed, like the other passwords.',
    'proxy_no': 'Names and addresses reached without it, separated by commas: '
                '<code>.example.cz</code> is every name under it, <code>10.0.0.0/8</code> a net.',
    'proxy_update': 'Looking for a new version of otp and fetching it (Upgrades).',
    'proxy_os': 'dnf or apt fetch the updates of System updates through it.',
    'proxy_acme': 'Ordering and renewing the certificates, and the CA’s renewal window. A proxy '
                  'down then stops the renewals - they are tried again, well before one runs out.',
    'proxy_acme_dns': 'The TXT record put in and taken away again (DNS-01) through the API of '
                      'deSEC, Cloudflare or acme-dns. RFC 2136 updates are DNS, never through it.',
    'proxy_sms': 'The HTTP SMS gateway asked through it. A proxy down then stops the codes by '
                 'SMS - leave it off unless the gateway can be reached no other way.',
    'logs_journal_mb': 'How much room systemd’s journal may take on each node; the oldest goes '
                       'first. 0: as the system has it.',
    'logs_journal_days': 'Nothing older is kept. 0: as the system has it.',
    'logs_keep': 'How many old files of /var/log/otp are kept, one a day.',
    'logs_max_mb': 'A file bigger than this is put aside sooner than once a day.',
    'acme': 'The certificates ordered from the CA by HTTP-01 and renewed by themselves - port 80 '
            'of the name must reach a node. In a cluster the answer is kept in the database, so '
            'whichever node has the VIP address gives it. Off until switched on.',
    'acme_email': 'Where the CA writes when a certificate runs out unrenewed. Empty: none.',
    'acme_ca': 'Let\u2019s Encrypt, its staging (certificates browsers do not trust - to try '
               'it), or another.',
    'acme_url': 'The directory of another ACME CA, <code>https://ca.example.cz/acme/acme/directory</code>.',
    'acme_ca_pem': 'The CA\u2019s root (PEM), where the system does not trust it already.',
    'acme_for': 'Which certificates are ordered.',
    'acme_node_name': 'The name a node\u2019s own certificate is for - each node its own, the others\u2019 '
                      'under the box. Empty: the name of the certificate it has now, else its full host '
                      'name. The VIP address\u2019s: <i>Its name\u2026</i> on its card above.',
    'acme_days': 'Let\u2019s Encrypt\u2019s certificates last 90 days; 30 is what it advises.',
    'acme_profile': 'What the CA makes the certificate as, where it offers profiles (Let\u2019s '
                    'Encrypt does): shortlived lasts 6 days and is renewed every two or three - '
                    'no revoking needed if its key is lost. Another CA without profiles: its own.',
    'acme_key': 'Let\u2019s Encrypt takes RSA keys of 2048, 3072 or 4096 bits and ECDSA keys on P-256 or P-384. '
                'Both - what Let\u2019s Encrypt advises - orders two certificates for the name: RSA served by default, '
                'the much smaller ECDSA one to the clients that say they take it.',
    'acme_account_key': 'The key the account with the CA signs with - never one of a certificate. '
                        'RSA 2048, 3072, 4096 or ECDSA P-256, P-384. A change makes a new account at the next order.',
    'acme_challenge': 'HTTP-01 needs port 80 of the name reachable from the internet (or from the CA, '
                      'for a CA of your own). DNS-01 needs nothing open: the CA reads a TXT record.',
    'acme_dns': 'By hand the order waits up to an hour for you; the others renew by themselves.',
    'acme_dns_server': 'The primary DNS server of the zone, <code>ns1.example.cz</code> or with a port '
                       '<code>10.0.0.53:53</code>.',
    'acme_dns_zone': 'Where the record goes, <code>example.cz</code>. Empty: as the server finds it.',
    'acme_dns_tsig_name': 'As the DNS server knows it, <code>otp-acme.</code>; allowed to update '
                          '_acme-challenge records only.',
    'acme_dns_tsig_alg': 'As the key was made (tsig-keygen makes hmac-sha256).',
    'acme_dns_tsig_secret': 'The key\u2019s secret (base64). Kept sealed; written to a file only otp '
                            'reads for the moment nsupdate runs.',
    'acme_dns_token': 'A token with Zone - DNS - Edit for the zone. Kept sealed.',
    'acme_dns_url': '<code>https://auth.acme-dns.example.cz</code>; _acme-challenge.NAME is a CNAME to '
                    'the subdomain below.',
    'acme_dns_user': 'From the registration at acme-dns.',
    'acme_dns_key': 'From the registration at acme-dns. Kept sealed.',
    'acme_dns_subdomain': 'From the registration at acme-dns.',
    'acme_dns_wait': 'How long the record is given to reach every DNS server before the CA is asked.',
    'acme_resolvers': 'The DNS servers asked for everything on this page: the address of the CA and '
                      'of the DNS API, <i>Check DNS</i>, <i>Try port 80</i>, and whether the TXT '
                      'record can be seen before the CA is asked - <code>1.1.1.1, 9.9.9.9</code> '
                      'to see what the internet sees. Empty: the machine\u2019s own '
                      '(/etc/resolv.conf).',
    'acme_desec_domain': 'Your domain at deSEC, <code>example.dedyn.io</code> (free) or one of your own '
                         'whose DNS is there. The records go into it; your DNS has a CNAME to it for each '
                         'name - <i>In your DNS</i> above says which.',
    'acme_desec_token': 'A token from deSEC (Token management) - one that may change this domain\u2019s '
                        'records. Kept sealed.',
    'acme_dns_alias': 'A zone the records go into instead of the name\u2019s own '
                      '(<code>acme.example.net</code>), each name with a CNAME to it in your DNS - '
                      '<i>In your DNS</i> above says which. Empty: _acme-challenge.NAME itself.',
    'report_every': 'A day, a week (Monday to Sunday) or a month - the one that has just ended.',
    'report_day': 'The day a weekly report goes.',
    'report_at': 'When, as <code>HH:MM</code> on this machine’s clock.',
    'db_engine': 'Where everything is kept: the tokens, the clients, the realms, the '
                 'settings, the logs. A file on this machine needs nothing; MariaDB and '
                 'PostgreSQL need their server and their Python driver.',
    'db_host': 'The database server’s address.',
    'db_port': '0 is the engine’s usual one: 3306 or 5432.',
    'db_name': 'The database on that server. It has to exist; the tables are made in it.',
    'db_user': 'The account this daemon signs in to the database with.',
    'db_password': 'Its password.',
    'db_timeout_s': 'How long to wait for the server before saying it cannot be reached.',
    'db_tls': 'TLS to a database on another machine - and to the other node of a cluster '
              'until Settings → High availability encrypts that link with its own setting. '
              'Empty: as the '
              'driver decides - encrypted where the server offers it, and nothing stops '
              'somebody on the way from saying it does not. require: always encrypted. '
              'verify-full: encrypted, and the server\'s certificate checked against the '
              'authority below and the host name - the only one that stops somebody in '
              'between. The server must have TLS switched on.',
    'db_tls_ca': 'The file of the authority that signed the database server\'s certificate, '
                 'for verify-ca and verify-full: /etc/otp/db-ca.pem.',
    'node_name': 'What this server is called among the nodes of a cluster - in the list of nodes, in its events and on the pages it answers. Kept in config.json, since it belongs to this machine and not to the database both share. Empty: the machine\'s own name.',
    'site_name': 'The name at the top of the administration pages. Empty: the machine’s '
                 'own name.',
    'ui_lang': 'The language every page opens in until somebody chooses another for '
               'themselves.',
    'ui_look': 'How every page looks until somebody chooses another look for themselves: '
               'Classic, as the pages always were, or Spectro - flat, calm, a type of its own, '
               'dark, light or as the device is set.',
    'ui_theme': 'The Spectro look\'s colours for everybody who has not chosen their own: dark, '
                'light, or as each device is set (and changing with it). The Classic look is '
                'dark whatever this says.',
    'db_local_card': 'PostgreSQL or MariaDB on the same machine as otp drawn as a database '
                     'server, in a card above Encryption to the database server: a tile for each '
                     'node’s own - its version, running for how long, TLS and its certificate, '
                     'the connections, its data’s disk, the memory, the processors and the load. '
                     'Each node looks at its own every 30 s with its own connection and tells the '
                     'other node in its row of the database, as it does everything else - no '
                     'agent, nothing more opened or allowed. Off: nothing of it is read, written '
                     'or shown. Not for SQLite, nor with otp-db-agent (which has a card of its '
                     'own).',
    'perf_meter': 'How busy the server is - the processor, the memory, the disks and the '
                  'network - beside the state at the top of every page, for full '
                  'administrators; pointed at, each part shows its details. In a cluster both '
                  'nodes, each with its name. Each administrator chooses how it looks under '
                  'the account\'s name at the top right. Off, nothing is read or written for it, '
                  'on any node.',
    'api_port': 'The port on 127.0.0.1 the web pages ask this daemon on. The pages read it '
                'from <code>/run/otp/api-port</code>, written when the daemon starts.',
    'debug': 'Write everything into <code>/var/log/otp/otp.log</code>. Loud: for finding '
             'something out, not for leaving on.',
    'debug_radius': 'Every request, every step of its decision.',
    'debug_ldap': 'Every question asked of a directory and how many answers came back. Never '
                  'a password.',
    'debug_api': 'Every API call the web pages make.',
    'debug_codes': 'Every code sent by e-mail and SMS, step by step: each request to the SMS gateway and its answer with how long it took, each line of the conversation with the mail server. Passwords, tokens and the messages themselves are never written.',
}

# A line under the box where the whole of SAYS is long (1.0.156): the whole is
# shown when the pointer rests on the name or its (i).
SAYS_SHORT = {
    'names_czsk_letters': 'á č ď é ě í ľ ň ó ř š ť ú ů ý ž in sign-in names. Off: letters '
                          'without accents only.',
    'names_any_letters': 'Cyrillic, Greek, ł, ß, ö... in sign-in names - and the Czech ones too.',
}

# Which settings sit on which page of Settings, in order. A setting the
# daemon knows and this does not name lands on "Everything else".
PANES = {
    'realms': ['default_realm'],
    'guard': ['radius_guard', 'radius_guard_tries', 'radius_guard_names',
              'radius_guard_window_min', 'radius_guard_block_min', 'radius_guard_trusted',
              'dir_pw_tries', 'dir_pw_window_min'],
    # Where the change they take back is made (1.0.150), not under sign-ins.
    'network': ['net_confirm_min'],
    'fw': ['fw_confirm_min', 'web_proxy', 'web_proxy_from', 'web_proxy_header', 'web_proxy_recursive',
           'web_proxy_port'],
    'radius': ['radius_bind', 'radius_auth_port', 'radius_acct_port', 'radius_status_server',
               'radius_reply_ma', 'radius_dup_window_s', 'radius_workers',
               'radius_unknown_log', 'radius_reject_delay_ms', 'radius_reject_reason',
               'radius_ma_sticky'],
    'tokens': ['totp_issuer', 'totp_label', 'totp_digits', 'totp_period', 'totp_algorithm',
               'totp_window', 'totp_disallow_reuse', 'rate_limit_tries', 'rate_limit_s',
               'lockout_after', 'lockout_min', 'admin_show_key', 'token_trash_days', 'dir_check', 'dir_check_hours',
               'scratch_count', 'scratch_digits', 'token_names_case', 'names_czsk_letters',
               'names_any_letters'],
    'portal': ['portal', 'portal_title', 'portal_realm', 'portal_hint', 'portal_who',
               'portal_groups', 'portal_first_code', 'portal_first_sms_attr', 'portal_confirm',
               'portal_reissue',
               'portal_show_secret',
               'portal_scratch', 'portal_codes_view', 'portal_session_min', 'portal_tries', 'portal_wait_min',
               'portal_help'],
    # Signed in by the balancer (1.0.239): a card of its own on the enrolment pages' pane.
    'portalsso': ['portal_sso', 'portal_sso_from', 'portal_sso_header', 'portal_sso_key',
                  'portal_sso_logout'],
    'isemon': ['isemon', 'isemon_targets', 'isemon_hostname', 'isemon_detail',
               'isemon_events', 'isemon_max_bytes', 'isemon_verify', 'isemon_mtls',
               'isemon_ca', 'ship_files'],
    'people': ['session_hours', 'session_idle_min', 'login_tries', 'login_wait_min',
               'admin_2fa', 'admin_2fa_app', 'admin_2fa_mail', 'admin_2fa_sms', 'admin_2fa_passkey',
               'admin_directory', 'admin_group_full', 'admin_group_token',
               'admin_group_readonly'],
    # The ways of signing in to these pages (1.0.277): a card each on the Accounts pane, their
    # switches beside what each card says and shows - Windows, a certificate, and the sign-in page
    # with the one setting the two share.
    'kerberos': ['admin_kerberos', 'admin_kerberos_auto', 'admin_kerberos_realm'],
    'certlogin': ['admin_cert', 'admin_cert_auto', 'admin_cert_port', 'admin_cert_map', 'admin_cert_crl',
                  'admin_cert_crl_ldap', 'admin_cert_ocsp', 'admin_cert_ocsp_url', 'admin_cert_card',
                  'admin_cert_card_s', 'admin_cert_card_grace_s', 'admin_cert_card_unable'],
    'signin': ['admin_password_off'],
    'db': ['db_engine', 'db_host', 'db_port', 'db_name', 'db_user', 'db_password',
           'db_timeout_s', 'db_tls', 'db_tls_ca', 'db_local_card', 'backup_daily',
           'backup_keep', 'backup_at', 'retain_radius_days', 'retain_otp_days', 'retain_events_days'],
    'ha': ['node_name'],
    'backup': ['rbackup', 'rbackup_at', 'rbackup_every', 'rbackup_day', 'rbackup_keep',
               'rbackup_keep_days', 'rbackup_password', 'rbackup_verify'],
    'osup': ['osup_check', 'osup_check_at', 'osup_auto', 'osup_auto_what', 'osup_auto_every',
             'osup_auto_day', 'osup_auto_at', 'osup_auto_reboot'],
    'power': ['power_auto', 'power_auto_every', 'power_auto_day', 'power_auto_at',
              'power_auto_needed'],
    'hisec': ['high_security', 'db_guard'],
    'siem': ['siem', 'siem_targets', 'siem_format', 'siem_events', 'siem_signins',
             'siem_facility', 'siem_hostname', 'siem_verify', 'siem_ca'],
    'proxy': ['proxy', 'proxy_url', 'proxy_user', 'proxy_password', 'proxy_no', 'proxy_update',
              'proxy_os', 'proxy_acme', 'proxy_acme_dns', 'proxy_sms'],
    'sshd': ['ssh_gate_port'],
    'monitor': ['snmp', 'snmp_port', 'snmp_bind', 'snmp_from', 'snmp_user', 'snmp_auth',
                'snmp_auth_pass', 'snmp_priv', 'snmp_priv_pass', 'snmp_contact', 'snmp_location',
                'snmp_traps', 'snmp_trap_to', 'metrics', 'metrics_token', 'metrics_from'],
    'logs': ['logs_journal_mb', 'logs_journal_days', 'logs_keep', 'logs_max_mb'],
    'acme': ['acme', 'acme_for', 'acme_email', 'acme_ca', 'acme_url', 'acme_ca_pem',
             'acme_node_name', 'acme_days', 'acme_key', 'acme_account_key', 'acme_profile', 'acme_challenge', 'acme_dns',
             'acme_dns_server', 'acme_dns_zone', 'acme_dns_tsig_name', 'acme_dns_tsig_alg',
             'acme_dns_tsig_secret', 'acme_dns_token', 'acme_dns_url', 'acme_dns_user',
             'acme_dns_key', 'acme_dns_subdomain', 'acme_desec_domain', 'acme_desec_token',
             'acme_dns_alias', 'acme_dns_wait', 'acme_resolvers'],
    'alerts': ['alerts', 'alerts_to', 'alerts_delay_min', 'alerts_repeat_h', 'alerts_resolved',
               'alerts_nodes', 'alerts_db', 'alerts_vrrp', 'alerts_backup', 'alerts_cert_days', 'alerts_disk_pct',
               'alerts_time', 'alerts_updates', 'alerts_dir', 'alerts_sms', 'alerts_guard',
               'alerts_shipping', 'alerts_snmp', 'alerts_acme', 'alerts_upgrade', 'alerts_trial', 'alerts_dbguard', 'alerts_mailq', 'alerts_split', 'alerts_clock', 'alerts_repl_behind_mb', 'alerts_selinux', 'alerts_hisec', 'alerts_sso',
               'alerts_lang', 'alerts_url', 'report', 'report_to', 'report_lang', 'report_every', 'report_day', 'report_at',
               'dirrep', 'dirrep_to', 'dirrep_every', 'dirrep_day', 'dirrep_at', 'dirrep_missing',
               'dirrep_disabled', 'dirrep_locked', 'dirrep_pw_expired', 'dirrep_expired',
               'dirrep_pw_soon', 'dirrep_acct_soon', 'dirrep_idle', 'dirrep_unchecked',
               'dirrep_quiet'],
    'codes': ['code_digits', 'code_ttl_s', 'code_tries', 'code_send_max',
              'code_send_window_min', 'code_lang', 'code_mail_fmt', 'sms_mode', 'sms_url', 'sms_method',
              'sms_body', 'sms_headers', 'sms_token', 'sms_spool_dir', 'sms_prefix',
              'sms_ok_status', 'sms_tel_host', 'sms_tel_https', 'sms_tel_verify',
              'sms_tel_user', 'sms_tel_password', 'sms_tel_api', 'sms_tel_modem', 'sms_plain'],
    'mail': ['mail_mode', 'smtp_host', 'smtp_port', 'smtp_security', 'smtp_auth', 'smtp_user',
             'smtp_password', 'smtp_verify', 'smtp_timeout_s', 'mail_direct_port', 'mail_direct_tls', 'mail_dns', 'mail_from',
             'mail_from_name', 'mail_reply_to', 'mail_helo', 'mail_lang', 'mail_codes',
             'mail_retry_hours', 'mail_keep_days'],
    'upgrade': ['upgrade_check', 'upgrade_url', 'upgrade_downgrade'],
    'look': ['ui_look', 'ui_theme'],
    'about': ['site_name', 'ui_lang', 'perf_meter', 'api_port', 'debug', 'debug_radius', 'debug_ldap',
              'debug_api', 'debug_codes'],
}

# A setting that only means something while another one says so. Shown
# greyed out with the reason beside it, as on isemon.
ONLY_WHEN = {
    'ui_theme': ['ui_look', 'spectro'],
    'radius_guard_tries': ['radius_guard', '1'], 'radius_guard_names': ['radius_guard', '1'],
    # The directory passwords' caps with it (1.0.241): one switch for the guessing guards.
    'dir_pw_tries': ['radius_guard', '1'], 'dir_pw_window_min': ['radius_guard', '1'],
    'radius_guard_window_min': ['radius_guard', '1'],
    'radius_guard_block_min': ['radius_guard', '1'],
    'radius_guard_trusted': ['radius_guard', '1'],
    'web_proxy_from': ['web_proxy', '1'], 'web_proxy_header': ['web_proxy', '1'],
    'web_proxy_recursive': ['web_proxy', '1'], 'web_proxy_port': ['web_proxy', '1'],
    'portal_title': ['portal', '1'], 'portal_realm': ['portal', '1'],
    'portal_hint': ['portal', '1'], 'portal_who': ['portal', '1'],
    'portal_groups': ['portal_who', 'groups'], 'portal_confirm': ['portal', '1'],
    'portal_first_code': ['portal', '1'],
    'portal_first_sms_attr': ['portal_first_code', 'off-not'],
    'portal_reissue': ['portal', '1'], 'portal_show_secret': ['portal', '1'],
    'portal_scratch': ['portal', '1'], 'portal_session_min': ['portal', '1'],
    'portal_help': ['portal', '1'], 'portal_tries': ['portal', '1'],
    'portal_sso_from': ['portal_sso', '1'], 'portal_sso_header': ['portal_sso', '1'],
    'portal_sso_key': ['portal_sso', '1'], 'portal_sso_logout': ['portal_sso', '1'],
    'portal_wait_min': ['portal', '1'],
    'isemon_targets': ['isemon', '1'], 'isemon_hostname': ['isemon', '1'],
    'isemon_detail': ['isemon', '1'], 'isemon_events': ['isemon', '1'],
    'isemon_max_bytes': ['isemon', '1'], 'isemon_ca': ['isemon', '1'],
    'metrics_token': ['metrics', '1'], 'metrics_from': ['metrics', '1'],
    'snmp_port': ['snmp', '1'], 'snmp_bind': ['snmp', '1'], 'snmp_from': ['snmp', '1'],
    'snmp_user': ['snmp', '1'], 'snmp_auth': ['snmp', '1'], 'snmp_auth_pass': ['snmp', '1'],
    'snmp_priv': ['snmp', '1'], 'snmp_priv_pass': ['snmp', '1'], 'snmp_contact': ['snmp', '1'],
    'snmp_location': ['snmp', '1'], 'snmp_traps': ['snmp', '1'],
    'snmp_trap_to': ['snmp_traps', '1'],
    'isemon_verify': ['isemon', '1'], 'isemon_mtls': ['isemon', '1'],
    'admin_group_full': ['admin_directory', '*'], 'admin_group_token': ['admin_directory', '*'],
    'admin_group_readonly': ['admin_directory', '*'],
    'admin_kerberos': ['admin_directory', '*'],
    'admin_kerberos_auto': ['admin_kerberos', '1'], 'admin_kerberos_realm': ['admin_kerberos', '1'],
    'admin_password_off': ['admin_directory', '*'],
    'admin_cert': ['admin_directory', '*'], 'admin_cert_port': ['admin_cert', '1'],
    'admin_cert_map': ['admin_cert', '1'], 'admin_cert_crl': ['admin_cert', '1'],
    'admin_cert_crl_ldap': ['admin_cert_crl', '1'], 'admin_cert_ocsp': ['admin_cert', '1'],
    'admin_cert_ocsp_url': ['admin_cert_ocsp', 'off-not'], 'admin_cert_auto': ['admin_cert', '1'],
    'admin_cert_card': ['admin_cert', '1'], 'admin_cert_card_s': ['admin_cert_card', 'off-not'],
    'admin_cert_card_grace_s': ['admin_cert_card', 'grace'], 'admin_cert_card_unable': ['admin_cert_card', 'off-not'],
    'admin_2fa_app': ['admin_2fa', '1'], 'admin_2fa_mail': ['admin_2fa', '1'],
    'admin_2fa_sms': ['admin_2fa', '1'],
    'admin_2fa_passkey': ['admin_2fa', '1'],
    'db_host': ['db_engine', 'sqlite-not'], 'db_port': ['db_engine', 'sqlite-not'],
    'db_name': ['db_engine', 'sqlite-not'], 'db_user': ['db_engine', 'sqlite-not'],
    'db_password': ['db_engine', 'sqlite-not'], 'db_timeout_s': ['db_engine', 'sqlite-not'],
    'db_local_card': ['db_engine', 'sqlite-not'],
    'backup_keep': ['backup_daily', '1'], 'backup_at': ['backup_daily', '1'],
    'rbackup_at': ['rbackup', '1'], 'rbackup_every': ['rbackup', '1'],
    'rbackup_day': ['rbackup_every', 'weekly'],
    'alerts_to': ['alerts', '1'], 'alerts_delay_min': ['alerts', '1'],
    'alerts_repeat_h': ['alerts', '1'], 'alerts_resolved': ['alerts', '1'],
    'alerts_nodes': ['alerts', '1'], 'alerts_backup': ['alerts', '1'],
    'alerts_db': ['alerts', '1'], 'alerts_vrrp': ['alerts', '1'],
    'alerts_cert_days': ['alerts', '1'], 'alerts_disk_pct': ['alerts', '1'],
    'alerts_time': ['alerts', '1'], 'alerts_updates': ['alerts', '1'],
    'alerts_dir': ['alerts', '1'], 'alerts_sms': ['alerts', '1'], 'alerts_guard': ['alerts', '1'],
    'alerts_shipping': ['alerts', '1'], 'alerts_snmp': ['alerts', '1'], 'alerts_acme': ['alerts', '1'], 'alerts_upgrade': ['alerts', '1'], 'alerts_trial': ['alerts', '1'], 'alerts_dbguard': ['alerts', '1'], 'alerts_mailq': ['alerts', '1'], 'alerts_split': ['alerts', '1'], 'alerts_clock': ['alerts', '1'], 'alerts_repl_behind_mb': ['alerts', '1'], 'alerts_selinux': ['alerts', '1'], 'alerts_hisec': ['alerts', '1'], 'alerts_sso': ['alerts', '1'],
    'report_to': ['report', '1'], 'report_every': ['report', '1'],
    'alerts_lang': ['alerts', '1'], 'report_lang': ['report', '1'],
    'dirrep_to': ['dirrep', '1'], 'dirrep_every': ['dirrep', '1'], 'dirrep_at': ['dirrep', '1'],
    'dirrep_day': ['dirrep_every', 'weekly'], 'dirrep_missing': ['dirrep', '1'],
    'dirrep_disabled': ['dirrep', '1'], 'dirrep_locked': ['dirrep', '1'],
    'dirrep_pw_expired': ['dirrep', '1'], 'dirrep_expired': ['dirrep', '1'],
    'dirrep_pw_soon': ['dirrep', '1'], 'dirrep_acct_soon': ['dirrep', '1'],
    'dirrep_idle': ['dirrep', '1'], 'dirrep_unchecked': ['dirrep', '1'],
    'dirrep_quiet': ['dirrep', '1'],
    'dir_check_hours': ['dir_check', '1'],
    'osup_check_at': ['osup_check', '1'], 'osup_auto_what': ['osup_auto', '1'],
    'osup_auto_every': ['osup_auto', '1'], 'osup_auto_day': ['osup_auto_every', 'weekly'],
    'osup_auto_at': ['osup_auto', '1'], 'osup_auto_reboot': ['osup_auto', '1'],
    'power_auto_every': ['power_auto', '1'], 'power_auto_day': ['power_auto_every', 'weekly'],
    'power_auto_at': ['power_auto', '1'], 'power_auto_needed': ['power_auto', '1'],
    'siem_targets': ['siem', '1'], 'siem_format': ['siem', '1'], 'siem_events': ['siem', '1'],
    'siem_signins': ['siem', '1'], 'siem_facility': ['siem', '1'],
    'siem_hostname': ['siem', '1'], 'siem_verify': ['siem', '1'], 'siem_ca': ['siem', '1'],
    'proxy_url': ['proxy', '1'], 'proxy_user': ['proxy', '1'], 'proxy_password': ['proxy', '1'],
    'proxy_no': ['proxy', '1'], 'proxy_update': ['proxy', '1'], 'proxy_os': ['proxy', '1'],
    'proxy_acme': ['proxy', '1'], 'proxy_acme_dns': ['proxy', '1'], 'proxy_sms': ['proxy', '1'],
    'acme_for': ['acme', '1'], 'acme_email': ['acme', '1'], 'acme_ca': ['acme', '1'],
    'acme_url': ['acme_ca', 'custom'], 'acme_ca_pem': ['acme_ca', 'custom'],
    'acme_node_name': ['acme_for', 'vip-not'], 'acme_days': ['acme', '1'], 'acme_key': ['acme', '1'], 'acme_account_key': ['acme', '1'], 'acme_profile': ['acme', '1'],
    'acme_challenge': ['acme', '1'], 'acme_dns': ['acme_challenge', 'dns-01'],
    'acme_dns_wait': ['acme_challenge', 'dns-01'],
    'acme_dns_server': ['acme_dns', 'rfc2136'], 'acme_dns_zone': ['acme_dns', 'rfc2136'],
    'acme_dns_tsig_name': ['acme_dns', 'rfc2136'], 'acme_dns_tsig_alg': ['acme_dns', 'rfc2136'],
    'acme_dns_tsig_secret': ['acme_dns', 'rfc2136'], 'acme_dns_token': ['acme_dns', 'cloudflare'],
    'acme_dns_url': ['acme_dns', 'acmedns'], 'acme_dns_user': ['acme_dns', 'acmedns'],
    'acme_dns_key': ['acme_dns', 'acmedns'], 'acme_dns_subdomain': ['acme_dns', 'acmedns'],
    'acme_desec_domain': ['acme_dns', 'desec'], 'acme_desec_token': ['acme_dns', 'desec'],
    'acme_dns_alias': ['acme_dns', 'acmedns-not'], 'acme_resolvers': ['acme', '1'],
    'report_day': ['report_every', 'weekly'], 'report_at': ['report', '1'],
    'debug_radius': ['debug', '1'], 'debug_ldap': ['debug', '1'], 'debug_api': ['debug', '1'], 'debug_codes': ['debug', '1'],
    'smtp_host': ['mail_mode', 'smtp'], 'smtp_port': ['mail_mode', 'smtp'],
    'smtp_security': ['mail_mode', 'smtp'], 'smtp_auth': ['mail_mode', 'smtp'],
    'smtp_user': ['smtp_auth', 'none-not'], 'smtp_password': ['smtp_auth', 'none-not'],
    'smtp_verify': ['mail_mode', 'off-not'], 'smtp_timeout_s': ['mail_mode', 'off-not'],
    'mail_direct_port': ['mail_mode', 'direct'], 'mail_dns': ['mail_mode', 'direct'], 'mail_direct_tls': ['mail_mode', 'direct'], 'mail_from': ['mail_mode', 'off-not'],
    'mail_from_name': ['mail_mode', 'off-not'], 'mail_reply_to': ['mail_mode', 'off-not'],
    'mail_helo': ['mail_mode', 'off-not'], 'mail_lang': ['mail_mode', 'off-not'],
    'mail_codes': ['mail_mode', 'off-not'],
    'mail_retry_hours': ['mail_mode', 'off-not'], 'mail_keep_days': ['mail_mode', 'off-not'],
    'sms_url': ['sms_mode', 'http'], 'sms_method': ['sms_mode', 'http'],
    'sms_body': ['sms_mode', 'http'], 'sms_headers': ['sms_mode', 'http'],
    'sms_token': ['sms_mode', 'http'], 'sms_ok_status': ['sms_mode', 'http'],
    'sms_spool_dir': ['sms_mode', 'spool'], 'sms_prefix': ['sms_mode', 'off-not'],
    'sms_tel_host': ['sms_mode', 'teltonika'], 'sms_tel_https': ['sms_mode', 'teltonika'],
    'sms_tel_verify': ['sms_mode', 'teltonika'], 'sms_tel_user': ['sms_mode', 'teltonika'],
    'sms_tel_password': ['sms_mode', 'teltonika'], 'sms_tel_api': ['sms_mode', 'teltonika'],
    'sms_tel_modem': ['sms_mode', 'teltonika'], 'sms_plain': ['sms_mode', 'off-not'],
}

CONFIG = dict(DEFAULTS)
FILE_CONFIG = dict(DEFAULTS)
FILE_KEYS = set()
FROM_ARGV = {}
BAD_CONFIG = []


class BadSetting(ValueError):
    """A value that cannot be read as the setting it was given for."""


class NodeMoved(BadSetting):
    """Saved on another machine than the one meant (1.0.110)."""


def _coerce(current, value):
    """A value made to look like the default beside it - or refused.

    Refused rather than quietly replaced, as on isemon: a setting nobody can
    read must be a setting nobody accepts, so that what runs is either what
    was asked for or plainly said to be otherwise.
    """
    if isinstance(current, bool):
        if isinstance(value, str):
            said = value.strip().lower()
            if said in ('1', 'true', 'yes', 'on'):
                return True
            if said in ('0', 'false', 'no', 'off', ''):
                return False
            raise BadSetting('%r is not yes or no' % value)
        if value is None:
            raise BadSetting('a yes-or-no setting cannot be nothing')
        return bool(value)
    if isinstance(current, int):
        if value is None or (isinstance(value, str) and not value.strip()):
            raise BadSetting('a number is needed, and nothing was given')
        if isinstance(value, bool):
            return int(value)
        try:
            return int(float(value))
        except (TypeError, ValueError, OverflowError):
            raise BadSetting('%r is not a number' % (value,))
    if isinstance(current, list):
        if isinstance(value, str):
            return [p.strip() for p in re.split(r'[,;\n\r]', value) if p.strip()]
        if isinstance(value, (list, tuple)):
            return list(value)
        raise BadSetting('%r is not a list' % (value,))
    if isinstance(current, str):
        if value is None:
            raise BadSetting('nothing was given')
        if isinstance(value, (list, tuple)):
            return ', '.join(str(one).strip() for one in value if str(one).strip())
        if isinstance(value, (dict, set)):
            raise BadSetting('%r is not something this setting can hold' % (value,))
        if isinstance(value, bool):
            return 'yes' if value else ''
        return str(value)
    return value


# Settings of several lines (1.0.103): the rest are one line each.
FULLADMIN_LOCK = threading.Lock()        # the last full administrator (1.0.328)
SETTING_TALL = ('portal_help', 'portal_groups', 'sms_body', 'sms_headers', 'isemon_targets', 'isemon_ca', 'siem_ca', 'acme_ca_pem',
                'admin_group_full', 'admin_group_token', 'admin_group_readonly', 'mail_ca')


# The ports the balancer's own port (web_proxy_port) may not take (1.0.262): otp's own and its
# databases'. RADIUS and the SSH gate are UDP, but the one number for two things confused anybody
# reading a firewall's rules - kept apart, as the API's port was already.
WEB_PROXY_PORT_CLASHES = (('api_port', 'the API\'s port'), ('ha_peer_port', 'the other node\'s database port'),
                          ('db_port', 'the database\'s port'), ('radius_auth_port', 'the RADIUS sign-ins\' port'),
                          ('radius_acct_port', 'the RADIUS accounting port'),
                          ('ssh_gate_port', 'the SSH gate\'s port'))


def db_host_local(host):
    """Whether the database is on this machine (1.0.262): no host, a loopback name or address,
    or a socket's folder."""
    host = str(host or '').strip().lower()
    return host in ('', 'localhost', '127.0.0.1', '::1', '[::1]') or host.startswith('/')


def web_proxy_port_clash(port, conf, keys=None):
    """What else the port is in conf (CONFIG, or CONFIG with a batch of changes over it), or ''.
    keys: only these of WEB_PROXY_PORT_CLASHES (another node's own values)."""
    try:
        port = int(port or 0)
    except (TypeError, ValueError):
        return ''
    if not port:
        return ''
    if port in (5432, 3306):
        return 'a database\'s usual port'
    for k, what in WEB_PROXY_PORT_CLASHES:
        if keys is not None and k not in keys:
            continue
        if k == 'db_port' and not db_host_local(conf.get('db_host')):
            # The database's port on another machine (1.0.262): nothing listens on it here.
            continue
        try:
            v = int(conf.get(k) if conf.get(k) is not None else DEFAULTS.get(k) or 0)
        except (TypeError, ValueError):
            continue
        if v and v == port:
            return what
    return ''


def web_proxy_port_problem(checked, conf=None, probe=False, others=None):
    """Why a batch of settings being saved together cannot be (1.0.262), or '': the balancer's own
    port against every other port as they will be after the batch - not only against the ones
    kept now. probe: the port, when it changes, also tried on 127.0.0.1 (a short connect) - in
    use by something else, it is refused; the same value as before is nginx's own and not tried.
    others (1.0.262): {node: its own values} of the other nodes of a cluster - the balancer's port
    is the cluster's, their API and RADIUS ports their own."""
    keys = ('web_proxy_port', 'web_proxy') + tuple(k for k, _ in WEB_PROXY_PORT_CLASHES)
    if not any(k in (checked or {}) for k in keys):
        return ''
    before = conf if conf is not None else CONFIG
    after = dict(before)
    after.update(checked or {})
    try:
        port = int(after.get('web_proxy_port') or 0)
    except (TypeError, ValueError):
        return ''
    if not port:
        return ''
    # A port kept from before, with the balancer off and the batch not touching it, is nginx's
    # nothing: not a reason to refuse the API's port (the old behaviour).
    if 'web_proxy_port' not in (checked or {}) and not after.get('web_proxy'):
        return ''
    clash = web_proxy_port_clash(port, after)
    if not clash:
        for n in sorted(others or {}):
            clash = web_proxy_port_clash(port, others[n], keys=NODE_KEYS)
            if clash:
                clash = '%s on %s' % (clash, n)
                break
    if clash:
        if 'web_proxy_port' in (checked or {}):
            return ('web_proxy_port: %d is %s - give a port of its own (8443, say)' % (port, clash))
        if 'web_proxy' in (checked or {}) and not any(k in (checked or {}) for k, _ in
                                                      WEB_PROXY_PORT_CLASHES):
            # Switched on over a port kept from before that clashes (1.0.262).
            return ('web_proxy_port: %d, kept from before, is %s - give the balancer\'s own port '
                    'a port of its own (8443, say) before switching it on' % (port, clash))
        return ('%d is the balancer\'s own port on the nodes (web_proxy_port) - give another '
                'one, or change that first' % port)
    try:
        was = int(before.get('web_proxy_port') or 0)
    except (TypeError, ValueError):
        was = 0
    if probe and 'web_proxy_port' in (checked or {}) and port != was:
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.3)
            busy = s.connect_ex(('127.0.0.1', port)) == 0
        except OSError:
            busy = False
        finally:
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        if busy:
            return ('web_proxy_port: something on this node listens on %d already - give a free '
                    'port (8443, say)' % port)
    return ''


# What the API's port (TCP on 127.0.0.1) may not be (1.0.262): a port taken by PostgreSQL, MariaDB,
# the balancer's nginx or RADIUS left the API unbound at the next start - the daemon stopped there,
# was started again, stopped again.
API_PORT_CLASHES = (('ha_peer_port', 'the other node\'s database port'), ('db_port', 'the database\'s port'),
                    ('web_proxy_port', 'the balancer\'s own port on the nodes'),
                    ('radius_auth_port', 'the RADIUS sign-ins\' port'),
                    ('radius_acct_port', 'the RADIUS accounting port'))


def _port_probe_busy(port, timeout=0.3):
    """Something answers on 127.0.0.1:port (TCP) - a short connect, nothing sent."""
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        return s.connect_ex(('127.0.0.1', int(port))) == 0
    except (OSError, ValueError, TypeError):
        return False
    finally:
        if s is not None:
            try:
                s.close()
            except OSError:
                pass


def _port_of(conf, k):
    try:
        return int(conf.get(k) if conf.get(k) is not None else DEFAULTS.get(k) or 0)
    except (TypeError, ValueError):
        return 0


def api_port_problem(checked, conf=None, probe=False):
    """Why api_port, saved in this batch, cannot be (1.0.262), or '': against the other ports as
    they will be after the batch. probe: a new value tried on 127.0.0.1 first."""
    if 'api_port' not in (checked or {}):
        return ''
    before = conf if conf is not None else CONFIG
    after = dict(before)
    after.update(checked or {})
    port = _port_of(after, 'api_port') or 9861
    if port in (5432, 3306):
        return 'api_port: %d is a database\'s usual port - give a port of its own (9861, say)' % port
    for k, what in API_PORT_CLASHES:
        if k == 'web_proxy_port' and 'web_proxy_port' not in (checked or {}) and not after.get('web_proxy'):
            continue                    # kept from before with the balancer off: nginx's nothing
        v = _port_of(after, k)
        if v and v == port:
            return 'api_port: %d is %s - give a port of its own (9861, say)' % (port, what)
    was = _port_of(before, 'api_port') or 9861
    if probe and port != was and _port_probe_busy(port):
        return ('api_port: something on this node listens on %d already - give a free port '
                '(9861, say)' % port)
    return ''


def udp_port_problem(checked, conf=None):
    """Why RADIUS's ports, SNMP's and the SSH gate's, saved in this batch, cannot be (1.0.262), or
    '': two of them on one UDP port, and one of them did not start. SNMP's only while SNMP is on."""
    keys = ('radius_auth_port', 'radius_acct_port', 'snmp_port', 'snmp', 'ssh_gate_port')
    if not any(k in (checked or {}) for k in keys):
        return ''
    after = dict(conf if conf is not None else CONFIG)
    after.update(checked or {})
    others = [('ssh_gate_port', 'the SSH gate\'s port')]
    if after.get('snmp'):
        others.append(('snmp_port', 'SNMP\'s port'))
    for rk, rwhat in (('radius_auth_port', 'the RADIUS sign-ins\' port'),
                      ('radius_acct_port', 'the RADIUS accounting port')):
        r = _port_of(after, rk)
        if not r:
            continue
        for ok_, owhat in others:
            o = _port_of(after, ok_)
            if o and o == r and (rk in checked or ok_ in checked or 'snmp' in checked):
                return '%s and %s cannot be one UDP port (%d)' % (rwhat, owhat, r)
    return ''


# Settings that hold certificates in PEM (1.0.380): their line breaks put right, then read for real.
PEM_SETTINGS = ('isemon_ca', 'siem_ca', 'acme_ca_pem')
PEM_BLOCK_RE = re.compile(r'-----BEGIN ([A-Z0-9 ]{1,40})-----(.*?)-----END \1-----', re.S)


def pem_fix(text):
    """A PEM as a PEM (1.0.380): each block's header and footer on lines of their own, the base64
    between them in lines of 64 - whatever came in: the line breaks lost (a one-line field of a
    browser drops them), spaces or tabs for them, indented lines, a literal backslash-n, CRLF.
    Text without a PEM block comes back as it came; a good PEM comes back the same, line for line."""
    s = str(text or '')
    if '-----BEGIN' not in s:
        return s
    s = s.replace('\\r', '').replace('\\n', '\n')
    out = []
    for kind, body in PEM_BLOCK_RE.findall(s):
        b64 = re.sub(r'\s+', '', body)
        if not b64 or not re.match(r'^[A-Za-z0-9+/=]+\Z', b64):
            # headers inside (Proc-Type ...) or something else: kept as it was
            out.append('-----BEGIN %s-----%s-----END %s-----' % (kind, body, kind))
            continue
        out.append('-----BEGIN %s-----\n%s\n-----END %s-----' % (
            kind, '\n'.join(b64[i:i + 64] for i in range(0, len(b64), 64)), kind))
    return '\n'.join(out) + '\n' if out else s


def pem_readable(pem):
    """'' when these certificates can be trusted by TLS, else why not."""
    try:
        ssl.create_default_context().load_verify_locations(cadata=pem)
        return ''
    except (ssl.SSLError, ValueError) as e:
        return str(e).split(' (_ssl')[0][:160]


def check_setting(key, value):
    """The value as it will be kept, or BadSetting saying why not."""
    if key not in DEFAULTS:
        raise BadSetting('%s is not a setting this version knows' % key)
    try:
        got = _coerce(DEFAULTS[key], value)
    except BadSetting as e:
        # By its name (1.0.336): "a number is needed, and nothing was given" named no setting,
        # and the page could not show which of the changed ones it was.
        if str(e).startswith(key + ':'):
            raise
        raise BadSetting('%s: %s' % (key, e))
    shape = TUNABLE.get(key)
    if isinstance(shape, tuple) and shape and isinstance(shape[0], str):
        if str(got) not in shape:
            raise BadSetting('%s: %r is not one of %s' % (key, got, ', '.join(shape)))
    elif isinstance(shape, tuple) and len(shape) == 2:
        if not (shape[0] <= int(got) <= shape[1]):
            raise BadSetting('%s must be between %d and %d' % (key, shape[0], shape[1]))
    if key.startswith(('mail_', 'smtp_')) and isinstance(got, str) and \
            key not in ('smtp_password',) and re.search(r'[\x00-\x1f\x7f]', got):
        # A new line in a header (1.0.94): refused here, not a ValueError out
        # of the mail library at the moment a token's mail goes.
        raise BadSetting('%s: no line breaks or control characters' % key)
    if isinstance(got, str) and key not in SECRET_KEYS:
        # A length and no control characters for every text (1.0.103): an
        # issuer of 3000 letters made every token's QR code fail after its key
        # was replaced, and a name held a NUL and new lines.
        tall = key in SETTING_TALL
        most = 64 if key in ('totp_issuer', 'totp_label') else (20000 if tall else 500)
        # 256 networks of balancers (1.0.324) take more than 500 letters: some 40 went in.
        if key == 'web_proxy_from':
            most = 256 * 50
        if len(got) > most:
            raise BadSetting('%s: %d characters at most' % (key, most))
        if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]' if tall else r'[\x00-\x1f\x7f]', got):
            raise BadSetting('%s: no line breaks or other control characters' % key)
    if key in ('alerts_to', 'report_to', 'dirrep_to'):
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            if not re.match(r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}\Z', one):
                raise BadSetting('%s: %r is not a mail address' % (key, one))
        if len([w for w in re.split(r'[\s,;]+', str(got)) if w]) > 20:
            raise BadSetting('%s: 20 addresses at most' % key)
    if key == 'alerts_url' and str(got).strip() and \
            not re.match(r'^https?://[^\s"<>]+\Z', str(got).strip()):
        raise BadSetting('alerts_url: an address starting https://')
    if key in ('backup_at', 'rbackup_at', 'report_at', 'osup_check_at', 'osup_auto_at',
               'power_auto_at', 'dirrep_at') and \
            not re.match(r'^([01]?\d|2[0-3]):[0-5]\d\Z', str(got).strip()):
        raise BadSetting('%s is a time of day, written HH:MM' % key)
    # What reaches a command line, an option file or pg_hba.conf (1.0.33):
    # a database name like --result-file=/x was an option to mariadb-dump,
    # and a new line in a password a line of its own in the option file.
    if key in ('db_name', 'db_user') and str(got).strip() and \
            not re.match(r'^[A-Za-z_][A-Za-z0-9_]{0,62}\Z', str(got).strip()):
        raise BadSetting('%s: letters, digits and _ only, starting with a letter' % key)
    if key in ('db_host', 'ha_address', 'ha_peer') and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9_:\[][A-Za-z0-9_.:%\[\]-]{0,252}$|^/[A-Za-z0-9/._-]{1,200}\Z',
                         str(got).strip()):
        raise BadSetting('%s: a host name, an address, or the path of a socket' % key)
    if key in SECRET_KEYS and any(ord(ch) < 32 or ord(ch) == 127 for ch in str(got or '')):
        raise BadSetting('%s: no line breaks or other control characters' % key)
    if key == 'node_name' and str(got or '').strip() and \
            not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,62}\Z', str(got).strip()):
        raise BadSetting('node_name: letters, digits, dots, dashes and _ - 63 at most')
    if key == 'radius_bind':
        try:
            ipaddress.ip_address(str(got).strip())
        except ValueError:
            raise BadSetting('radius_bind: %r is not an address' % got)
    if key == 'web_proxy_from':
        if len([w for w in re.split(r'[\s,;]+', str(got)) if w]) > 256:
            # As root's helper takes them (1.0.324): it cut them at 64 without a word.
            raise BadSetting('web_proxy_from: 256 networks at most')
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            try:
                plain_net(one)                  # no scope id (1.0.287): root's helper refuses one
            except ValueError:
                raise BadSetting('web_proxy_from: %r is not an address or a network' % one)
    if key == 'portal_sso_from':
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            try:
                plain_net(one)                  # no scope id (1.0.287): root's helper refuses one
            except ValueError:
                raise BadSetting('portal_sso_from: %r is not an address or a network' % one)
    if key == 'admin_kerberos_realm' and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9][A-Za-z0-9.-]{0,252}\Z', str(got).strip()):
        raise BadSetting('admin_kerberos_realm: a realm, such as CORP.EXAMPLE')
    if key == 'portal_first_sms_attr' and str(got).strip():
        # Names of attributes (RFC 4512) or OIDs, four at most (1.0.255), as on a directory's card.
        words = [w for w in re.split(r'[,;\s]+', str(got).strip()) if w]
        if len(words) > 4:
            raise BadSetting('portal_first_sms_attr: four attributes at most')
        for w in words:
            if not re.match(r'^(?:[A-Za-z][A-Za-z0-9-]{0,99}|[0-9]+(?:\.[0-9]+){1,40})\Z', w):
                raise BadSetting('portal_first_sms_attr: %r is not the name of an attribute' % w)
    if key == 'portal_sso_header':
        # A header's name only (1.0.239); never one a browser or nginx sets itself.
        if not re.match(r'^[A-Za-z][A-Za-z0-9-]{0,63}\Z', str(got)) or \
                str(got).lower() in ('host', 'cookie', 'authorization', 'content-length',
                                     'content-type', 'transfer-encoding', 'connection',
                                     'x-forwarded-for', 'x-real-ip', 'x-otp-sso-key',
                                     'user-agent', 'referer', 'origin', 'accept'):
            raise BadSetting('portal_sso_header: the name of a header of its own, as X-Otp-User')
    if key == 'portal_sso_key' and str(got).strip() and not is_masked(got) and \
            not METRICS_TOKEN_RE_HEAD.match(str(got).strip()):
        raise BadSetting('portal_sso_key: 24 to 200 letters, digits and -_.~+/=')
    if key == 'portal_sso_logout' and str(got).strip():
        u = str(got).strip()
        if len(u) > 400 or re.search(r'[\x00-\x20\x7f"<>\\]', u) or \
                not (re.match(r'^https://[A-Za-z0-9.-]+(:\d{1,5})?(/|\Z)', u) or
                     re.match(r'^/(?!/)', u)):
            raise BadSetting('portal_sso_logout: an https:// address or a path starting with /')
    if key == 'web_proxy_header':
        # A header's name only (1.0.237) - it goes into nginx's configuration as it is. Or
        # proxy_protocol (1.0.259): the PROXY protocol, on the balancer's own port only.
        if str(got) != 'proxy_protocol' and not re.match(r'^[A-Za-z][A-Za-z0-9-]{0,63}\Z', str(got)) or \
                str(got).lower() in ('host', 'cookie', 'authorization', 'content-length',
                                     'content-type', 'transfer-encoding', 'connection'):
            raise BadSetting('web_proxy_header: the name of a header, as X-Forwarded-For or X-Real-IP, '
                             'or proxy_protocol')
    if key == 'web_proxy_port' and int(got):
        p = int(got)
        # The value alone here (1.0.262): what it clashes with - the API's port, the SSH gate's,
        # RADIUS's, the databases' - is asked of the whole save (web_proxy_port_problem), the
        # batch as it will be: {api_port: 9862, web_proxy_port: 9861} in one save was refused
        # here over the API's port of before, and a configuration import over a stale one.
        if p < 1024 or p in (5432, 3306):
            raise BadSetting('web_proxy_port: 0, or a free TCP port from 1024 up (not a '
                             'database\'s usual one) - 8443, say')
    if key == 'radius_guard_trusted':
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            try:
                plain_net(one)                  # no scope id (1.0.287): root's helper refuses one
            except ValueError:
                raise BadSetting('radius_guard_trusted: %r is not an address or a network' % one)
    if key in ('mail_dns', 'acme_resolvers'):
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            try:
                ipaddress.ip_address(one)
            except ValueError:
                raise BadSetting('%s: %r is not the address of a DNS server' % (key, one))
    if key == 'isemon_targets':
        for one in syslog_targets(str(got), strict=True):
            pass
    if key == 'metrics_from':
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            try:
                plain_net(one)                  # no scope id (1.0.287): root's helper refuses one
            except ValueError:
                raise BadSetting('metrics_from: %r is not an address or a network' % one)
    if key in ('snmp_from',):
        for one in [w for w in re.split(r'[\s,;]+', str(got)) if w]:
            try:
                plain_net(one)                  # no scope id (1.0.287): root's helper refuses one
            except ValueError:
                raise BadSetting('snmp_from: %r is not an address or a network' % one)
    if key == 'snmp_bind' and str(got).strip():
        try:
            ipaddress.ip_address(str(got).strip())
        except ValueError:
            raise BadSetting('snmp_bind: one address of the node, or empty for every one')
    if key == 'snmp_user' and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9._-]{1,32}\Z', str(got).strip()):
        raise BadSetting('snmp_user: 1 to 32 letters, digits and . _ -')
    if key in ('snmp_auth_pass', 'snmp_priv_pass') and str(got) and not is_masked(got) and \
            not 12 <= len(str(got)) <= 128:
        raise BadSetting('%s: 12 to 128 characters' % key)
    if key in ('snmp_contact', 'snmp_location') and len(str(got)) > 255:
        raise BadSetting('%s: 255 characters at most' % key)
    if key == 'snmp_trap_to' and str(got).strip():
        snmp_trap_targets(str(got), strict=True)
    if key == 'metrics_token' and str(got).strip() and not is_masked(got) and \
            not METRICS_TOKEN_RE_HEAD.match(str(got).strip()):
        raise BadSetting('metrics_token: 24 to 200 letters, digits and -_.~+/=')
    if key in PEM_SETTINGS and isinstance(got, str) and got.strip():
        if '-----BEGIN CERTIFICATE-----' not in got:
            raise BadSetting('%s: a certificate in PEM, -----BEGIN CERTIFICATE-----' % key)
        got = pem_fix(got).strip() + '\n'
        why = pem_readable(got)
        if why:
            raise BadSetting('%s: the certificate cannot be read (%s) - paste it again as it is, '
                             'from -----BEGIN CERTIFICATE----- to -----END CERTIFICATE-----' % (key, why))
    if key == 'acme_email' and str(got).strip() and \
            not re.match(r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}\Z', str(got).strip()):
        raise BadSetting('acme_email: a mail address')
    if key == 'acme_url' and str(got).strip() and \
            not re.match(r'^https://[^\s"<>]+\Z', str(got).strip()):
        raise BadSetting('acme_url: an address starting https://')
    if key == 'acme_dns_url' and str(got).strip() and \
            not re.match(r'^(https://[^\s"<>]+|http://(127\.0\.0\.1|localhost)(:\d+)?(/[^\s"<>]*)?)\Z',
                         str(got).strip()):
        raise BadSetting('acme_dns_url: an address starting https://')
    if key in ('acme_dns_server',) and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9.\-:\[\]]{1,260}\Z', str(got).strip()):
        raise BadSetting('acme_dns_server: a name or an address, :port if not 53')
    if key in ('acme_desec_domain', 'acme_dns_alias') and str(got).strip() and \
            not re.match(r'^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\.?\Z',
                         str(got).strip()):
        raise BadSetting('%s: a DNS name, like example.dedyn.io' % key)
    if key == 'acme_desec_token' and str(got).strip() and not is_masked(got) and \
            not re.match(r'^[A-Za-z0-9_.-]{20,100}\Z', str(got).strip()):
        raise BadSetting('acme_desec_token: the token as deSEC shows it')
    if key in ('acme_dns_zone', 'acme_dns_tsig_name') and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9][A-Za-z0-9.\-_]{0,252}\Z', str(got).strip()):
        raise BadSetting('%s: a DNS name' % key)
    if key == 'acme_dns_tsig_secret' and str(got).strip() and not is_masked(got) and \
            not re.match(r'^[A-Za-z0-9+/=]{8,512}\Z', str(got).strip()):
        raise BadSetting('acme_dns_tsig_secret: the secret in base64, as tsig-keygen makes it')
    if key in ('acme_dns_user', 'acme_dns_subdomain') and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9-]{1,64}\Z', str(got).strip()):
        raise BadSetting('%s: letters, digits and dashes' % key)
    if key == 'acme_ca_pem' and str(got).strip() and '-----BEGIN CERTIFICATE-----' not in str(got):
        raise BadSetting('acme_ca_pem: a certificate in PEM, -----BEGIN CERTIFICATE-----')
    if key == 'acme_node_name' and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9][A-Za-z0-9.-]{0,252}\Z', str(got).strip()):
        raise BadSetting('acme_node_name: a DNS name')
    if key == 'siem_targets':
        if len(siem_targets(str(got), strict=True)) > 8:
            raise BadSetting('siem_targets: 8 servers at most')
    if key == 'siem_ca' and str(got).strip() and \
            '-----BEGIN CERTIFICATE-----' not in str(got):
        raise BadSetting('siem_ca: a certificate in PEM, -----BEGIN CERTIFICATE-----')
    if key == 'siem_hostname' and str(got).strip() \
            and not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,62}\Z', str(got).strip()):
        raise BadSetting('siem_hostname: a host name has letters, digits, dots and dashes '
                         'and nothing else')
    if key == 'proxy_url' and str(got).strip() and \
            not re.match(r'^https?://[A-Za-z0-9.\-]+(?::\d{1,5})?/?\Z|^https?://\[[0-9a-fA-F:]+\]'
                         r'(?::\d{1,5})?/?\Z', str(got).strip()):
        raise BadSetting('proxy_url: http://host:port - the user name and the password go '
                         'in the fields below, not in the address')
    if key in ('proxy_url', 'sms_tel_host') and str(got).strip():
        # A port that is one, and an address a URL can be made of (1.0.206):
        # :99999 or a bare IPv6 address was taken, and every try of it failed.
        u = str(got).strip()
        try:
            sp = urllib.parse.urlsplit(u if '://' in u else 'http://' + u)
            port_ = sp.port
            host_ = sp.hostname
        except ValueError:
            port_, host_ = -1, None
        if not host_ or (port_ is not None and not 1 <= port_ <= 65535) or u.endswith(':'):
            raise BadSetting('%s: host or host:port (1-65535), an IPv6 address in brackets - '
                             '[fd00::1]:443' % key)
    if key == 'proxy_user' and re.search(r'[\s:@/]', str(got)):
        raise BadSetting('proxy_user: no spaces, no : @ or /')
    if key == 'proxy_no' and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9.*:/\[\]_-]+([\s,;]+[A-Za-z0-9.*:/\[\]_-]+)*[\s,;]*\Z',
                         str(got).strip()):
        raise BadSetting('proxy_no: names, .domains and addresses, separated by commas')
    if key == 'upgrade_url' and str(got).strip() and \
            not re.match(r'^https://[^\s]+\Z', str(got).strip()):
        raise BadSetting('upgrade_url: an address starting https://')
    if key == 'sms_url' and str(got).strip() and \
            not re.match(r'^https?://[^\s]+\Z', str(got).strip()):
        raise BadSetting('sms_url: an address starting https:// (or http://)')
    if key == 'sms_spool_dir' and str(got).strip() and \
            not re.match(r'^/[A-Za-z0-9/._-]{1,200}\Z', str(got).strip()):
        raise BadSetting('sms_spool_dir: the whole path of a folder, /var/spool/sms/outgoing')
    if key == 'sms_tel_host' and str(got).strip() and \
            not re.match(r'^(https?://)?[A-Za-z0-9.\-\[\]:]+/?\Z', str(got).strip()):
        raise BadSetting('sms_tel_host: an address or a name, with :port if it is not the usual one')
    if key == 'sms_tel_modem' and str(got).strip() and \
            not re.match(r'^[A-Za-z0-9_.-]{1,20}\Z', str(got).strip()):
        raise BadSetting('sms_tel_modem: the modem\'s id as the gateway names it, such as 1-1')
    if key == 'sms_prefix' and str(got).strip() and not re.match(r'^\+[1-9][0-9]{0,3}\Z',
                                                                    str(got).strip()):
        raise BadSetting('sms_prefix: + and the country code, +420')
    if key == 'totp_issuer' and ':' in str(got):
        # The otpauth label is "issuer:account" (1.0.207): an issuer with a colon in
        # it was read by the apps as a part of the account's name.
        raise BadSetting('totp_issuer: no colon in it - the apps take what follows one as '
                         'the account\'s name')
    if key == 'totp_label' and '{user}' not in str(got) and '{name}' not in str(got):
        raise BadSetting('totp_label needs {user} or {name} in it, or every token on a '
                         'phone has the same name')
    if key in ('isemon_hostname',) and str(got).strip() \
            and not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,62}\Z', str(got).strip()):
        raise BadSetting('isemon_hostname: a host name has letters, digits, dots and '
                         'dashes and nothing else')
    if key in ('mail_from', 'mail_reply_to') and str(got).strip():
        # An address, and only that (1.0.206): "OTP <otp@firma.cz>" was taken, and
        # every mail went out with a From the server refused - the name goes in
        # From (name). The address in it taken as the value.
        import email.utils as _eu
        addr = _eu.parseaddr(str(got).strip())[1]
        if not re.match(r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}\Z', addr or ''):
            raise BadSetting('%s: %r is not a mail address' % (key, got))
        got = addr
    if isinstance(got, str) and key in SETTING_STRIPPED:
        # As it was checked (1.0.206): "127.0.0.1 " passed as an address and was
        # kept with its space - RADIUS bound to it, and to nothing.
        got = got.strip()
    return got


SETTING_STRIPPED = frozenset((
    'radius_bind', 'snmp_bind', 'snmp_user', 'snmp_trap_to', 'node_name', 'db_host', 'db_name',
    'db_user', 'ha_address', 'ha_peer', 'alerts_url', 'backup_at', 'rbackup_at', 'report_at',
    'dirrep_at', 'dirrep_to',
    'osup_check_at', 'osup_auto_at', 'power_auto_at', 'acme_email', 'acme_url', 'acme_dns_url',
    'acme_dns_server', 'acme_desec_domain', 'acme_dns_alias', 'acme_dns_zone',
    'acme_dns_tsig_name', 'acme_dns_user', 'acme_dns_subdomain', 'acme_node_name',
    'siem_hostname', 'isemon_hostname', 'proxy_url',
    # Checked without their spaces, kept with them (1.0.249): a token pasted with one at the end
    # was saved, and never matched.
    'metrics_token', 'portal_sso_key', 'acme_desec_token', 'acme_dns_tsig_secret', 'sms_url',
    'upgrade_url', 'sms_prefix', 'portal_sso_logout'))


CONFIG_LOADED = [False]


NAME_HELD = [False]               # the daemon running: its node's name kept until it starts again


CONFIG_READ_SIG = [None]


def load_config(path=None, saved=None):
    """The defaults, with config.json over them and anything saved over that."""
    global CONFIG, FILE_CONFIG, FILE_KEYS
    where = Path(path) if path else CONFIG_FILE
    fresh = dict(DEFAULTS)
    named, refused, unknown = set(), [], []
    try:
        raw = Path(where).read_bytes()
        given = json.loads(raw.decode('utf-8'))
        if Path(where) == Path(CONFIG_FILE):
            CONFIG_READ_SIG[0] = hashlib.sha256(raw).hexdigest()    # what was read (1.0.287)
        if not isinstance(given, dict):
            raise ValueError('the config file is not an object')
        for key, value in given.items():
            if key in fresh:
                try:
                    fresh[key] = _coerce(fresh[key], value)
                    named.add(key)
                except BadSetting as bad:
                    refused.append('%s (%s)' % (key, bad))
            elif not key.startswith('_'):
                unknown.append(key)
    except FileNotFoundError:
        # Gone at a reload, as one unreadable (1.0.139): node_name, ha_mode,
        # the database went back to the defaults without a word.
        if CONFIG_LOADED[0] and Path(where) == Path(CONFIG_FILE):
            try:
                log('%s is not there: the settings in effect are kept until it is put back'
                    % where, 'error')
            except Exception:                           # noqa: BLE001
                pass
            return CONFIG
    except (ValueError, OSError) as e:
        # Never the defaults in its place (1.0.94): a typo in config.json
        # started the daemon on an empty SQLite of its own - every person
        # refused, a node quietly out of its cluster. A reload keeps what is
        # in effect; a start stops, saying why.
        if CONFIG_LOADED[0]:
            sys.stderr.write('otp: %s could not be read (%s); the settings in effect are '
                             'kept\n' % (where, e))
            try:
                log('%s could not be read (%s): the settings in effect are kept until it is '
                    'mended' % (where, e), 'error')
            except Exception:                           # noqa: BLE001
                pass
            return CONFIG
        raise SystemExit('otp: %s could not be read: %s - mend it (it is JSON) and start '
                         'again; nothing was started on the defaults' % (where, e))
    was_loaded = CONFIG_LOADED[0]
    CONFIG_LOADED[0] = True
    FILE_CONFIG = dict(fresh)
    if was_loaded and CONFIG and NAME_HELD[0] and this_node_name(fresh) != this_node_name(CONFIG):
        # The name it runs under kept until it starts again (1.0.206), as the page
        # says: read again at once, every setting of the node's old name stopped
        # applying - RADIUS went to the cluster's address and port on the spot.
        fresh['node_name'] = this_node_name(CONFIG)
    FILE_KEYS = named
    whole = dict(fresh)
    if saved:
        for key, value in saved.items():
            if key in DEFAULTS and key not in FILE_ONLY_KEYS:
                try:
                    whole[key] = _coerce(DEFAULTS[key], value)
                except BadSetting:
                    pass
        me = this_node_name(fresh)
        for key in NODE_KEYS:
            if key + '@' + me in saved:
                try:
                    whole[key] = _coerce(DEFAULTS[key], saved[key + '@' + me])
                except BadSetting:
                    pass
        # The proxy for each thing on its own (1.0.202), all off by default: one
        # switched on before goes on fetching the new versions and the system
        # updates through it, as it did, until changed.
        if saved.get('proxy'):
            for key in ('proxy_update', 'proxy_os'):
                if key not in saved:
                    whole[key] = 1
    whole.update(FROM_ARGV)
    CONFIG = whole
    if unknown:
        sys.stderr.write('otp: %s holds settings this version does not know: %s\n'
                         % (where, ', '.join(sorted(unknown)[:12])))
    BAD_CONFIG[:] = sorted(refused)
    return CONFIG


def service_ids():
    """The uid and gid of the daemon's account, or None."""
    try:
        import pwd
        pw = pwd.getpwnam(SERVICE_USER)
        return pw.pw_uid, pw.pw_gid
    except (KeyError, ImportError):
        return None


def write_replacing(path, text, mode=0o640, owner=None):
    """A file written beside itself and renamed over: never half of one.
    Its mode and owner set on the open file, not by name (1.0.101): run by
    root in a folder the service's account can write, a name can be made a
    link to any file of the machine between the write and the chmod."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + path.name + '.', dir=str(path.parent))
    try:
        os.fchmod(fd, mode)
        if owner is not None and os.geteuid() == 0:
            os.fchown(fd, owner[0], owner[1])
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())                # on the disk before the name (1.0.287)
        os.replace(tmp, str(path))
        try:
            dfd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
        if path.name == 'secrets.key':
            sealing_key_forget()        # the key just written taken at once (1.0.265)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def write_file_settings(changes, path=None):
    """Change a few settings in config.json and leave the rest of it alone.
    Only the database's own address lives there; everything else is saved
    in the database."""
    where = Path(path) if path else CONFIG_FILE
    had = {}
    try:
        # Never through a link, only a plain file (1.0.249): /etc/otp is the otp group's to
        # write, and root copied a file a link there led to into one handed to otp.
        try:
            fd = os.open(str(where), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError as e:
            if e.errno == errno.ELOOP:
                raise ValueError('it is a link')
            raise
        with os.fdopen(fd, encoding='utf-8') as f:
            import stat as _stat
            if not _stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError('it is not a plain file')
            got = json.load(f)
        if not isinstance(got, dict):
            raise ValueError('it is not an object')
        had = got
    except FileNotFoundError:
        had = {}
    except ValueError as e:
        raise OSError('%s is there but cannot be read (%s); put it right first - nothing '
                      'was written to it' % (where, str(e)[:120]))
    for key, value in changes.items():
        if key not in DEFAULTS:
            continue
        if value == DEFAULTS[key]:
            had.pop(key, None)
        else:
            had[key] = value
    try:
        was = os.lstat(where)
        mode = (was.st_mode & 0o770) or 0o640
    except OSError:
        mode = 0o640
    write_replacing(where, json.dumps(had, indent=2, sort_keys=True, ensure_ascii=False)
                    + '\n', mode)
    return where


# ---------------------------------------------------------------------------
# Secrets kept in the database, sealed
# ---------------------------------------------------------------------------
# The tokens' keys, the RADIUS clients' shared secrets and the directories'
# passwords are kept in the database - sealed, with a key in a file of its
# own in the state directory, exactly as isemon seals its passwords. A copy of
# the database alone opens none of them; the daily copy is made with the key
# beside it, because a database of tokens without the key that opens them is
# a database of nothing, and every person in it would have to enrol again.
# Built from HMAC-SHA256 alone - a keystream and a tag - because the standard
# library has no cipher and this must not need anything installed.
SEALED = 'sealed:1:'


def scrub_secret(text):
    """Words that may carry a database password (a conninfo in an error, say)
    with the password taken out, before they are logged or shown."""
    # A quoted value whole, up to the quote a space or the end follows (so
    # one with spaces, \' or SQL's '' inside goes too); otherwise up to the
    # next space - taking a quote with it rather than leaving a letter of
    # the password behind.
    return re.sub(r"(password\s*=\s*)('.*?'(?=\s|$)|\S+)", r'\1***', str(text or ''),
                  flags=re.I | re.S)


def sealing_key_path():
    return Path(STATE_DIR) / 'secrets.key'


_KEY_CACHE = {}
_KEY_LOCK = threading.Lock()
# The key file looked at again (its stat) at most once a second (1.0.265): a stat for every
# secret opened - several for each RADIUS request - was a share of what a sign-in cost. A key
# written by this process (write_replacing) is taken at once; one changed by hand within a
# second.
KEY_LOOK_S = 1.0


def sealing_key_forget():
    _KEY_CACHE.clear()


def sealing_key(make=False):
    """The key every secret in the database is sealed with. Read once and
    kept while the file is unchanged (1.0.33) - it was read from disk for
    every secret opened, every token in a list of thousands. Made only where
    there is none, and then with O_EXCL, so two processes starting at once
    cannot each make one of their own."""
    path = sealing_key_path()
    got = _KEY_CACHE.get(str(path))
    if got and time.monotonic() - got[2] < KEY_LOOK_S:
        return got[1]
    try:
        st = os.stat(str(path))
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except FileNotFoundError:
        stamp = None
    except OSError:
        stamp = 'unreadable'
    if stamp is not None and stamp != 'unreadable':
        if got and got[0] == stamp:
            _KEY_CACHE[str(path)] = (stamp, got[1], time.monotonic())
            return got[1]
    try:
        key = bytes.fromhex(path.read_text(encoding='ascii').strip())
    except FileNotFoundError:
        key = None
    except (OSError, ValueError):
        key = b''
    if key and len(key) == 32:
        if stamp and stamp != 'unreadable':
            _KEY_CACHE[str(path)] = (stamp, key, time.monotonic())
        else:
            _KEY_CACHE.pop(str(path), None)
        return key
    _KEY_CACHE.pop(str(path), None)
    if not make:
        return b''
    if key is not None:
        raise OSError('%s is there but cannot be read as a key - it is never replaced, '
                      'because every token sealed with it would be lost' % path)
    with _KEY_LOCK:
        key = secrets.token_bytes(32)
        # Written whole beside it, then linked into place (1.0.94): created
        # empty first, another process starting just then read an empty
        # key and stopped.
        tmp = '%s.new-%d-%s' % (path, os.getpid(), secrets.token_hex(4))
        # A name nobody made before, never through a link (1.0.101), and
        # given to the folder's owner while it is still open.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            if os.geteuid() == 0:
                st = os.stat(str(path.parent))
                os.fchown(fd, st.st_uid, st.st_gid)
        except OSError:
            pass
        with os.fdopen(fd, 'w', encoding='ascii') as f:
            f.write(key.hex() + '\n')
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, str(path))
        except FileExistsError:
            # Made by somebody else a moment ago: theirs is the key.
            os.unlink(tmp)
            return sealing_key(make=False) or b''
        os.unlink(tmp)
        log('a new key to seal secrets with was made: %s - keep a copy of it beside every '
            'copy of the database' % path, 'warn')
    return key


def _seal_stream(key, nonce, size):
    out = bytearray()
    block = 0
    while len(out) < size:
        out += hmac.new(key, b'stream' + nonce + block.to_bytes(8, 'big'),
                        hashlib.sha256).digest()
        block += 1
    return bytes(out[:size])


SEALED2 = 'sealed:2:'
# Set once every token's secrets carry the name they belong to (1.0.33): from
# then on a secret of a token sealed the old way, without it, is not opened.
BIND_STRICT = {'tokens': False}


def token_bind(name):
    """What a token's sealed secrets are tied to: its name. Copied into
    another token's row, they no longer open (1.0.33)."""
    return 'token:' + str(name or '').strip().lower()


SEAL_GUARD = {'db': None}         # the database of this process, for _sealed_held


def _sealed_held():
    """Whether the database holds tokens sealed with a key (it cannot be asked:
    held, to be safe)."""
    db = SEAL_GUARD.get('db')
    if db is None:
        return False
    try:
        return bool(int(db.value("SELECT COUNT(*) FROM tokens WHERE secret LIKE 'sealed:%'",
                                 (), 0) or 0)) or bool(db.value("SELECT 1 FROM meta WHERE k = 'seal:fp'"))
    except Exception:                                   # noqa: BLE001
        return True


def sealing_key_for_write():
    """The key to seal or keep a recovery code with - made only where no token was sealed
    with another one (1.0.205 for secrets; 1.0.227 for recovery codes too: `otp --scratch` on
    a node without its key file made a new one silently, and the codes it gave opened nowhere
    else, those before them gone)."""
    sealing_key_forget()        # a write looks at the file itself (1.0.265), not the second's cache
    key = sealing_key()
    if key:
        return key
    if _sealed_held():
        raise OSError('%s is missing, and the database holds tokens sealed with it: no '
                      'new key is made - put the key back (it is beside every backup)'
                      % sealing_key_path())
    return sealing_key(make=True)


def seal_secret(text, bind=None):
    """Sealed with the key of this installation: a keystream from HMAC-SHA256,
    then a tag over it. With `bind`, the tag covers that too (sealed:2:), so
    the value opens only where it was sealed for."""
    key = sealing_key()
    if not key:
        # No new key while the database holds tokens sealed with one (1.0.205):
        # the first secret sealed after the key was lost - a client saved, an
        # enrolment - made a new one, past the daemon's own refusal at its
        # start; the tokens stayed lost, and two nodes sealed each with its own.
        if _sealed_held():
            raise OSError('%s is missing, and the database holds tokens sealed with it: no '
                          'new key is made - put the key back (it is beside every backup)'
                          % sealing_key_path())
        key = sealing_key(make=True)
    if not key:
        raise OSError('no key to seal with')
    data = str(text).encode('utf-8')
    nonce = secrets.token_bytes(16)
    hide = hmac.new(key, b'hide', hashlib.sha256).digest()
    sign = hmac.new(key, b'sign', hashlib.sha256).digest()
    body = bytes(a ^ b for a, b in zip(data, _seal_stream(hide, nonce, len(data))))
    if bind is not None:
        tag = hmac.new(sign, b'2|' + str(bind).encode('utf-8') + b'|' + nonce + body,
                       hashlib.sha256).digest()[:16]
        return SEALED2 + base64.urlsafe_b64encode(nonce + body + tag).decode('ascii')
    tag = hmac.new(sign, nonce + body, hashlib.sha256).digest()[:16]
    return SEALED + base64.urlsafe_b64encode(nonce + body + tag).decode('ascii')


def unseal_secret(value, bind=None):
    """The secret back, or None where this machine's key is not the one it was
    sealed with - or, for one bound to a place, where it is not that place. A
    value never sealed is given back as it is."""
    if not isinstance(value, str):
        return value
    if value.startswith(SEALED2):
        v2, prefix = True, SEALED2
    elif value.startswith(SEALED):
        v2, prefix = False, SEALED
    else:
        if value and bind is not None and str(bind).startswith('token:') and \
                BIND_STRICT.get('tokens'):
            # A token's key that was never sealed (1.0.101): every one was
            # sealed at start, so this one was written by somebody without
            # the key - taken for nothing.
            return None
        return value
    if not v2 and bind is not None and str(bind).startswith('token:') and \
            BIND_STRICT.get('tokens'):
        return None
    if v2 and bind is None:
        return None
    key = sealing_key()
    try:
        raw = base64.urlsafe_b64decode(value[len(prefix):].encode('ascii'))
    except (ValueError, TypeError):
        return None
    if not key or len(raw) < 32:
        return None
    nonce, body, tag = raw[:16], raw[16:-16], raw[-16:]
    sign = hmac.new(key, b'sign', hashlib.sha256).digest()
    signed = (b'2|' + str(bind).encode('utf-8') + b'|' if v2 else b'') + nonce + body
    if not hmac.compare_digest(tag, hmac.new(sign, signed, hashlib.sha256).digest()[:16]):
        return None
    hide = hmac.new(key, b'hide', hashlib.sha256).digest()
    try:
        return bytes(a ^ b for a, b in zip(body, _seal_stream(hide, nonce, len(body)))
                     ).decode('utf-8')
    except UnicodeDecodeError:
        return None


# ---------------------------------------------------------------------------
# The log this daemon writes about itself
# ---------------------------------------------------------------------------
_LOG_FILE = None
_LOG_LOCK = threading.Lock()
_LOG_TO_STDERR = True


def log_open():
    global _LOG_FILE
    with _LOG_LOCK:
        _LOG_WANTED[0] = True
        try:
            if _LOG_FILE:
                _LOG_FILE.close()
        except (OSError, ValueError):
            pass
        _LOG_FILE = None
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            _LOG_FILE = open(LOG_DIR / 'otp.log', 'a', encoding='utf-8')
        except OSError:
            _LOG_FILE = None


_LOG_WANTED = [False]           # this process writes otp.log (the daemon)
# A SIGHUP noted from the first moment of the daemon (1.0.186): one that came
# while it was still starting (a slow migration after an upgrade at night,
# logrotate's) ended the process - Python's default for it.
HUP_ASKED = threading.Event()


def run_dir_keep():
    """/run/otp and the API token readable by the pages' group again (1.0.232). systemd
    gives a unit's RuntimeDirectory back to User:Group (otp:otp) before every command of the
    unit - ExecReload too: after `systemctl reload otp` the pages could not read the token,
    /healthz said 503 and the VIP address left the node until otp was restarted."""
    try:
        import grp
        import stat as _st
        gid = grp.getgrnam(WEB_GROUP).gr_gid
    except (KeyError, ImportError):
        return False
    fixed = False
    for path, mode in ((RUN_DIR, 0o750), (TOKEN_FILE, 0o640)):
        try:
            st = os.lstat(str(path))
            if not _st.S_ISDIR(st.st_mode) and not _st.S_ISREG(st.st_mode):
                continue
            if st.st_uid != os.geteuid() and os.geteuid() != 0:
                continue
            if st.st_gid != gid:
                os.chown(str(path), -1, gid)
                fixed = True
            if _st.S_IMODE(st.st_mode) != mode:
                os.chmod(str(path), mode)
                fixed = True
        except OSError:
            pass
    return fixed


_LOG_SPARING = {}
_LOG_CHECKED = [0.0]


def json_obj(text, kind=dict):
    """JSON of a row (or a file) read as the kind the caller works on, else None (1.0.250): a value
    of another shape - a version before, somebody's hand - raised at the caller's .get() before
    the row was written again, the same error at every tick for ever."""
    try:
        got = json.loads(text) if text else None
    except (ValueError, TypeError):
        return None
    return got if isinstance(got, kind) else None


def odict(v):
    """A value of a row's object read as an object - {} for anything else (1.0.251): `x or {}` let
    a string or a list through (a key a version before kept as another type), and its .get() raised
    before the row was written again."""
    return v if isinstance(v, dict) else {}


def fnum(x, default=0.0):
    """A number of a row: a time, a count - `default` for anything else (1.0.250)."""
    if isinstance(x, bool):
        return default
    try:
        v = float(x or 0)
    except (TypeError, ValueError, OverflowError):
        return default
    return v if v == v and v not in (float('inf'), float('-inf')) else default


def log_sparing(key, words, level='warn', every=30):
    """A line that can come thousands of times a second (a database gone,
    a flood): written once per `every` seconds a key, with how many were left
    out since (1.0.59) - a database outage under load wrote 50 MB of log."""
    t = time.monotonic()                        # not stepped with the clock (1.0.287)
    with _LOG_LOCK:
        at, quiet = _LOG_SPARING.get(key, (None, 0))
        if at is not None and t - at < every:
            _LOG_SPARING[key] = (at, quiet + 1)
            return
        _LOG_SPARING[key] = (t, 0)
        if len(_LOG_SPARING) > 1000:
            _LOG_SPARING.clear()
    log(words + where_it_broke(words) +
        (' (and %d more like it in the last %d s)' % (quiet, int(t - at)) if quiet else ''), level)


_BROKE_KINDS = (AttributeError, TypeError, KeyError, IndexError, NameError, UnboundLocalError,
                ZeroDivisionError, RecursionError)


def where_it_broke(words=''):
    """Where in otp a fault of the code itself came from (1.0.250), for a line written while it is
    handled: 'the local users: 'str' object has no attribute 'get'' said what, never where - the
    words of an error otp means to say (ValueError, OSError, the database's) are left as they are."""
    try:
        e = sys.exc_info()[1]
        if not isinstance(e, _BROKE_KINDS) or ' [at ' in str(words):
            return ''
        tb = traceback.extract_tb(e.__traceback__)
        if not tb:
            return ''
        f = tb[-1]
        return ' [at %s:%d in %s]' % (os.path.basename(f.filename or '?'), f.lineno or 0, f.name or '?')
    except Exception:                                   # noqa: BLE001
        return ''


_UNDER_SYSTEMD = bool(os.environ.get('INVOCATION_ID'))


def log(words, level='info'):
    # A line of its own begins only with a time (1.0.57): a newline in what
    # is written - a User-Name, say - continues indented, so it cannot pass
    # for a line of otp's; other control characters are shown, not written.
    words = str(words)
    if len(words) > 20000:
        # A line, not megabytes (1.0.146): a name typed at the sign-in went in whole.
        words = words[:20000] + ' ... (%d characters more)' % (len(words) - 20000)
    words = re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', lambda m: '\\x%02x' % ord(m.group(0)),
                   words).replace('\n', '\n    ')
    line = '%s %-5s %s' % (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), level, words)
    try:
        _log_line(line, level)
    except Exception:                                   # noqa: BLE001
        # Never out of log() (1.0.186): a closed file after a rotation the
        # disk had no room for raised here, out of every RADIUS worker that
        # logged - one by one they ended, and nothing was answered.
        pass


def _log_line(line, level):
    global _LOG_FILE
    with _LOG_LOCK:
        # Rotated away from under it (1.0.94): logrotate's reload is refused
        # to the otp account, and the lines went on into a file deleted the
        # next day. Looked at every 10 s; a new otp.log is opened - and one
        # that could not be (a disk full at night) is tried again (1.0.186).
        t = time.monotonic()
        if _LOG_WANTED[0] and t - _LOG_CHECKED[0] > 10:
            _LOG_CHECKED[0] = t
            try:
                stale = _LOG_FILE is None or _LOG_FILE.closed or \
                    os.stat(str(LOG_DIR / 'otp.log')).st_ino != os.fstat(_LOG_FILE.fileno()).st_ino
            except (OSError, ValueError):
                stale = True
            if stale:
                try:
                    if _LOG_FILE is not None:
                        _LOG_FILE.close()
                except (OSError, ValueError):
                    pass
                _LOG_FILE = None
                try:
                    _LOG_FILE = open(LOG_DIR / 'otp.log', 'a', encoding='utf-8')
                except OSError:
                    _LOG_FILE = None
        if _LOG_FILE:
            try:
                _LOG_FILE.write(line + '\n')
                _LOG_FILE.flush()
            except (OSError, ValueError):
                pass
        # Under systemd, with otp.log open, only warnings and errors go to
        # the journal as well (1.0.136): every line twice, debugging on, and
        # a journald slow to take them held every thread that logs.
        to_err = _LOG_TO_STDERR and (level != 'debug' or CONFIG.get('debug')) and (
            not _LOG_FILE or not _UNDER_SYSTEMD or level in ('warn', 'error', 'crit'))
    if not to_err:
        return
    if _UNDER_SYSTEMD:
        # To the journal by a thread of its own (1.0.186): a journald or a
        # disk that stalls (the night's dumps) held every thread that logs,
        # RADIUS's too, in this write. Full, a line is left out, not waited for.
        try:
            _ERR_Q.put_nowait(line)
        except queue.Full:
            _ERR_DROPPED[0] += 1
        if _ERR_THREAD[0] is None or not _ERR_THREAD[0].is_alive():
            with _LOG_LOCK:
                if _ERR_THREAD[0] is None or not _ERR_THREAD[0].is_alive():
                    _ERR_THREAD[0] = threading.Thread(target=_err_writer, name='log-journal',
                                                      daemon=True)
                    _ERR_THREAD[0].start()
        return
    try:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


_ERR_Q = queue.Queue(maxsize=5000)
_ERR_THREAD = [None]
_ERR_DROPPED = [0]


def _err_writer():
    while True:
        try:
            line = _ERR_Q.get()
            if _ERR_DROPPED[0]:
                n, _ERR_DROPPED[0] = _ERR_DROPPED[0], 0
                sys.stderr.write('(%d lines left out of the journal: it did not take them in '
                                 'time)\n' % n)
            sys.stderr.write(line + '\n')
            sys.stderr.flush()
        except Exception:                               # noqa: BLE001
            time.sleep(0.5)


def debugging(what):
    return bool(CONFIG.get('debug')) and bool(CONFIG.get('debug_' + what, 1))


def log_tail(lines=400):
    path = LOG_DIR / 'otp.log'
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400 * 1024))
            got = f.read().decode('utf-8', 'replace').splitlines()
        return got[-int(lines):]
    except OSError as e:
        return ['%s cannot be read: %s' % (path, e)]


# ---------------------------------------------------------------------------
# Small things, said once
# ---------------------------------------------------------------------------
def now():
    return time.time()


def human_span(seconds):
    s = max(0, int(seconds or 0))
    if s < 60:
        return '%d s' % s
    if s < 3600:
        return '%d min' % (s // 60)
    if s < 86400:
        return '%d h %d min' % (s // 3600, (s % 3600) // 60)
    days = s // 86400
    return '%s %d h' % ('1 day' if days == 1 else '%d days' % days, (s % 86400) // 3600)


def stamp(ts):
    if not ts:
        return '-'
    return datetime.fromtimestamp(float(ts)).strftime('%d-%m-%Y %H:%M:%S')


def short_host():
    try:
        return socket.gethostname().split('.')[0] or 'otp'
    except OSError:
        return 'otp'


# Letters beyond ASCII a name takes (1.0.154, split in 1.0.155): Czech's and
# Slovak's with names_czsk_letters, every language's with names_any_letters;
# both off, none.
NAME_LETTERS_HOME = set('áäčďéěíĺľňóôŕřšťúůýž' + 'áäčďéěíĺľňóôŕřšťúůýž'.upper())


def name_letters_problem(name):
    """'' when the name's letters are ones this server takes, else what is
    wrong with it, in words."""
    if CONFIG.get('names_any_letters'):
        return ''
    import unicodedata
    said = unicodedata.normalize('NFC', str(name or ''))
    home = bool(CONFIG.get('names_czsk_letters'))
    odd = sorted({c for c in said if ord(c) > 127 and not (home and c in NAME_LETTERS_HOME)})
    if not odd:
        return ''
    if home:
        return ('the name %s has letters of another language (%s) - only Czech and Slovak ones '
                'are taken (Settings - The tokens - Letters of other languages in names)'
                % (said[:60], ' '.join(odd[:8])))
    return ('the name %s has letters with accents or of another language (%s) - only letters '
            'without accents are taken (Settings - The tokens - Czech and Slovak letters in '
            'names, Letters of other languages in names)' % (said[:60], ' '.join(odd[:8])))


def dn_list(text):
    """Group names or DNs out of one setting: split on semicolons and new
    lines, never on commas - a DN is mostly commas."""
    if isinstance(text, (list, tuple)):
        pieces = list(text)
    else:
        pieces = re.split(r'[;\n]', str(text or ''))
    return [p.strip() for p in pieces if str(p).strip()]


def cn_of(dn):
    """`CN=VPN Users,OU=Groups,...` as `VPN Users`; a plain name as itself."""
    said = str(dn or '').strip()
    m = re.match(r'(?i)^cn=((?:\\.|[^,])*)', said)
    if m:
        return re.sub(r'\\(.)', r'\1', m.group(1)).strip()
    return said


def password_hash(password, salt=None, rounds=310000):
    salt = salt or secrets.token_bytes(16)
    got = hashlib.pbkdf2_hmac('sha256', str(password).encode('utf-8'), salt, rounds)
    return 'pbkdf2_sha256$%d$%s$%s' % (rounds, base64.b64encode(salt).decode('ascii'),
                                       base64.b64encode(got).decode('ascii'))


def password_ok(password, stored):
    try:
        kind, rounds, salt, want = str(stored or '').split('$')
        if kind != 'pbkdf2_sha256':
            return False
        # The rounds a hash says, kept to a sane span (1.0.248): two thousand million put in by an
        # import or a writer of the database had every try at that name burn minutes of CPU.
        if not 1000 <= int(rounds) <= 5000000:
            return False
        got = hashlib.pbkdf2_hmac('sha256', str(password).encode('utf-8'),
                                  base64.b64decode(salt), int(rounds))
        return hmac.compare_digest(got, base64.b64decode(want))
    except (ValueError, TypeError):
        return False


def password_problem(password):
    """Why a password for an account here will not do, or ''."""
    p = str(password or '')
    if len(p) < 8:
        return 'a password needs at least eight characters'
    if len(p) > 200:
        return 'that password is longer than anybody types'
    return ''
