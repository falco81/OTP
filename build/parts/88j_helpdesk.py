

# ==================================================================================================
# The helpdesk (Jira) (1.0.366, docs/helpdesk-jira.md): what otp sees wrong - the alerts'
# problems - raised as tickets in Jira Service Management, Cloud or Data Center; one ticket a
# problem while it lasts, commented, closed when it is over. Off as it comes; switched on it
# starts in the trial (it says what it would raise and raises nothing). Only the gravest kinds
# of problem are on as they come, and only their faults: RADIUS not answering, a node gone, the
# database, a directory none of whose servers answers, a full disk, a backup, otp's own
# certificate. Limits, storms, quiet hours and delays keep the helpdesk from being flooded.
#
# The module is acme's (1.0.195) made otp's (tests/patches/p366/make_src.py), run in a namespace
# of its own: none of its names meets one of otp's, its E is otp's globals. Made the first time
# it is needed: a fault in it never stops otp from starting, and nothing of it runs while the
# helpdesk is off.
# ==================================================================================================
HELPDESK_SRC = r'''"""
The helpdesk: incidents in Jira Service Management raised by otp itself (1.0.152,
docs/helpdesk-jira.md - Settings → Helpdesk (Jira)).

What otp sees wrong - the alerts (alert_problems: the nodes, the database, the backups, the
disks..., and through HOOKS['alerts'] the certificates: expired, renewal failed, deployment
failed, a test failing, the agents) - becomes a ticket in Jira: a customer request of a service
desk (servicedeskapi) or a plain issue of a project (api/2), on Jira Cloud or Data Center. Each
problem has one ticket while it lasts; a comment when it is still there (as set); a comment and
a transition (as set) when it is over. Nothing is sent until it is switched on, and a new
installation starts in the trial: it says what it would send and sends nothing.

The helpdesk must never be flooded with false positives - every one of these is a setting:

    categories      each kind of problem on or off, the level it needs (only "bad", or "warn"
                    too), how long it must last first (delay), its priority, its own labels
    routing         rules by category, team, level and words: another service desk, request
                    type, project, issue type, priority, labels, assignee - the first that matches
    limits          at most N new tickets an hour and M a day (the rest wait, oldest first);
                    a storm - more than S new at once - one ticket that lists them all
    quiet hours     no new ticket then (only "bad" ones, as set)
    after a ticket  comment while it lasts every R hours (or never); when it is over: after it
                    has been gone for G minutes (a flapping one is not closed and opened again),
                    a comment and the transition named; the same problem back within W hours:
                    the same ticket, commented (reopened as set) - not a new one; a ticket a
                    person closed while the problem lasts is left closed until it is over
    exclusions      words or keys never sent; problems muted one by one (until a time or for good)
    dedupe          before a new ticket, Jira asked for an open one with the problem's label

The state (which problem has which ticket) is kept in meta 'helpdesk:state', the settings in
'helpdesk:config' (the token sealed), the last 400 actions in 'helpdesk:log' - replicated as
every row, so the other node takes over as it is. The work is done by the node that leads (the
renewer's scan calls tick) at most once a minute, in a thread of its own.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# E: otp's own globals, given when the module is made (88j_helpdesk.py)

CONFIG_KEY = 'helpdesk:config'
STATE_KEY = 'helpdesk:state'
LOG_KEY = 'helpdesk:log'
TOKEN_PLACE = 'helpdesk:token'
LOG_MOST = 400
TICK_EVERY_S = 60
_TICK = {'at': 0.0, 'busy': False}
_LOCK = threading.Lock()
SECRET_MASK = '••••••••'

# ---------------------------------------------------------------------------
# The categories: what kind of problem a key of the alerts is
# ---------------------------------------------------------------------------
# (id, title, what it is, icon, key prefixes, default {on, level, delay_min, priority})

def odict(v):
    """A nested object read as an object - {} for anything else (otp 1.0.251)."""
    return v if isinstance(v, dict) else {}

CATEGORIES = [
    ('radius', 'RADIUS not answering', 'A node holds no RADIUS port: sign-ins through it do not '
     'pass.', 'plug', ('radius:',),
     {'on': True, 'level': 'bad', 'delay_min': 5, 'priority': 'Highest'}),
    ('cluster', 'Nodes and the cluster', 'A node not heard from, the nodes apart, the VIP '
     'address, two nodes under one name, a node put back to an older copy of its disk.',
     'ethernet', ('node:', 'split:', 'vip:', 'clash:', 'revert:'),
     {'on': True, 'level': 'bad', 'delay_min': 15, 'priority': 'Highest'}),
    ('database', 'The database', 'The database in trouble, its guard, the replication down, the '
     'key that opens the tokens missing.', 'db', ('db:', 'dbguard:', 'key:', 'repl'),
     {'on': True, 'level': 'bad', 'delay_min': 10, 'priority': 'Highest'}),
    ('directory', 'Directories', 'An Active Directory none of whose servers answers: sign-ins '
     'of its realm do not pass.', 'people', ('dir:',),
     {'on': True, 'level': 'bad', 'delay_min': 15, 'priority': 'High'}),
    ('disks', 'Disks', 'A file system of a node full (or out of inodes).', 'chart',
     ('disk:',), {'on': True, 'level': 'bad', 'delay_min': 30, 'priority': 'High'}),
    ('backups', 'Backups', 'A backup that did not run, did not reach the other machine, or could '
     'not be checked.', 'archive', ('backup:', 'rbackup:', 'rbverify:'),
     {'on': True, 'level': 'bad', 'delay_min': 120, 'priority': 'High'}),
    ('certs', 'otp\'s own certificates', 'The certificate of the pages or of RADIUS ran out, or '
     'its CA did not renew it.', 'lock', ('cert:', 'acme:'),
     {'on': True, 'level': 'bad', 'delay_min': 60, 'priority': 'High'}),
    ('radius_trouble', 'RADIUS in trouble', 'RADIUS answers, but with trouble (slow, refusing '
     'some).', 'pulse', ('radius:trouble:',),
     {'on': False, 'level': 'bad', 'delay_min': 30, 'priority': 'Medium'}),
    ('replication', 'The replication behind', 'The replication behind or with errors - it '
     'still runs.', 'refresh', ('repl:',),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('time', 'Time and clocks', 'A clock off, the time servers, the directory\'s time.',
     'clock', ('time:', 'clock:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('updates', 'Versions and updates', 'Nodes on different versions, an upgrade or a system '
     'update that failed, a restart waiting, what waits after an upgrade.', 'download',
     ('versions', 'upgrade:', 'osup:', 'reboot:', 'after:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('security', 'Security', 'The security check, high security, SELinux.', 'shield',
     ('sec:', 'hisec', 'selinux:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('delivery', 'Mail, SMS and logs', 'Mails that do not go, the SMS gateway, logs not reaching '
     'isemon or the SIEM, SNMP.', 'mail', ('mailq', 'sms:', 'ship:', 'snmp:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('other', 'Anything else', 'What otp sees wrong that is in none of the above.', 'bell', (),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
]
CAT_IDS = [c[0] for c in CATEGORIES]
CAT_BY_ID = {c[0]: c for c in CATEGORIES}
LEVELS = ('bad', 'warn')
PRIORITIES = ('Highest', 'High', 'Medium', 'Low', 'Lowest')
VARIANTS = ('cloud', 'dc')
AUTHS = ('basic', 'bearer')
HOWS = ('request', 'issue')
ON_RESOLVE = ('comment_transition', 'comment', 'nothing')
COMMENT_PUBLIC = ('internal', 'public')


def category_of(key):
    k = str(key or '')
    if k == 'repl':
        return 'database'
    best, cid_best = -1, 'other'
    for cid, _t, _w, _i, prefixes, _d in CATEGORIES:
        for p in prefixes:
            if p == 'repl':
                continue
            if k.startswith(p) and len(p) > best:
                best, cid_best = len(p), cid
    return cid_best


# ---------------------------------------------------------------------------
# The settings
# ---------------------------------------------------------------------------
def defaults():
    cats = {}
    for cid, _t, _w, _i, _p, d in CATEGORIES:
        cats[cid] = dict(d, repeat_h=0, resolve=True, labels=[])
    return {
        'on': False, 'trial': True,
        # the connection
        'variant': 'cloud', 'url': '', 'auth': 'basic', 'user': '', 'token': '',
        'verify_tls': True, 'ca_pem': '', 'proxy': False, 'timeout_s': 20,
        # what is made
        'how': 'request', 'servicedesk_id': '', 'request_type_id': '', 'on_behalf': '',
        'participants': [], 'project_key': '', 'issue_type': 'Incident',
        'priority_field': True, 'labels': ['otp'], 'key_label': True, 'components': [],
        'extra_fields': {}, 'assignee': '',
        # the words
        'lang': '', 'summary': '[otp] {title}', 'description': '{said}\n\n{howto}\n\n{facts}\n\n{details}\n\n{steps}\n\n{link}',
        'summary_cs': '[otp] {title}', 'description_cs': '{said}\n\n{howto}\n\n{facts}\n\n{details}\n\n{steps}\n\n{link}', 'summary_both': 'first',
        'format': 'plain', 'details': True, 'steps_lines': 40,
        # the whole log as an attachment of the ticket
        'attach_log': True, 'attach_comments': False, 'attach_debug': False,
        'attach_max_kb': 512,
        'comment_public': 'internal',
        # what is sent
        'categories': cats, 'routes': [],
        'exclude': [], 'muted': {},
        # the floods
        'per_hour': 6, 'per_day': 30, 'storm': 5, 'storm_window_min': 10,
        'quiet': {'on': False, 'from': 22, 'to': 7, 'weekend': False, 'bad_through': True},
        'repeat_h': 24, 'resolve_after_min': 30, 'on_resolve': 'comment_transition',
        'resolve_transition': 'Resolve', 'resolution': '', 'reopen_h': 24,
        'reopen_transition': '', 'leave_human_closed': True, 'dedupe': True,
        'respect_maintenance': True, 'site_tag': '',
    }


def _jl(raw, default):
    try:
        got = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return default
    return got if isinstance(got, type(default)) else default


def config_raw(store):
    """The settings as kept (the token sealed) merged over the defaults."""
    got = _jl(store.get_meta(CONFIG_KEY) or '{}', {})
    out = defaults()
    for k, v in got.items():
        if k == 'categories' and isinstance(v, dict):
            for cid, c in v.items():
                if cid in out['categories'] and isinstance(c, dict):
                    out['categories'][cid].update(c)
        elif k == 'quiet' and isinstance(v, dict):
            out['quiet'].update(v)
        elif k in out:
            out[k] = v
    return out


def config(store):
    """The settings with the token opened (for the work, never for the pages)."""
    c = config_raw(store)
    tok = c.get('token') or ''
    if tok:
        got = E.unseal_secret(tok, TOKEN_PLACE)
        c['token'] = got if isinstance(got, str) else ''
    return c


def public(store):
    """The settings as the pages and the command line see them - the token only said to be set."""
    c = config_raw(store)
    c['token_set'] = bool(c.get('token'))
    c['token'] = SECRET_MASK if c['token_set'] else ''
    c['ca_set'] = bool(str(c.get('ca_pem') or '').strip())
    return c


def _s(v, n=300):
    return str(v if v is not None else '').strip()[:n]


def _int(v, what, lo, hi):
    if isinstance(v, bool):
        raise ValueError('%s is a number' % what)
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValueError('%s is a number' % what)
    if not lo <= n <= hi:
        raise ValueError('%s is %d to %d' % (what, lo, hi))
    return n


def _words_list(v, most=40, n=120):
    if isinstance(v, str):
        v = [x for x in re.split(r'[\n,;]+', v)]
    if not isinstance(v, (list, tuple)):
        raise ValueError('a list is expected')
    out = []
    for x in v:
        x = _s(x, n)
        if x and x not in out:
            out.append(x)
    return out[:most]


LABEL_RE = re.compile(r'^[^\s]{1,100}\Z')
KEY_RE = re.compile(r'^[A-Z][A-Z0-9_]{0,49}\Z')
ID_RE = re.compile(r'^[0-9]{1,18}\Z')


def _labels(v):
    out = _words_list(v, 20, 100)
    for x in out:
        if not LABEL_RE.match(x):
            raise ValueError('a Jira label has no spaces: "%s"' % x[:60])
    return out


def clean(store, b):
    """Settings sent by the page or the command line, checked and merged over those kept:
    the stored form (the token sealed; a masked token keeps the one kept)."""
    if not isinstance(b, dict):
        raise ValueError('the settings are an object')
    cur = config_raw(store)
    c = json.loads(json.dumps(cur))
    for k in ('on', 'trial', 'verify_tls', 'proxy', 'priority_field', 'key_label',
              'leave_human_closed', 'dedupe', 'respect_maintenance'):
        if k in b:
            c[k] = bool(b[k])
    if 'variant' in b:
        if b['variant'] not in VARIANTS:
            raise ValueError('the Jira is cloud or dc (Data Center / Server)')
        c['variant'] = b['variant']
    if 'url' in b:
        u = _s(b['url'], 300).rstrip('/')
        if u and not re.match(r'^https?://[^\s/?#]+(:\d+)?(/[^\s?#]*)?\Z', u):
            raise ValueError('the address of Jira starts https:// - e.g. https://firm.atlassian.net '
                             'or https://jira.firm.cz/jira')
        c['url'] = u
    if 'auth' in b:
        if b['auth'] not in AUTHS:
            raise ValueError('signing in is basic (a user and an API token or password) or '
                             'bearer (a personal access token)')
        c['auth'] = b['auth']
    if 'user' in b:
        c['user'] = _s(b['user'], 200)
    if 'token' in b:
        t = str(b['token'] or '')
        if t and t != SECRET_MASK:
            if any(ord(ch) < 32 for ch in t) or len(t) > 4000:
                raise ValueError('the token has characters it cannot have')
            c['token'] = E.seal_secret(t.strip(), TOKEN_PLACE)
        elif not t:
            c['token'] = ''
    if 'ca_pem' in b:
        pem = str(b['ca_pem'] or '').strip()
        if pem and '-----BEGIN CERTIFICATE-----' not in pem:
            raise ValueError('the CA is a PEM certificate (-----BEGIN CERTIFICATE-----)')
        c['ca_pem'] = pem[:60000]
    if 'timeout_s' in b:
        c['timeout_s'] = _int(b['timeout_s'], 'the timeout', 3, 120)
    if 'how' in b:
        if b['how'] not in HOWS:
            raise ValueError('a ticket is a service desk request or a Jira issue')
        c['how'] = b['how']
    for k in ('servicedesk_id', 'request_type_id'):
        if k in b:
            v = _s(b[k], 20)
            if v and not ID_RE.match(v):
                raise ValueError('%s is a number' % k.replace('_', ' '))
            c[k] = v
    if 'project_key' in b:
        v = _s(b['project_key'], 50).upper()
        if v and not KEY_RE.match(v):
            raise ValueError('a project key is capital letters and digits (e.g. HD)')
        c['project_key'] = v
    for k, n in (('issue_type', 80), ('on_behalf', 200), ('assignee', 200),
                 ('resolve_transition', 80), ('resolution', 80), ('reopen_transition', 80),
                 ('site_tag', 40)):
        if k in b:
            c[k] = _s(b[k], n)
    if 'participants' in b:
        c['participants'] = _words_list(b['participants'], 20, 200)
    if 'labels' in b:
        c['labels'] = _labels(b['labels'])
    if 'components' in b:
        c['components'] = _words_list(b['components'], 10, 100)
    if 'extra_fields' in b:
        ef = b['extra_fields']
        if isinstance(ef, str):
            ef = ef.strip()
            try:
                ef = json.loads(ef) if ef else {}
            except ValueError as e:
                raise ValueError('the other fields are JSON - %s' % e)
        if not isinstance(ef, dict):
            raise ValueError('the other fields are a JSON object, e.g. {"customfield_10010": '
                             '{"id": "10200"}}')
        if len(json.dumps(ef)) > 20000:
            raise ValueError('the other fields are too long')
        c['extra_fields'] = ef
    if 'lang' in b:
        if b['lang'] not in ('', 'cs', 'en', 'both'):
            raise ValueError('the language is cs, en, both or empty (the alerts\' own)')
        c['lang'] = b['lang']
    for k in ('details', 'attach_log', 'attach_comments', 'attach_debug'):
        if k in b:
            c[k] = bool(b[k])
    if 'format' in b:
        if b['format'] not in ('plain', 'wiki'):
            raise ValueError('the format is plain or wiki (Jira wiki markup)')
        c['format'] = b['format']
    if 'summary_both' in b:
        if b['summary_both'] not in ('first', 'both'):
            raise ValueError('the summary of both languages is first or both')
        c['summary_both'] = b['summary_both']
    for k, lo, hi in (('steps_lines', 0, 500), ('attach_max_kb', 16, 10240)):
        if k in b:
            c[k] = _int(b[k], k.replace('_', ' '), lo, hi)
    for k, n in (('summary', 250), ('description', 8000), ('summary_cs', 250),
                 ('description_cs', 8000)):
        if k in b:
            v = str(b[k] or '').strip()
            if not v:
                raise ValueError('the %s cannot be empty' % k)
            c[k] = v[:n]
    if 'comment_public' in b:
        if b['comment_public'] not in COMMENT_PUBLIC:
            raise ValueError('a comment is internal or public')
        c['comment_public'] = b['comment_public']
    if 'categories' in b:
        cats = b['categories']
        if not isinstance(cats, dict):
            raise ValueError('the categories are an object')
        for cid, one in cats.items():
            if cid not in CAT_BY_ID or not isinstance(one, dict):
                raise ValueError('there is no category %s' % str(cid)[:40])
            t = c['categories'][cid]
            if 'on' in one:
                t['on'] = bool(one['on'])
            if 'level' in one:
                if one['level'] not in LEVELS:
                    raise ValueError('the level is bad or warn')
                t['level'] = one['level']
            if 'delay_min' in one:
                t['delay_min'] = _int(one['delay_min'], 'the delay', 0, 43200)
            if 'repeat_h' in one:
                t['repeat_h'] = _int(one['repeat_h'], 'the repeat', 0, 8760)
            if 'priority' in one:
                t['priority'] = _s(one['priority'], 60)
            if 'resolve' in one:
                t['resolve'] = bool(one['resolve'])
            if 'labels' in one:
                t['labels'] = _labels(one['labels'])
    if 'routes' in b:
        c['routes'] = _routes(b['routes'])
    if 'exclude' in b:
        c['exclude'] = _words_list(b['exclude'], 100, 200)
    if 'muted' in b:
        m = b['muted']
        if not isinstance(m, dict):
            raise ValueError('the muted problems are an object {key: until}')
        c['muted'] = {str(k)[:300]: float(v or 0) for k, v in list(m.items())[:500]}
    for k, lo, hi in (('per_hour', 0, 1000), ('per_day', 0, 10000), ('storm', 0, 1000),
                      ('storm_window_min', 1, 240), ('repeat_h', 0, 8760),
                      ('resolve_after_min', 0, 10080), ('reopen_h', 0, 8760)):
        if k in b:
            c[k] = _int(b[k], k.replace('_', ' '), lo, hi)
    if 'on_resolve' in b:
        if b['on_resolve'] not in ON_RESOLVE:
            raise ValueError('when it is over: comment_transition, comment or nothing')
        c['on_resolve'] = b['on_resolve']
    if 'quiet' in b:
        q = b['quiet']
        if not isinstance(q, dict):
            raise ValueError('the quiet hours are an object')
        for k in ('on', 'weekend', 'bad_through'):
            if k in q:
                c['quiet'][k] = bool(q[k])
        for k in ('from', 'to'):
            if k in q:
                c['quiet'][k] = _int(q[k], 'the hour', 0, 23)
    # what it needs to be switched on
    if c['on']:
        if not c['url']:
            raise ValueError('the address of Jira is needed first')
        if not c['token']:
            raise ValueError('the token (or the password) is needed first')
        if c['auth'] == 'basic' and not c['user']:
            raise ValueError('signing in with a token as basic needs the user (on Jira Cloud '
                             'the e-mail of the account)')
        if c['how'] == 'request' and not (c['servicedesk_id'] and c['request_type_id']):
            raise ValueError('a service desk request needs the service desk and its request '
                             'type (Load from Jira)')
        if c['how'] == 'issue' and not (c['project_key'] and c['issue_type']):
            raise ValueError('a Jira issue needs the project and the issue type')
    return c


def _routes(v):
    if not isinstance(v, list):
        raise ValueError('the routing is a list of rules')
    out = []
    for i, r in enumerate(v[:50]):
        if not isinstance(r, dict):
            raise ValueError('rule %d is an object' % (i + 1))
        cats = [x for x in (r.get('categories') or []) if x in CAT_BY_ID]
        lv = r.get('level') or ''
        if lv not in ('', 'bad', 'warn'):
            raise ValueError('rule %d: the level is bad, warn or any' % (i + 1))
        one = {'name': _s(r.get('name'), 80) or ('Rule %d' % (i + 1)),
               'on': r.get('on', True) is not False,
               'categories': cats, 'teams': _words_list(r.get('teams') or [], 50, 120),
               'level': lv, 'words': _s(r.get('words'), 200),
               'skip': bool(r.get('skip')),
               'servicedesk_id': _s(r.get('servicedesk_id'), 20),
               'request_type_id': _s(r.get('request_type_id'), 20),
               'project_key': _s(r.get('project_key'), 50).upper(),
               'issue_type': _s(r.get('issue_type'), 80), 'priority': _s(r.get('priority'), 60),
               'assignee': _s(r.get('assignee'), 200),
               'labels': _labels(r.get('labels') or []),
               'components': _words_list(r.get('components') or [], 10, 100)}
        for k in ('servicedesk_id', 'request_type_id'):
            if one[k] and not ID_RE.match(one[k]):
                raise ValueError('rule %d: %s is a number' % (i + 1, k.replace('_', ' ')))
        if one['project_key'] and not KEY_RE.match(one['project_key']):
            raise ValueError('rule %d: a project key is capital letters and digits' % (i + 1))
        out.append(one)
    return out


def _changes(old, new):
    out = []
    for k in sorted(set(old) | set(new)):
        a, b = old.get(k), new.get(k)
        if a == b:
            continue
        if k == 'token':
            out.append('the token')
        elif isinstance(a, (bool, int, float)) and isinstance(b, (bool, int, float)) or \
                isinstance(a, str) and isinstance(b, str) and len(a) <= 80 and len(b) <= 80 \
                and k not in ('ca_pem', 'fields_json'):
            out.append('%s: %s -> %s' % (k, json.dumps(a), json.dumps(b)))
        else:
            out.append(k)
    return ', '.join(out)[:1500] or 'nothing'


def save(store, b, by):
    old = config_raw(store)
    c = clean(store, b)
    store.set_meta(CONFIG_KEY, json.dumps(c))
    words = 'the helpdesk (Jira) settings were changed by %s - %s; changed: %s' % (
        by, 'on' + (' in the trial (nothing is sent)' if c['trial'] else '') if c['on'] else 'off',
        _changes(old, c))
    store.add_event('settings', words, 'info', by)
    return public(store)


# ---------------------------------------------------------------------------
# The state and the log
# ---------------------------------------------------------------------------
def state(store):
    st = _jl(store.get_meta(STATE_KEY) or '{}', {})
    st.setdefault('tickets', {})      # key -> ticket info while it is open (or waits to close)
    st.setdefault('closed', {})       # key -> {ticket, closed_at} - for reopening within W h
    st.setdefault('made', [])         # times new tickets were made (the limits)
    st.setdefault('seen', {})         # key -> first seen (the delays)
    st.setdefault('storms', [])       # times a storm ticket was made
    return st


def _save_state(store, st):
    now = time.time()
    st['made'] = [t for t in st.get('made', []) if now - float(t) < 86400][-20000:]
    st['trial_made'] = [t for t in st.get('trial_made', []) if now - float(t) < 86400][-20000:]
    st['storms'] = [t for t in st.get('storms', []) if now - float(t) < 86400][-200:]
    st['closed'] = {k: v for k, v in st.get('closed', {}).items()
                    if now - float((v or {}).get('closed_at') or 0) < 30 * 86400}
    store.set_meta(STATE_KEY, json.dumps(st))


def log_rows(store, limit=200):
    return _jl(store.get_meta(LOG_KEY) or '[]', [])[:limit]


def _log(store, action, words, key='', ticket='', cat='', level='', url=''):
    rows = _jl(store.get_meta(LOG_KEY) or '[]', [])
    rows.insert(0, {'ts': time.time(), 'action': action, 'key': key, 'ticket': ticket,
                    'category': cat, 'level': level, 'words': str(words)[:600], 'url': url})
    store.set_meta(LOG_KEY, json.dumps(rows[:LOG_MOST]))


# ---------------------------------------------------------------------------
# Jira itself
# ---------------------------------------------------------------------------
class JiraError(Exception):
    def __init__(self, words, status=0, retry_after=0, body=''):
        Exception.__init__(self, words)
        self.status = status
        self.retry_after = retry_after
        self.body = body


def _said(st, body):
    """What Jira said, in a line: errorMessage(s), errors{field: msg}."""
    try:
        d = json.loads(body or '{}')
    except ValueError:
        d = None
    bits = []
    if isinstance(d, dict):
        if d.get('errorMessage'):
            bits.append(str(d['errorMessage']))
        for m in d.get('errorMessages') or []:
            bits.append(str(m))
        for k, m in (odict(d.get('errors'))).items():
            bits.append('%s: %s' % (k, m))
        if d.get('message') and not bits:
            bits.append(str(d['message']))
    if not bits:
        txt = re.sub(r'<[^>]+>', ' ', str(body or ''))
        txt = ' '.join(txt.split())[:200]
        if txt:
            bits.append(txt)
    words = '; '.join(bits)[:500]
    what = {400: 'refused (400)', 401: 'not signed in (401) - the user or the token is wrong, '
            'or the token ran out', 403: 'not allowed (403) - the account lacks a permission '
            '(or the CAPTCHA of Data Center after wrong passwords)', 404: 'not found (404) - '
            'it is not there, or the account may not see it', 409: 'in conflict (409)',
            429: 'too many requests (429) - Jira limits the rate', 412: 'refused (412)'}.get(
        st, 'answered %s' % st)
    return what + (' - ' + words if words else '')


class Jira(object):
    """One Jira, Cloud or Data Center: the calls otp makes and nothing else."""

    def __init__(self, cfg):
        self.c = cfg
        self.base = str(cfg.get('url') or '').rstrip('/')
        if not self.base:
            raise JiraError('the address of Jira is not set')
        self.calls = []

    # -- the wire
    def _ctx(self):
        if not self.base.startswith('https://'):
            return None
        if not self.c.get('verify_tls', True):
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            return ctx
        ctx = ssl.create_default_context()
        pem = pem_fix(str(self.c.get('ca_pem') or '')).strip()
        if pem:
            ctx.load_verify_locations(cadata=pem)
        return ctx

    def _auth(self):
        tok = str(self.c.get('token') or '')
        if self.c.get('auth') == 'bearer':
            return 'Bearer ' + tok
        raw = ('%s:%s' % (self.c.get('user') or '', tok)).encode('utf-8')
        return 'Basic ' + base64.b64encode(raw).decode('ascii')

    def _open(self, req, timeout):
        ctx = self._ctx()
        host = urllib.parse.urlsplit(req.full_url).hostname or ''
        proxy = ''
        if self.c.get('proxy') and E.proxy_set() and not E.proxy_skips(host):
            proxy = E.proxy_full('try')
        handlers = [urllib.request.ProxyHandler({'http': proxy, 'https': proxy} if proxy else {})]
        if ctx is not None:
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        return urllib.request.build_opener(*handlers).open(req, timeout=timeout)

    def call(self, method, path, body=None, ok=(200, 201, 204), query=None):
        url = self.base + path
        if query:
            url += '?' + urllib.parse.urlencode(query)
        data = None if body is None else json.dumps(body).encode('utf-8')
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header('Accept', 'application/json')
        req.add_header('Authorization', self._auth())
        req.add_header('User-Agent', 'otp-helpdesk/1')
        if data is not None:
            req.add_header('Content-Type', 'application/json')
        timeout = float(self.c.get('timeout_s') or 20)
        t0 = time.time()
        st, raw, rid = 0, b'', ''
        try:
            resp = self._open(req, timeout)
            st = resp.status
            rid = resp.headers.get('X-AREQUESTID') or ''
            raw = resp.read(4 * 1024 * 1024)
        except urllib.error.HTTPError as e:
            st = e.code
            rid = (e.headers.get('X-AREQUESTID') if e.headers else '') or ''
            try:
                raw = e.read(1024 * 1024)
            except Exception:                           # noqa: BLE001
                raw = b''
            ra = 0
            try:
                ra = int(float((e.headers or {}).get('Retry-After') or 0))
            except (TypeError, ValueError):
                ra = 0
            self.calls.append({'method': method, 'path': path, 'status': st,
                               'ms': int(1000 * (time.time() - t0)), 'id': rid})
            if st not in ok:
                raise JiraError(_said(st, raw.decode('utf-8', 'replace')), st, ra,
                                raw.decode('utf-8', 'replace')[:2000])
        except (urllib.error.URLError, OSError, ssl.SSLError) as e:
            why = getattr(e, 'reason', None) or e
            self.calls.append({'method': method, 'path': path, 'status': 0,
                               'ms': int(1000 * (time.time() - t0)), 'id': ''})
            raise JiraError('Jira could not be reached (%s): %s' % (
                urllib.parse.urlsplit(self.base).hostname, why))
        else:
            self.calls.append({'method': method, 'path': path, 'status': st,
                               'ms': int(1000 * (time.time() - t0)), 'id': rid})
        if st not in ok:
            raise JiraError(_said(st, raw.decode('utf-8', 'replace')), st)
        if not raw:
            return {}
        try:
            return json.loads(raw.decode('utf-8'))
        except ValueError:
            raise JiraError('Jira answered with something that is not JSON - is %s its '
                            'address (with its context path on Data Center)?' % self.base, st)

    # -- what it is
    def server_info(self):
        return self.call('GET', '/rest/api/2/serverInfo')

    def myself(self):
        return self.call('GET', '/rest/api/2/myself')

    def service_desks(self):
        out, start = [], 0
        while True:
            d = self.call('GET', '/rest/servicedeskapi/servicedesk',
                          query={'start': start, 'limit': 50})
            vals = d.get('values') or []
            out += [{'id': str(v.get('id')), 'key': v.get('projectKey') or '',
                     'name': v.get('projectName') or ''} for v in vals]
            if d.get('isLastPage', True) or not vals or len(out) > 500:
                return out
            start += len(vals)

    def request_types(self, sd):
        out, start = [], 0
        while True:
            d = self.call('GET', '/rest/servicedeskapi/servicedesk/%s/requesttype' % sd,
                          query={'start': start, 'limit': 50})
            vals = d.get('values') or []
            out += [{'id': str(v.get('id')), 'name': v.get('name') or '',
                     'about': v.get('description') or ''} for v in vals]
            if d.get('isLastPage', True) or not vals or len(out) > 500:
                return out
            start += len(vals)

    def request_fields(self, sd, rt):
        d = self.call('GET', '/rest/servicedeskapi/servicedesk/%s/requesttype/%s/field' % (sd, rt))
        return [{'id': f.get('fieldId'), 'name': f.get('name') or '',
                 'required': bool(f.get('required')),
                 'values': [{'id': str(v.get('value')), 'name': v.get('label') or ''}
                            for v in (f.get('validValues') or [])][:50]}
                for f in d.get('requestTypeFields') or []]

    def projects(self):
        d = self.call('GET', '/rest/api/2/project')
        return [{'key': p.get('key'), 'name': p.get('name') or '', 'id': str(p.get('id'))}
                for p in (d if isinstance(d, list) else [])][:500]

    def issue_types(self, project):
        try:
            d = self.call('GET', '/rest/api/2/project/%s' % urllib.parse.quote(project, safe=''))
            got = d.get('issueTypes') or []
        except JiraError:
            got = self.call('GET', '/rest/api/2/issuetype') or []
        return [{'id': str(t.get('id')), 'name': t.get('name') or ''}
                for t in got if not t.get('subtask')][:200]

    def priorities(self):
        d = self.call('GET', '/rest/api/2/priority')
        return [{'id': str(p.get('id')), 'name': p.get('name') or ''}
                for p in (d if isinstance(d, list) else [])][:50]

    # -- tickets
    def create(self, t):
        """{how, sd, rt, project, issue_type, summary, description, priority, labels,
        components, assignee, on_behalf, participants, extra} -> {key, id, url}."""
        if t['how'] == 'request':
            fv = {'summary': t['summary'], 'description': t['description']}
            if t.get('priority') and self.c.get('priority_field', True):
                fv['priority'] = {'name': t['priority']}
            if t.get('labels'):
                fv['labels'] = t['labels']
            if t.get('components'):
                fv['components'] = [{'name': n} for n in t['components']]
            fv.update(odict(t.get('extra')))
            body = {'serviceDeskId': t['sd'], 'requestTypeId': t['rt'],
                    'requestFieldValues': fv}
            if t.get('on_behalf'):
                body['raiseOnBehalfOf'] = t['on_behalf']
            if t.get('participants'):
                body['requestParticipants'] = t['participants']
            try:
                d = self.call('POST', '/rest/servicedeskapi/request', body)
            except JiraError as e:
                # a request type without the priority, labels or components on its form: once
                # more without them (they are set on the issue after, where the account may)
                drop = [k for k in ('priority', 'labels', 'components') if k in fv]
                if e.status != 400 or not drop:
                    raise
                for k in drop:
                    fv.pop(k, None)
                d = self.call('POST', '/rest/servicedeskapi/request', body)
                self._after(d.get('issueKey'), t, drop)
            key = d.get('issueKey') or ''
            web = ((odict(d.get('_links'))).get('web') or '') or self.browse(key)
            if t.get('assignee'):
                self._assign(key, t['assignee'])
            return {'key': key, 'id': str(d.get('issueId') or ''), 'url': web}
        fields = {'project': {'key': t['project']}, 'summary': t['summary'],
                  'description': t['description']}
        it = str(t.get('issue_type') or 'Task')
        fields['issuetype'] = {'id': it} if ID_RE.match(it) else {'name': it}
        if t.get('priority') and self.c.get('priority_field', True):
            fields['priority'] = {'name': t['priority']}
        if t.get('labels'):
            fields['labels'] = t['labels']
        if t.get('components'):
            fields['components'] = [{'name': n} for n in t['components']]
        if t.get('assignee'):
            fields['assignee'] = self._who(t['assignee'])
        fields.update(odict(t.get('extra')))
        try:
            d = self.call('POST', '/rest/api/2/issue', {'fields': fields})
        except JiraError as e:
            drop = [k for k in ('priority', 'components', 'assignee') if k in fields]
            if e.status != 400 or not drop or not any(k in str(e) for k in drop):
                raise
            for k in drop:
                if k in str(e):
                    fields.pop(k, None)
            d = self.call('POST', '/rest/api/2/issue', {'fields': fields})
        key = d.get('key') or ''
        return {'key': key, 'id': str(d.get('id') or ''), 'url': self.browse(key)}

    def _who(self, who):
        who = str(who)
        if self.c.get('variant') == 'cloud':
            return {'accountId': who}
        return {'name': who}

    def _assign(self, key, who):
        try:
            self.call('PUT', '/rest/api/2/issue/%s/assignee' % key, self._who(who))
        except JiraError as e:
            E.log_sparing('helpdesk-assign', 'the helpdesk: %s could not be assigned: %s'
                          % (key, e), 'warn', every=3600)

    def _after(self, key, t, what):
        """Priority, labels, components put on an issue made from a request whose form has no
        such fields - where the account may edit the issue; else left as they are."""
        if not key:
            return
        upd = {}
        if 'priority' in what and t.get('priority'):
            upd.setdefault('fields', {})['priority'] = {'name': t['priority']}
        if 'labels' in what and t.get('labels'):
            upd.setdefault('update', {})['labels'] = [{'add': x} for x in t['labels']]
        if 'components' in what and t.get('components'):
            upd.setdefault('update', {})['components'] = [{'add': {'name': n}}
                                                          for n in t['components']]
        if not upd:
            return
        try:
            self.call('PUT', '/rest/api/2/issue/%s' % key, upd)
        except JiraError as e:
            E.log_sparing('helpdesk-after', 'the helpdesk: %s keeps no %s (%s)' % (
                key, ', '.join(what), e), 'info', every=3600)

    def upload(self, path, name, data, extra=None):
        """A multipart POST of one file (X-Atlassian-Token: no-check)."""
        bound = '----otp%s' % hashlib.sha256(data[:4096] + name.encode()).hexdigest()[:24]
        body = b''.join([
            b'--' + bound.encode() + b'\r\n',
            ('Content-Disposition: form-data; name="file"; filename="%s"\r\n' % name).encode(),
            b'Content-Type: text/plain; charset=utf-8\r\n\r\n', data, b'\r\n',
            b'--' + bound.encode() + b'--\r\n'])
        req = urllib.request.Request(self.base + path, data=body, method='POST')
        req.add_header('Accept', 'application/json')
        req.add_header('Authorization', self._auth())
        req.add_header('X-Atlassian-Token', 'no-check')
        req.add_header('User-Agent', 'otp-helpdesk/1')
        req.add_header('Content-Type', 'multipart/form-data; boundary=%s' % bound)
        t0 = time.time()
        try:
            resp = self._open(req, float(self.c.get('timeout_s') or 20) * 3)
            st, raw = resp.status, resp.read(1024 * 1024)
        except urllib.error.HTTPError as e:
            st, raw = e.code, (e.read(65536) if hasattr(e, 'read') else b'')
        except (urllib.error.URLError, OSError, ssl.SSLError) as e:
            raise JiraError('Jira could not be reached: %s' % (getattr(e, 'reason', None) or e))
        self.calls.append({'method': 'POST', 'path': path, 'status': st,
                           'ms': int(1000 * (time.time() - t0)), 'id': ''})
        if st not in (200, 201):
            raise JiraError(_said(st, raw.decode('utf-8', 'replace')), st)
        try:
            return json.loads(raw.decode('utf-8') or '{}')
        except ValueError:
            return {}

    def attach(self, key, name, data, how, sd=''):
        """A file on a ticket: a request's through the service desk (a temporary file, then
        the attachment - not public), else (or where that is refused) on the issue."""
        if how == 'request' and sd:
            try:
                d = self.upload('/rest/servicedeskapi/servicedesk/%s/attachTemporaryFile' % sd,
                                name, data)
                ids = [x.get('temporaryAttachmentId') for x in
                       (d.get('temporaryAttachments') or []) if x.get('temporaryAttachmentId')]
                if ids:
                    self.call('POST', '/rest/servicedeskapi/request/%s/attachment' % key,
                              {'temporaryAttachmentIds': ids,
                               'public': self.c.get('comment_public') == 'public'})
                    return True
            except JiraError as e:
                if e.status not in (400, 403, 404, 415):
                    raise
        self.upload('/rest/api/2/issue/%s/attachments' % key, name, data)
        return True

    def browse(self, key):
        return '%s/browse/%s' % (self.base, key) if key else ''

    def comment(self, key, words, how):
        public = self.c.get('comment_public') == 'public'
        if how == 'request':
            try:
                return self.call('POST', '/rest/servicedeskapi/request/%s/comment' % key,
                                 {'body': words, 'public': public})
            except JiraError as e:
                if e.status not in (400, 403, 404):
                    raise
        return self.call('POST', '/rest/api/2/issue/%s/comment' % key, {'body': words})

    def status(self, key):
        """{name, done} of an issue - done: its status's category is Done."""
        d = self.call('GET', '/rest/api/2/issue/%s' % key, query={'fields': 'status'})
        s = ((odict(d.get('fields'))).get('status') or {})
        cat = ((odict(s.get('statusCategory'))).get('key') or '')
        return {'name': s.get('name') or '', 'done': cat == 'done'}

    def transition(self, key, name, resolution='', words=''):
        """The transition named (or numbered) - False where the issue has none such now."""
        if not name:
            return False
        d = self.call('GET', '/rest/api/2/issue/%s/transitions' % key)
        want = str(name).strip().lower()
        tid = None
        for t in d.get('transitions') or []:
            if str(t.get('id')) == want or str(t.get('name') or '').strip().lower() == want or \
                    str(((odict(t.get('to'))).get('name') or '')).strip().lower() == want:
                tid = str(t.get('id'))
                break
        if not tid:
            return False
        body = {'transition': {'id': tid}}
        if resolution:
            body['fields'] = {'resolution': {'name': resolution}}
        try:
            self.call('POST', '/rest/api/2/issue/%s/transitions' % key, body)
        except JiraError as e:
            if not resolution or e.status != 400:
                raise
            self.call('POST', '/rest/api/2/issue/%s/transitions' % key,
                      {'transition': {'id': tid}})
        return True

    def find_open(self, label):
        """The key of an open issue with this label, or ''."""
        jql = 'labels = "%s" AND statusCategory != Done ORDER BY created DESC' % label
        if self.c.get('variant') == 'cloud':
            d = self.call('GET', '/rest/api/3/search/jql',
                          query={'jql': jql, 'fields': 'status', 'maxResults': 1})
        else:
            d = self.call('GET', '/rest/api/2/search',
                          query={'jql': jql, 'fields': 'status', 'maxResults': 1})
        got = d.get('issues') or []
        return str(got[0].get('key') or '') if got else ''


# ---------------------------------------------------------------------------
# A problem as a ticket
# ---------------------------------------------------------------------------
def key_label(key, cfg=None):
    """A label of the problem (dedupe): otp-<12 hex of the key> (and the site's tag)."""
    tag = re.sub(r'[^a-z0-9]+', '-', str((cfg or {}).get('site_tag') or '').lower()).strip('-')
    h = hashlib.sha256(('%s|%s' % (tag, key)).encode('utf-8')).hexdigest()[:12]
    return 'otp-%s%s' % (tag + '-' if tag else '', h)


def _owner_of(store, key, cache):
    """The team a problem belongs to - otp's problems are the servers', none a team's."""
    return ''


def _teams_up(store, team, cache):
    return [team.lower()] if team else []


def route_of(cfg, p, team_chain):
    """The first rule that matches the problem - None: the general settings."""
    words = ('%s %s %s' % (p.get('title'), p.get('said'), p.get('key'))).lower()
    for r in cfg.get('routes') or []:
        if not r.get('on', True):
            continue
        if r.get('categories') and p['category'] not in r['categories']:
            continue
        if r.get('level') and p['level'] != r['level']:
            continue
        if r.get('teams') and not ({t.lower() for t in r['teams']} & set(team_chain)):
            continue
        if r.get('words') and str(r['words']).lower() not in words:
            continue
        return r
    return None


def _fill(tpl, v):
    out = str(tpl)
    for k, val in v.items():
        out = out.replace('{%s}' % k, str(val))
    return out


def site():
    import socket
    return str(E.CONFIG.get('site_name') or socket.gethostname())


def _tr(lang, words):
    if lang != 'cs':
        return words
    got = CS.get(words)
    if got:
        return got
    for k, v in CS_P:
        m = k.match(words)
        if m:
            out = v
            for i, g in enumerate(m.groups()):
                out = out.replace('{%d}' % i, g)
            return out
    return words


HOWTO = {
    'radius': 'Sign-ins through this node do not pass. Check the otp service on the node '
              '(systemctl status otp), its log, and that nothing else holds the RADIUS ports: '
              'Settings → RADIUS. The other node answers meanwhile, if there is one.',
    'cluster': 'Check the node and the link between the nodes: Settings → High availability.',
    'database': 'Check the database and its replication: Settings → The database, High '
                'availability. A missing key (secrets.key) is put back from a backup.',
    'directory': 'Check the directory\'s servers and otp\'s account in it: Settings → '
                 'Directories. Sign-ins of its realm do not pass meanwhile.',
    'disks': 'Free space on the node: Settings → Disks and logs.',
    'backups': 'Check the backup destination and the last backup: Settings → Backups.',
    'certs': 'otp\'s own certificate: Settings → Certificates and TLS (or Automatic '
             'certificates).',
    'radius_trouble': 'See the log of the node and Settings → RADIUS.',
    'replication': 'Check the link between the nodes and the database: Settings → High '
                   'availability.',
    'time': 'See Settings → Time.',
    'updates': 'See Settings → Upgrades and maintenance, and System updates.',
    'security': 'See Settings → High security and SELinux.',
    'delivery': 'Check mail, the SMS gateway and the log shipping: Settings → Mail, Codes by '
                'e-mail and SMS, isemon, Syslog and SIEM.',
    'other': 'Open otp at the link below.',
}
STEP_LINES = 40


def _when_of(ts):
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(float(ts))) if ts else '-'
    except (TypeError, ValueError):
        return '-'


def _left_words(na, lang):
    if not na:
        return ''
    d = int((float(na) - time.time()) // 86400)
    if d < 0:
        return _tr(lang, 'expired {0} days ago').replace('{0}', str(-d))
    return _tr(lang, 'in {0} days').replace('{0}', str(d))


def _scrub(text_):
    try:
        t = E.scrub_secret(text_)
    except Exception:                                   # noqa: BLE001
        t = str(text_)
    # bearer tokens, basic credentials, private keys - never into a ticket
    t = re.sub(r'(?i)(authorization:\s*)(bearer|basic)\s+\S+', r'\1\2 ***', t)
    t = re.sub(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----',
               '-----(a private key, left out)-----', t, flags=re.S)
    return t


def _job_lines(row, debug=False, most=None):
    steps = []
    try:
        steps = json.loads(row.get('steps') or '[]')
    except ValueError:
        steps = []
    out = []
    for st in steps:
        if not isinstance(st, (list, tuple)) or len(st) < 3:
            continue
        if st[1] == 'debug' and not debug:
            continue
        mark = {'ok': 'OK  ', 'warn': 'WARN', 'bad': 'FAIL', 'debug': 'dbg '}.get(st[1], '    ')
        out.append('%s %s %s' % (time.strftime('%H:%M:%S', time.localtime(float(st[0]))), mark,
                                 _scrub(st[2]).replace('\n', ' | ')))
    if most and len(out) > most:
        out = ['…'] + out[-most:]
    return out


def context_of(store, key, lang, cfg=None, debug=False):
    """What is known around a problem, for a person who has to put it right: the advice for its
    kind (what the alerts say of it is the ticket's own text; no job of otp's has steps)."""
    return {'details': [], 'jobs': [],
            'howto': _tr(lang, HOWTO.get(category_of(key), HOWTO['other']))}


def _events_near(store, p, lang, most=80):
    """For a problem of the nodes: the warnings and faults of the last day (of its node)."""
    try:
        rows = store.db.rows("SELECT ts, kind, level, node, words FROM events WHERE ts > ? AND "
                             "level IN ('warn', 'bad', 'error') ORDER BY id DESC LIMIT 400",
                             (time.time() - 86400,))
    except Exception:                                   # noqa: BLE001
        return []
    node = p.get('node') or ''
    got = [r for r in rows if not node or (r.get('node') or '') in ('', node)][:most]
    return ['%s %-5s %-12s %s' % (time.strftime('%m-%d %H:%M:%S', time.localtime(float(r['ts']))),
                                  r.get('level') or '', (r.get('kind') or '')[:12],
                                  _scrub(' '.join(str(r.get('words') or '').split()))[:400])
            for r in reversed(got)]


def _langs(cfg):
    """The languages of a ticket: [('cs'|'en', summary tpl, description tpl)] - two for both."""
    lg = cfg.get('lang') or ''
    if lg == 'both':
        return [('cs', cfg.get('summary_cs') or cfg['summary'],
                 cfg.get('description_cs') or cfg['description']),
                ('en', cfg['summary'], cfg['description'])]
    if not lg:
        lg = E.alerts_lang()
    if lg == 'cs':
        return [('cs', cfg.get('summary_cs') or cfg['summary'],
                 cfg.get('description_cs') or cfg['description'])]
    return [('en', cfg['summary'], cfg['description'])]


def say_in(cfg, words):
    """A sentence of otp's (a comment) in the ticket's language(s)."""
    ls = [x[0] for x in _langs(cfg)]
    got = [_tr(lg, words) for lg in ls]
    return got[0] if len(got) == 1 or got[0] == got[1] else '%s\n%s' % (got[0], got[1])


def _table(rows, wiki):
    rows = [(a, b) for a, b in rows if b not in (None, '')]
    if not rows:
        return ''
    if wiki:
        return '\n'.join('||%s|%s|' % (a, str(b).replace('|', '/').replace('\n', ' '))
                         for a, b in rows)
    w = min(24, max(len(a) for a, _b in rows))
    return '\n'.join('%s %s' % ((a + ':').ljust(w + 1), b) for a, b in rows)


def _fill_lang(store, cfg, p, lg, tpl_sum, tpl_desc, route, team, ctx, wiki):
    cat = CAT_BY_ID[p['category']]
    link = E.alerts_link() + '#settings/' + str(p.get('pane') or 'alerts')
    level_words = _tr(lg, 'a fault') if p['level'] == 'bad' else _tr(lg, 'a warning')
    since = float(p.get('since') or time.time())
    dur = max(0, int(time.time() - since))
    dur_words = ('%d h %d min' % (dur // 3600, dur % 3600 // 60)) if dur >= 3600 else \
        '%d min' % (dur // 60)
    facts = _table([(_tr(lg, 'Category'), _tr(lg, cat[1])), (_tr(lg, 'Level'), level_words),
                    (_tr(lg, 'Node'), p.get('node') or '-'),
                    (_tr(lg, 'Since'), _when_of(since)), (_tr(lg, 'Lasts'), dur_words),
                    (_tr(lg, 'Site'), site()),
                    (_tr(lg, 'otp'), getattr(E, '__version__', '') or ''),
                    (_tr(lg, 'Problem'), p['key'])], wiki)
    c = ctx or {}
    det = _table(c.get('details') or [], wiki)
    nlines = int(cfg.get('steps_lines') or STEP_LINES)
    steps = ''
    jobs = c.get('jobs') or []
    if jobs and nlines:
        j = jobs[0]
        lines = _job_lines(j, cfg.get('attach_debug'), nlines)
        head = '%s #%s (%s, %s, %s)' % (_tr(lg, 'The last job'), j['id'], j.get('kind') or '',
                                       _when_of(j.get('ts')),
                                       _tr(lg, 'went well') if int(j.get('ok') or 0) else
                                       _tr(lg, 'failed'))
        body = '\n'.join(lines)
        steps = ('h4. %s\n{noformat}\n%s\n{noformat}' % (head, body)) if wiki else \
            '%s:\n%s' % (head, body)
    hd = (lambda t: 'h4. %s\n' % t) if wiki else (lambda t: '%s:\n' % t)
    title = _tr(lg, p.get('title') or p['key'])
    said = _tr(lg, p.get('said') or '') if p.get('said') else title
    v = {'title': title, 'said': said, 'node': p.get('node') or '-', 'level': level_words,
         'category': _tr(lg, cat[1]), 'key': p['key'], 'team': team or '-',
         'facts': (hd(_tr(lg, 'The problem')) + facts) if facts else '',
         'details': (hd(_tr(lg, 'What otp knows of it')) + det) if det else '',
         'steps': steps,
         'howto': (hd(_tr(lg, 'What to do')) + c.get('howto', '')) if c.get('howto') else '',
         'link': _tr(lg, 'Open in otp:') + ' ' + link, 'url': link,
         'since': _when_of(since), 'duration': dur_words, 'site': site(),
         'version': getattr(E, '__version__', '') or '', 'route': (route or {}).get('name') or ''}
    summary = ' '.join(_fill(tpl_sum, v).split())
    desc = _fill(tpl_desc, v)
    desc = re.sub(r'\n{3,}', '\n\n', desc).strip()
    return summary, desc


def attachment_of(store, cfg, p, ctx, tk):
    """The whole log of a problem as a text file: what the ticket says, what is known, every
    step of its last jobs (debug lines as set), the warnings of the last day for the nodes'."""
    out = ['otp - %s' % tk['summary'], '=' * 72, '',
           'Problem: %s' % p['key'], 'Site: %s' % site(), 'Made: %s' % _when_of(time.time()), '',
           tk['description'], '']
    jobs = (ctx or {}).get('jobs') or []
    for j in jobs:
        out += ['-' * 72, 'Job #%s  %s  %s  %s' % (j['id'], j.get('kind') or '',
                                                  _when_of(j.get('ts')),
                                                  'ok' if int(j.get('ok') or 0) else
                                                  (j.get('state') or 'failed')),
                _scrub(j.get('said') or ''), '-' * 72]
        out += _job_lines(j, cfg.get('attach_debug'))
        out.append('')
    if not jobs:
        ev = _events_near(store, p, 'en')
        if ev:
            out += ['-' * 72, 'Warnings and faults of the last 24 h', '-' * 72] + ev
    data = '\n'.join(out).encode('utf-8')
    most = int(cfg.get('attach_max_kb') or 512) * 1024
    if len(data) > most:
        data = data[:most] + b'\n... (cut at %d kB)\n' % (most // 1024)
    name = 'otp-%s-%s.log' % (re.sub(r'[^A-Za-z0-9]+', '-', p['key']).strip('-')[:60],
                               time.strftime('%Y%m%d-%H%M'))
    return name, data


def ticket_of(store, cfg, p, lang, route=None, team='', ctx=None):
    """What the ticket of a problem says and where it goes - in its language or in both."""
    cc = cfg['categories'][p['category']]
    r = route or {}
    wiki = cfg.get('format') == 'wiki'
    if ctx is None and cfg.get('details', True):
        ctx = context_of(store, p['key'], (_langs(cfg)[0][0]), cfg)
    sums, descs = [], []
    for lg, ts_, td in _langs(cfg):
        c2 = ctx
        if ctx is not None and len(_langs(cfg)) > 1:
            c2 = context_of(store, p['key'], lg, cfg) if cfg.get('details', True) else ctx
        s1, d1 = _fill_lang(store, cfg, p, lg, ts_, td, r, team, c2, wiki)
        sums.append(s1)
        descs.append(d1)
    summary = sums[0] if len(sums) == 1 or sums[0] == sums[1] else \
        (sums[0] if cfg.get('summary_both') != 'both' else '%s / %s' % (sums[0], sums[1]))
    desc = descs[0] if len(descs) == 1 else '%s\n\n----\n\n%s' % (descs[0], descs[1])
    labels = list(cfg.get('labels') or []) + list(cc.get('labels') or []) + \
        list(r.get('labels') or [])
    if cfg.get('key_label', True):
        labels.append(key_label(p['key'], cfg))
    seen = []
    for x in labels:
        if x not in seen:
            seen.append(x)
    return {'how': cfg['how'], 'sd': r.get('servicedesk_id') or cfg['servicedesk_id'],
            'rt': r.get('request_type_id') or cfg['request_type_id'],
            'project': r.get('project_key') or cfg['project_key'],
            'issue_type': r.get('issue_type') or cfg['issue_type'],
            'priority': r.get('priority') or cc.get('priority') or '',
            'labels': seen[:30], 'components': list(r.get('components') or
                                                    cfg.get('components') or []),
            'assignee': r.get('assignee') or cfg.get('assignee') or '',
            'on_behalf': cfg.get('on_behalf') or '', 'participants': cfg.get('participants') or [],
            'extra': cfg.get('extra_fields') or {}, 'summary': summary[:250],
            'description': desc[:30000], 'route': r.get('name') or '', '_ctx': ctx}


def _storm_ticket(cfg, ps, lang):
    lines = ['- %s%s' % (p.get('title') or p['key'], (' (%s)' % p['node']) if p.get('node')
                         else '') for p in ps[:60]]
    if len(ps) > 60:
        lines.append(_tr(lang, '...and more') + ' (%d)' % (len(ps) - 60))
    summary = '[otp] ' + _tr(lang, '{0} problems at once').replace('{0}', str(len(ps)))
    desc = '%s\n\n%s\n\n%s %s' % (
        _tr(lang, 'More problems began together than the storm limit lets through one by one - '
                  'often one cause (a network, a node, a CA). They are listed here; this ticket '
                  'is commented when they are over.'),
        '\n'.join(lines), _tr(lang, 'Open in otp:'), E.alerts_link() + '#settings/alerts')
    worst = 'bad' if any(p['level'] == 'bad' for p in ps) else 'warn'
    pr = 'Highest' if worst == 'bad' else 'High'
    labels = list(cfg.get('labels') or []) + ['otp-storm']
    return {'how': cfg['how'], 'sd': cfg['servicedesk_id'], 'rt': cfg['request_type_id'],
            'project': cfg['project_key'], 'issue_type': cfg['issue_type'], 'priority': pr,
            'labels': labels, 'components': list(cfg.get('components') or []),
            'assignee': cfg.get('assignee') or '', 'on_behalf': cfg.get('on_behalf') or '',
            'participants': cfg.get('participants') or [], 'extra': cfg.get('extra_fields') or {},
            'summary': summary[:250], 'description': desc, 'route': ''}


# ---------------------------------------------------------------------------
# The decisions
# ---------------------------------------------------------------------------
def in_quiet(cfg, now=None):
    q = cfg.get('quiet') or {}
    if not q.get('on'):
        return False
    t = time.localtime(now or time.time())
    if q.get('weekend') and t.tm_wday >= 5:
        return True
    a, b, h = int(q.get('from') or 0), int(q.get('to') or 0), t.tm_hour
    if a == b:
        return False
    return (a <= h < b) if a < b else (h >= a or h < b)


def _muted(cfg, key, now):
    until = (odict(cfg.get('muted'))).get(key)
    if until is None:
        return False
    return float(until) == 0 or float(until) > now


def _excluded(cfg, p):
    text = ('%s %s %s' % (p.get('key'), p.get('title'), p.get('said'))).lower()
    for w in cfg.get('exclude') or []:
        if w and w.lower() in text:
            return w
    return ''


def plan(store, cfg, problems, st, now=None):
    """What each problem gets now: [{key, category, level, title, said, node, since, team,
    verdict, why, wait_s, ticket}] - verdict: ticket (there is one), make, wait, skip, off,
    held, quiet, muted. Nothing is sent here."""
    now = now or time.time()
    out = []
    cache = {}
    seen = st.get('seen') or {}
    for k, p in problems.items():
        cat = category_of(k)
        cc = cfg['categories'].get(cat) or {}
        team = _owner_of(store, k, cache)
        one = {'key': k, 'category': cat, 'level': p.get('level') or 'warn',
               'title': p.get('title') or k, 'said': p.get('said') or '', 'node': p.get('node') or '',
               'pane': p.get('pane') or '', 'since': float(seen.get(k) or now), 'team': team,
               'verdict': '', 'why': '', 'wait_s': 0, 'ticket': ''}
        t = (odict(st.get('tickets'))).get(k)
        if t:
            one.update(verdict='ticket', ticket=t.get('ticket') or '', url=t.get('url') or '',
                       why='a ticket is open for it')
            out.append(one)
            continue
        if not cc.get('on'):
            one.update(verdict='off', why='its category is switched off')
        elif cc.get('level') == 'bad' and one['level'] != 'bad':
            one.update(verdict='off', why='only faults of this category make a ticket - this is '
                                          'a warning')
        elif _muted(cfg, k, now):
            one.update(verdict='muted', why='muted' + (
                ' until ' + time.strftime('%Y-%m-%d %H:%M', time.localtime(
                    float(cfg['muted'][k]))) if float(cfg['muted'][k]) else ' for good'))
        elif _excluded(cfg, one):
            one.update(verdict='skip', why='its words hold "%s" - never sent' % _excluded(cfg, one))
        else:
            chain = _teams_up(store, team, cache)
            r = route_of(cfg, one, chain)
            if r and r.get('skip'):
                one.update(verdict='skip', why='the rule "%s" leaves it out' % r['name'])
            else:
                one['route'] = r['name'] if r else ''
                wait = float(cc.get('delay_min') or 0) * 60 - (now - one['since'])
                if wait > 0:
                    one.update(verdict='wait', wait_s=int(wait),
                               why='it must last %d min first' % int(cc.get('delay_min') or 0))
                else:
                    one.update(verdict='make', why='due')
        out.append(one)
    return out


def _budget(cfg, st, now, trial=False):
    made = [float(t) for t in st.get('trial_made' if trial else 'made', [])]
    h = len([t for t in made if now - t < 3600])
    d = len([t for t in made if now - t < 86400])
    ph, pd = int(cfg.get('per_hour') or 0), int(cfg.get('per_day') or 0)
    left_h = (ph - h) if ph else 10 ** 6
    left_d = (pd - d) if pd else 10 ** 6
    return max(0, min(left_h, left_d)), h, d


def _cfg_ready(cfg):
    if not cfg.get('url') or not cfg.get('token'):
        return 'the connection is not set'
    if cfg['how'] == 'request' and not (cfg.get('servicedesk_id') and cfg.get('request_type_id')):
        return 'the service desk and its request type are not set'
    if cfg['how'] == 'issue' and not (cfg.get('project_key') and cfg.get('issue_type')):
        return 'the project and the issue type are not set'
    return ''


def _lang(cfg):
    return cfg.get('lang') or E.alerts_lang()


def run(store, now=None, problems=None, jira=None, force=False):
    """One turn: the problems now against the tickets - made, commented, closed (or, in the
    trial, only said). -> {made, commented, closed, held, said, trial, error}."""
    with _LOCK:
        return _run(store, now, problems, jira, force)


def _run(store, now, problems, jira, force):
    now = now or time.time()
    cfg = config(store)
    res = {'made': 0, 'commented': 0, 'closed': 0, 'held': 0,
           'trial': bool(cfg['trial']) or not cfg['on'],
           'error': '', 'said': []}
    if not cfg['on'] and not force:
        return res
    lang = _lang(cfg)
    st = state(store)
    if problems is None:
        problems = E.alert_problems(store, lang)
    # first seen (the delays count from when otp saw it, not from when it began)
    seen = st.setdefault('seen', {})
    for k in problems:
        seen.setdefault(k, now)
    for k in list(seen):
        if k not in problems and k not in st['tickets']:
            seen.pop(k, None)
    # switched off, nothing is ever sent - a turn by hand only says what it would do
    trial = bool(cfg['trial']) or not cfg['on']
    if not trial:
        # what the trial noted as made is no ticket: out of the trial, those are made for real
        for k in [k for k, t in st['tickets'].items() if t.get('ticket') == 'TRIAL']:
            st['tickets'].pop(k, None)
        st['closed'] = {k: v for k, v in st['closed'].items() if v.get('ticket') != 'TRIAL'}
    ready = _cfg_ready(cfg)
    if ready and not trial:
        st['last_error'] = ready
        _save_state(store, st)
        res['error'] = ready
        return res
    # Jira not asked again for a while after it failed (5 min, doubling to an hour)
    back = float(st.get('back_until') or 0)
    if not trial and back > now and not force:
        res['error'] = 'waiting after an error until %s' % time.strftime(
            '%H:%M', time.localtime(back))
        return res
    maint = cfg.get('respect_maintenance', True) and E.alerts_quiet_until(store) > now
    j = None

    def J():
        nonlocal j
        if j is None:
            j = jira or Jira(cfg)
        return j

    try:
        rows = plan(store, cfg, problems, st, now)
        # 1. tickets of problems still there: a comment every R hours
        for r in rows:
            if r['verdict'] != 'ticket':
                continue
            t = st['tickets'][r['key']]
            t.pop('gone_at', None)
            if t.get('storm'):
                continue
            cc = cfg['categories'].get(r['category']) or {}
            rep = int(cc.get('repeat_h') or 0) or int(cfg.get('repeat_h') or 0)
            if maint:
                continue
            if rep and now - float(t.get('said_at') or t.get('made_at') or now) >= rep * 3600 and \
                    not t.get('human_closed'):
                words = '%s\n%s: %s' % (
                    say_in(cfg, 'Still there.'), say_in(cfg, 'Since'),
                    time.strftime('%Y-%m-%d %H:%M', time.localtime(float(t.get('made_at') or now))))
                if r.get('said'):
                    words += '\n' + r['said']
                if trial:
                    _log(store, 'trial', 'would comment %s: still there' % t['ticket'], r['key'],
                         t['ticket'], r['category'], r['level'])
                else:
                    try:
                        if cfg.get('leave_human_closed', True) and _human_closed(J(), cfg, t):
                            t['human_closed'] = True
                            _log(store, 'left', '%s was closed in Jira while it lasts - left '
                                 'closed until it is over' % t['ticket'], r['key'], t['ticket'],
                                 r['category'], r['level'], t.get('url', ''))
                        else:
                            J().comment(t['ticket'], words, t.get('how') or cfg['how'])
                            if cfg.get('attach_log', True) and cfg.get('attach_comments'):
                                _attach(store, cfg, J(), t['ticket'], t.get('how') or cfg['how'],
                                        dict(problems[r['key']], key=r['key'],
                                             category=r['category'], since=r['since']), lang)
                            _log(store, 'comment', 'still there', r['key'], t['ticket'],
                                 r['category'], r['level'], t.get('url', ''))
                            res['commented'] += 1
                    except JiraError as e:
                        if not _soft(e):
                            raise
                        _log(store, 'error', 'the comment on %s was refused: %s' % (t['ticket'], e),
                             r['key'], t['ticket'], r['category'], r['level'], t.get('url', ''))
                t['said_at'] = now
        # 2. tickets whose problem is over: after G minutes gone, comment and transition
        gone_after = int(cfg.get('resolve_after_min') or 0) * 60
        storms = {}
        for k in list(st['tickets']):
            t = st['tickets'][k]
            if k in problems:
                continue
            if maint:
                # a node in maintenance or being upgraded: what it hid is not over
                t.pop('gone_at', None)
                continue
            if trial and t.get('ticket') != 'TRIAL':
                # a real ticket of the live days: the trial says nothing to it and keeps it
                continue
            t.setdefault('gone_at', now)
            if now - float(t['gone_at']) < gone_after:
                continue
            if t.get('storm'):
                storms.setdefault(t['ticket'], []).append(k)
                continue
            cat = t.get('category') or category_of(k)
            cc = cfg['categories'].get(cat) or {}
            try:
                _close(store, cfg, J, t, k, cc.get('resolve', True), lang, trial, res, now)
            except JiraError as e:
                if not _soft(e):
                    raise
                _log(store, 'error', 'closing %s was refused: %s - forgotten here' % (
                    t['ticket'], e), k, t['ticket'], cat, t.get('level', ''), t.get('url', ''))
            st['tickets'].pop(k, None)
            st['closed'][k] = {'ticket': t['ticket'], 'url': t.get('url', ''),
                               'closed_at': now, 'how': t.get('how')}
        for tk, keys in storms.items():
            left = [k for k, t in st['tickets'].items() if t.get('ticket') == tk and
                    k not in keys]
            if left:
                continue
            t = st['tickets'][keys[0]]
            try:
                _close(store, cfg, J, t, 'storm', True, lang, trial, res, now)
            except JiraError as e:
                if not _soft(e):
                    raise
                _log(store, 'error', 'closing %s was refused: %s - forgotten here' % (
                    t['ticket'], e), 'storm', t['ticket'])
            for k in keys:
                st['tickets'].pop(k, None)
                # a problem of the storm back soon goes to the same ticket, as any other
                st['closed'][k] = {'ticket': t['ticket'], 'url': t.get('url', ''),
                                   'closed_at': now, 'how': t.get('how')}
        # 3. new tickets: the limits, the quiet hours, the storm
        due = [r for r in rows if r['verdict'] == 'make']
        if maint:
            for r in due:
                r.update(verdict='quiet', why='a node is in maintenance or upgraded - held')
            due = []
        if due and in_quiet(cfg, now):
            q = cfg['quiet']
            keep = [r for r in due if q.get('bad_through', True) and r['level'] == 'bad']
            for r in due:
                if r not in keep:
                    r.update(verdict='quiet', why='the quiet hours - it waits')
            due = keep
        due.sort(key=lambda r: (r['level'] != 'bad', r['since']))
        storm = int(cfg.get('storm') or 0)
        fresh = [r for r in due if now - r['since'] <= 60 * int(cfg.get('storm_window_min') or 10)
                 + 60 * int((cfg['categories'].get(r['category']) or {}).get('delay_min') or 0)]
        left, _h, _d = _budget(cfg, st, now, trial)
        if storm and len(fresh) > storm and left > 0:
            ps = sorted(fresh, key=lambda r: r['since'])
            tk = _storm_ticket(cfg, ps, lang)
            got = _make(store, cfg, J, tk, None, trial, res, now, st, lang,
                        words='%d problems at once' % len(ps))
            if got:
                for r in ps:
                    st['tickets'][r['key']] = {'ticket': got['key'], 'url': got['url'],
                                               'made_at': now, 'storm': True, 'how': cfg['how'],
                                               'category': r['category'], 'level': r['level'],
                                               'title': r['title']}
                    r.update(verdict='ticket', ticket=got['key'], why='in the storm ticket')
            due = [r for r in due if r not in fresh]
            left, _h, _d = _budget(cfg, st, now, trial)
        refused = st.setdefault('refused', {})
        for k in [k for k, v in refused.items() if now - float(v or 0) >= REFUSED_WAIT_S]:
            refused.pop(k, None)
        for r in due:
            if left <= 0:
                r.update(verdict='held', why='the limit of new tickets is reached - it waits')
                res['held'] += 1
                continue
            if r['key'] in refused:
                r.update(verdict='held', why='Jira refused its ticket - tried again within an hour')
                res['held'] += 1
                continue
            back = st['closed'].get(r['key'])
            reopen = int(cfg.get('reopen_h') or 0)
            if back and reopen and now - float(back.get('closed_at') or 0) < reopen * 3600:
                # the same problem back soon: the same ticket, commented (and reopened)
                if trial:
                    _log(store, 'trial', 'would comment (back) %s' % back['ticket'], r['key'],
                         back['ticket'], r['category'], r['level'])
                    # noted for the trial only: the real ticket stays among the closed
                    st['tickets'][r['key']] = {'ticket': 'TRIAL', 'url': '', 'made_at': now,
                                               'said_at': now, 'how': cfg['how'],
                                               'category': r['category'], 'level': r['level'],
                                               'title': r['title']}
                    r.update(verdict='ticket', ticket=back['ticket'])
                    continue
                else:
                    try:
                        J().comment(back['ticket'], '%s\n%s' % (
                            say_in(cfg, 'It is back.'), r.get('said') or r['title']),
                            back.get('how') or cfg['how'])
                        if cfg.get('reopen_transition'):
                            J().transition(back['ticket'], cfg['reopen_transition'])
                        _log(store, 'reopen', 'back within %d h' % reopen, r['key'],
                             back['ticket'], r['category'], r['level'], back.get('url', ''))
                        res['commented'] += 1
                    except JiraError as e:
                        if e.status not in (403, 404):
                            raise
                        back = None
                if back:
                    st['tickets'][r['key']] = {'ticket': back['ticket'], 'url': back.get('url', ''),
                                               'made_at': now, 'said_at': now,
                                               'how': back.get('how') or cfg['how'],
                                               'category': r['category'], 'level': r['level'],
                                               'title': r['title']}
                    st['closed'].pop(r['key'], None)
                    r.update(verdict='ticket', ticket=back['ticket'])
                    continue
            route = None
            for x in cfg.get('routes') or []:
                if x.get('name') == r.get('route'):
                    route = x
                    break
            tk = ticket_of(store, cfg, dict(problems[r['key']], key=r['key'],
                                            category=r['category'], since=r['since']),
                           lang, route, r.get('team') or '')
            # dedupe: an open issue with its label (made before the state was lost)
            if cfg.get('dedupe', True) and cfg.get('key_label', True) and not trial:
                try:
                    have = J().find_open(key_label(r['key'], cfg))
                except JiraError as e:
                    have = ''
                    if e.status in (401, 0):
                        raise
                if have:
                    st['tickets'][r['key']] = {'ticket': have, 'url': J().browse(have),
                                               'made_at': now, 'said_at': now,
                                               'how': cfg['how'], 'category': r['category'],
                                               'level': r['level'], 'title': r['title']}
                    _log(store, 'found', 'an open issue had its label already - taken',
                         r['key'], have, r['category'], r['level'], J().browse(have))
                    r.update(verdict='ticket', ticket=have)
                    continue
            try:
                got = _make(store, cfg, J, tk, r, trial, res, now, st, lang)
            except JiraError as e:
                if not _soft(e):
                    raise
                refused[r['key']] = now
                _log(store, 'error', 'Jira refused the ticket: %s - tried again within an hour' % e,
                     r['key'], '', r['category'], r['level'])
                r.update(verdict='held', why='Jira refused its ticket: %s' % str(e)[:200])
                res['held'] += 1
                continue
            if got:
                st['tickets'][r['key']] = {'ticket': got['key'], 'url': got['url'],
                                           'made_at': now, 'said_at': now, 'how': cfg['how'],
                                           'category': r['category'], 'level': r['level'],
                                           'title': r['title'], 'route': tk.get('route')}
                r.update(verdict='ticket', ticket=got['key'])
            left -= 1
        st['back_until'] = 0
        st['fails'] = 0
        st['last_ok'] = now
        st['last_error'] = ''
    except JiraError as e:
        fails = int(st.get('fails') or 0) + 1
        st['fails'] = fails
        wait = e.retry_after or min(3600, 300 * (2 ** min(fails - 1, 4)))
        st['back_until'] = now + wait
        st['last_error'] = str(e)
        res['error'] = str(e)
        _log(store, 'error', str(e))
        if fails == 1 or fails % 6 == 0:
            store.add_event('helpdesk', 'the helpdesk (Jira) could not be reached or refused: %s'
                            % str(e)[:300], 'warn')
    except Exception as e:                              # noqa: BLE001
        # not Jira's word (an answer not as expected, the database a moment): what this turn did
        # is kept below all the same, and the next turn waits as after an error
        fails = int(st.get('fails') or 0) + 1
        st['fails'] = fails
        st['back_until'] = now + min(3600, 300 * (2 ** min(fails - 1, 4)))
        st['last_error'] = 'the turn failed: %s' % str(e)[:300]
        res['error'] = st['last_error']
        E.log_sparing('helpdesk-turn', 'the helpdesk: a turn failed: %r' % e, 'warn', every=3600)
    st['checked'] = now
    _save_state(store, st)
    return res


REFUSED_WAIT_S = 3600


def _soft(e):
    """Jira refused this one ticket (a 4xx of its own): the turn goes on with the others. Not
    reached, the token refused (401) or too many asked (429): the whole turn waits."""
    return 400 <= int(e.status or 0) < 500 and e.status not in (401, 429)


def _human_closed(j, cfg, t):
    try:
        return j.status(t['ticket'])['done']
    except JiraError as e:
        if e.status == 404:
            return True
        raise


def _attach(store, cfg, j, key, how, p, lang, ctx=None, tk=None):
    """The whole log of the problem attached to its ticket - never failing the turn."""
    try:
        if ctx is None:
            ctx = context_of(store, p['key'], _langs(cfg)[0][0], cfg)
        if tk is None:
            tk = ticket_of(store, cfg, p, lang, None, p.get('team') or '', ctx)
        name, data = attachment_of(store, cfg, p, ctx, tk)
        j.attach(key, name, data, how, tk.get('sd') or cfg.get('servicedesk_id'))
        _log(store, 'attach', '%s (%d kB)' % (name, max(1, len(data) // 1024)), p['key'], key)
    except JiraError as e:
        _log(store, 'error', 'the log could not be attached to %s: %s' % (key, e), p['key'], key)
    except Exception as e:                              # noqa: BLE001
        E.log_sparing('helpdesk-attach', 'the helpdesk: the log of %s: %s' % (key, e), 'warn',
                      every=3600)


def _make(store, cfg, J, tk, r, trial, res, now, st, lang, words=''):
    key = r['key'] if r else 'storm'
    cat = r['category'] if r else ''
    lvl = r['level'] if r else ''
    if trial:
        _log(store, 'trial', 'would make: %s%s' % (tk['summary'], (' (rule %s)' % tk['route'])
                                                    if tk.get('route') else ''), key, '', cat, lvl)
        res['said'].append(tk['summary'])
        # in the trial the problem is noted as said, so it is not said again every minute
        st.setdefault('trial_made', []).append(now)
        return {'key': 'TRIAL', 'url': ''}
    got = J().create(tk)
    st.setdefault('made', []).append(now)
    if not r:
        st.setdefault('storms', []).append(now)
    res['made'] += 1
    _log(store, 'make', words or tk['summary'], key, got['key'], cat, lvl, got.get('url', ''))
    store.add_event('helpdesk', 'a ticket %s was raised in Jira: %s' % (got['key'], tk['summary']),
                    'info')
    if r and cfg.get('attach_log', True) and got.get('key'):
        _attach(store, cfg, J(), got['key'], tk['how'], dict(r, key=r['key']), lang,
                tk.get('_ctx'), tk)
    return got


def _close(store, cfg, J, t, key, resolve, lang, trial, res, now):
    how = cfg.get('on_resolve') or 'comment_transition'
    if how == 'nothing' or not resolve or t.get('ticket') == 'TRIAL':
        if t.get('ticket') == 'TRIAL':
            _log(store, 'trial', 'would close: over', key, '', t.get('category', ''),
                 t.get('level', ''))
        return
    if trial:
        _log(store, 'trial', 'would close %s: over' % t['ticket'], key, t['ticket'],
             t.get('category', ''), t.get('level', ''))
        return
    words = say_in(cfg, 'It is over - otp sees it no more.') + '\n%s: %s' % (
        say_in(cfg, 'Since'), time.strftime('%Y-%m-%d %H:%M', time.localtime(
            float(t.get('gone_at') or now))))
    try:
        if t.get('human_closed') or (cfg.get('leave_human_closed', True) and
                                     _human_closed(J(), cfg, t)):
            _log(store, 'over', 'over - the ticket was closed in Jira already', key, t['ticket'],
                 t.get('category', ''), t.get('level', ''), t.get('url', ''))
            return
        J().comment(t['ticket'], words, t.get('how') or cfg['how'])
        did = False
        if how == 'comment_transition':
            did = J().transition(t['ticket'], cfg.get('resolve_transition') or '',
                                 cfg.get('resolution') or '')
        _log(store, 'close', 'over' + (' - moved to %s' % cfg.get('resolve_transition')
                                       if did else (' - commented (no transition "%s" there)'
                                                    % cfg.get('resolve_transition')
                                                    if how == 'comment_transition' else
                                                    ' - commented')),
             key, t['ticket'], t.get('category', ''), t.get('level', ''), t.get('url', ''))
        res['closed'] += 1
    except JiraError as e:
        if e.status == 404:
            _log(store, 'over', 'over - the ticket is gone from Jira', key, t['ticket'])
            return
        raise


# ---------------------------------------------------------------------------
# For the pages
# ---------------------------------------------------------------------------
def overview(store):
    cfg = config(store)
    st = state(store)
    lang = _lang(cfg)
    try:
        problems = E.alert_problems(store, lang)
    except Exception as e:                              # noqa: BLE001
        problems = {}
        E.log_sparing('helpdesk-view', 'the helpdesk: the alerts: %s' % e, 'warn', every=600)
    now = time.time()
    rows = [r for r in plan(store, cfg, problems, st, now) if r.get('verdict') != 'off']
    left, h, d = _budget(cfg, st, now, bool(cfg.get('trial')))
    counts = {}
    for r in rows:
        counts[r['category']] = counts.get(r['category'], 0) + 1
    open_ = []
    for k, t in (odict(st.get('tickets'))).items():
        open_.append(dict(t, key=k, gone=bool(t.get('gone_at')),
                          category=t.get('category') or category_of(k)))
    open_.sort(key=lambda t: -float(t.get('made_at') or 0))
    return {'config': public(store), 'problems': rows, 'tickets': open_[:300],
            'counts': counts, 'made_hour': h, 'made_day': d, 'left': left,
            'quiet_now': in_quiet(cfg, now),
            'maintenance': bool(cfg.get('respect_maintenance', True) and
                                E.alerts_quiet_until(store) > now),
            'last_ok': st.get('last_ok'), 'last_error': st.get('last_error') or '',
            'checked': st.get('checked'), 'back_until': st.get('back_until') or 0,
            'ready': _cfg_ready(cfg),
            'categories': [{'id': c[0], 'title': c[1], 'says': c[2], 'icon': c[3],
                            'prefixes': list(c[4])} for c in CATEGORIES],
            'priorities': list(PRIORITIES), 'log': log_rows(store, 60),
            'lead': True}


def connection_try(cfg_over=None, store=None):
    """Try the connection, step by step: [{step, ok, words, ms}] and what Jira is."""
    cfg = config(store) if store is not None else {}
    if cfg_over:
        for k, v in cfg_over.items():
            if k == 'token' and (not v or v == SECRET_MASK):
                continue
            cfg[k] = v
    steps, info = [], {}
    try:
        j = Jira(cfg)
    except JiraError as e:
        return {'ok': False, 'steps': [{'step': 'the address', 'ok': False, 'words': str(e)}],
                'info': {}}
    for name, fn in (('what Jira it is', j.server_info), ('who otp signs in as', j.myself)):
        t0 = time.time()
        try:
            d = fn()
            if name == 'what Jira it is':
                info.update(version=d.get('version') or '', kind=d.get('deploymentType') or '',
                            title=d.get('serverTitle') or '', base=d.get('baseUrl') or '')
                words = '%s %s%s' % (d.get('deploymentType') or 'Jira', d.get('version') or '',
                                     (' - ' + d['serverTitle']) if d.get('serverTitle') else '')
                kind = str(d.get('deploymentType') or '').lower()
                if kind and ((kind == 'cloud') != (cfg.get('variant') == 'cloud')):
                    words += ' - set as %s here' % ('Cloud' if cfg.get('variant') == 'cloud'
                                                    else 'Data Center')
            else:
                info.update(me=d.get('displayName') or d.get('name') or '',
                            account=d.get('accountId') or d.get('name') or '',
                            mail=d.get('emailAddress') or '')
                words = '%s%s' % (d.get('displayName') or d.get('name') or '?',
                                  (' <%s>' % d['emailAddress']) if d.get('emailAddress') else '')
            steps.append({'step': name, 'ok': True, 'words': words,
                          'ms': int(1000 * (time.time() - t0))})
        except JiraError as e:
            steps.append({'step': name, 'ok': False, 'words': str(e),
                          'ms': int(1000 * (time.time() - t0))})
            return {'ok': False, 'steps': steps, 'info': info}
    t0 = time.time()
    if cfg.get('how') == 'issue':
        try:
            ps = j.projects()
            info['projects'] = ps
            ok = not cfg.get('project_key') or any(p['key'] == cfg['project_key'] for p in ps)
            steps.append({'step': 'the projects', 'ok': ok, 'ms': int(1000 * (time.time() - t0)),
                          'words': '%d seen%s' % (len(ps), '' if ok else
                                                  ' - %s is not among them' % cfg['project_key'])})
        except JiraError as e:
            steps.append({'step': 'the projects', 'ok': False, 'words': str(e)})
    else:
        try:
            sds = j.service_desks()
            info['servicedesks'] = sds
            sd = str(cfg.get('servicedesk_id') or '')
            ok = not sd or any(x['id'] == sd for x in sds)
            steps.append({'step': 'the service desks', 'ok': ok,
                          'ms': int(1000 * (time.time() - t0)),
                          'words': '%d seen%s' % (len(sds), '' if ok else
                                                  ' - %s is not among them' % sd)})
            if sd and ok:
                t0 = time.time()
                rts = j.request_types(sd)
                info['request_types'] = rts
                rt = str(cfg.get('request_type_id') or '')
                ok = not rt or any(x['id'] == rt for x in rts)
                steps.append({'step': 'its request types', 'ok': ok,
                              'ms': int(1000 * (time.time() - t0)),
                              'words': '%d seen%s' % (len(rts), '' if ok else
                                                      ' - %s is not among them' % rt)})
        except JiraError as e:
            steps.append({'step': 'the service desks', 'ok': False, 'words': str(e)})
    return {'ok': all(s['ok'] for s in steps), 'steps': steps, 'info': info,
            'calls': j.calls}


def lookup(store, what, b):
    """What the pickers offer, read from Jira: servicedesks, request_types, fields, projects,
    issue_types, priorities."""
    cfg = config(store)
    for k, v in (odict(b.get('config'))).items():
        if k == 'token' and (not v or v == SECRET_MASK):
            continue
        cfg[k] = v
    j = Jira(cfg)
    if what == 'servicedesks':
        return {'items': j.service_desks()}
    if what == 'request_types':
        return {'items': j.request_types(_s(b.get('servicedesk_id'), 20))}
    if what == 'fields':
        return {'items': j.request_fields(_s(b.get('servicedesk_id'), 20),
                                          _s(b.get('request_type_id'), 20))}
    if what == 'projects':
        return {'items': j.projects()}
    if what == 'issue_types':
        return {'items': j.issue_types(_s(b.get('project_key'), 50))}
    if what == 'priorities':
        return {'items': j.priorities()}
    raise ValueError('nothing to look up as %s' % what)


def _examples(store):
    """A problem of each of the gravest kinds for the preview - made up."""
    out = []

    def one(key, cat, title, said, pane):
        out.append({'key': key, 'category': cat, 'level': 'bad', 'title': title, 'said': said,
                    'node': key.split(':')[1] if ':' in key else '', 'pane': pane,
                    'since': time.time() - 3 * 3600, 'example': True})
    one('radius:otp-b', 'radius', 'RADIUS is not listening on otp-b', 'The server holds no RADIUS '
        'port - sign-ins through this node do not pass.', 'radius')
    one('node:otp-b', 'cluster', 'otp-b is not heard from', 'Last heard from 20 min ago. The other '
        'node answers RADIUS - if it is up, or the replication is down.', 'ha')
    one('db:otp-a', 'database', 'The database is in trouble', 'RADIUS on otp-a could not use the '
        'database: connection refused', 'db')
    one('dir:corp', 'directory', 'No server of the directory corp answers', 'dc1.corp.example: '
        'timed out; dc2.corp.example: timed out', 'dir')
    one('disk:otp-a:/var', 'disks', 'otp-a: /var is 98 % full', '', 'logs')
    return out


def sample(store, b=None, key=None):
    """The ticket a problem would make, as set now (the page's preview): the ticket, its log
    file (its name, size and text) and the problems to choose from."""
    cfg = config(store)
    if b:
        over = clean(store, dict(b, on=False))
        for k in ('summary', 'description', 'summary_cs', 'description_cs', 'summary_both',
                  'format', 'details', 'steps_lines', 'attach_log', 'attach_debug',
                  'attach_max_kb', 'labels', 'components', 'lang', 'categories',
                  'routes', 'key_label', 'site_tag', 'how', 'project_key', 'issue_type',
                  'servicedesk_id', 'request_type_id', 'assignee', 'extra_fields'):
            cfg[k] = over[k]
    lang = _lang(cfg)
    st = state(store)
    try:
        probs = E.alert_problems(store, lang)
    except Exception:                                   # noqa: BLE001
        probs = {}
    rows = plan(store, cfg, probs, st)
    choices = [{'key': r['key'], 'title': r['title'], 'category': r['category'],
                'level': r['level'], 'real': True} for r in rows]
    ex = _examples(store)
    choices += [{'key': e['key'], 'title': e['title'], 'category': e['category'],
                 'level': e['level'], 'real': False} for e in ex
                if e['key'] not in {c['key'] for c in choices}]
    pick = None
    if key:
        pick = next((r for r in rows if r['key'] == key), None)
        if pick is None:
            e = next((e for e in ex if e['key'] == key), None)
            if e:
                pick = dict(e)
    if pick is None:
        pick = next((r for r in rows if r['verdict'] in ('make', 'wait', 'ticket')), None) or \
            (dict(ex[0]) if ex else None)
    if pick.get('example'):
        p = dict(pick)
        team = _owner_of(store, p['key'], {})
    else:
        p = dict(probs[pick['key']], key=pick['key'], category=pick['category'],
                 since=pick['since'])
        team = pick.get('team') or ''
    chain = _teams_up(store, team, {})
    r = route_of(cfg, dict(p, title=p.get('title'), said=p.get('said', '')), chain)
    ctx = context_of(store, p['key'], _langs(cfg)[0][0], cfg) if cfg.get('details', True) \
        else None
    tk = ticket_of(store, cfg, p, lang, r, team, ctx)
    name, data = attachment_of(store, cfg, p, ctx, tk)
    tk.pop('_ctx', None)
    return {'ticket': tk, 'key': p['key'], 'choices': choices[:80],
            'attachment': {'on': bool(cfg.get('attach_log', True)), 'name': name,
                           'size': len(data), 'text': data.decode('utf-8', 'replace')[:20000]}}


def test_ticket(store, by):
    """A real ticket that says it is a test - made at once, whatever the limits, never in the
    trial's place."""
    cfg = config(store)
    why = _cfg_ready(cfg)
    if why:
        raise ValueError(why)
    lang = _lang(cfg)
    p = {'key': 'test:%d' % int(time.time()), 'category': 'other', 'level': 'warn',
         'title': _tr(lang, 'A test from otp - it can be closed'),
         'said': _tr(lang, 'otp can raise tickets here. Nothing is wrong.'), 'node': '',
         'pane': 'helpdesk', 'since': time.time()}
    tk = ticket_of(store, cfg, p, lang, None, '')
    tk['priority'] = ''
    tk['labels'] = [x for x in tk['labels'] if not x.startswith('otp-')] + ['otp-test']
    j = Jira(cfg)
    got = j.create(tk)
    _log(store, 'test', 'a test ticket by %s' % by, p['key'], got['key'], 'other', 'warn',
         got.get('url', ''))
    store.add_event('helpdesk', 'a test ticket %s was raised in Jira by %s' % (got['key'], by),
                    'info', by)
    return got


def mute(store, key, until, by):
    c = config_raw(store)
    m = dict(odict(c.get('muted')))
    if until is None:
        m.pop(key, None)
        words = 'the helpdesk: %s is no longer muted (%s)' % (key, by)
    else:
        m[key] = float(until)
        words = 'the helpdesk: %s muted %s by %s' % (
            key, 'for good' if not until else 'until ' + time.strftime(
                '%Y-%m-%d %H:%M', time.localtime(float(until))), by)
    c['muted'] = m
    store.set_meta(CONFIG_KEY, json.dumps(c))
    store.add_event('settings', words, 'info', by)
    return m


def forget(store, key, by):
    """A problem's ticket forgotten here (Jira untouched): the next turn may make a new one."""
    if not _LOCK.acquire(timeout=60):
        raise ValueError('a turn of the helpdesk is running - try again in a minute')
    try:
        st = state(store)
        t = st['tickets'].pop(key, None)
        st['closed'].pop(key, None)
        _save_state(store, st)
    finally:
        _LOCK.release()
    if t:
        _log(store, 'forget', 'forgotten here by %s (Jira untouched)' % by, key, t.get('ticket', ''))
    return bool(t)


def tick(store, force=False, wait=False):
    """On the node that leads (the renewer's scan): at most once a minute, in a thread of its
    own. Never raises."""
    if _TICK['busy'] or (not force and time.time() - _TICK['at'] < TICK_EVERY_S):
        return
    _TICK['at'] = time.time()
    try:
        raw = store.get_meta(CONFIG_KEY)
    except Exception:                                   # noqa: BLE001
        return
    if not raw or not _jl(raw, {}).get('on'):
        return
    _TICK['busy'] = True

    def go():
        try:
            run(store)
        except Exception as e:                          # noqa: BLE001
            E.log_sparing('helpdesk', 'the helpdesk (Jira): %s' % e, 'warn', every=900)
        finally:
            _TICK['busy'] = False
    if wait:
        go()
    else:
        threading.Thread(target=go, name='otp-helpdesk', daemon=True).start()


# The words in Czech (the kit's translation, 1.0.366)
CS = {
"...and more": "...a další",
"0: always a new ticket.": "0: vždy nový tiket.",
"0: as in Floods.": "0: jako v Proti zahlcení.",
"0: never - the ticket says it once.": "0: nikdy – tiket to řekne jednou.",
"0: never one ticket for many.": "0: nikdy jeden tiket pro víc problémů.",
"0: no limit.": "0: bez limitu.",
"A CA of your own (PEM)": "Vlastní CA (PEM)",
"A customer the request is raised for; empty - the account otp signs in as.": "Zákazník, za kterého se požadavek zakládá; prázdné – účet, pod kterým se otp přihlašuje.",
"A day": "Za den",
"A file system of a node filling up (or out of inodes).": "Souborový systém uzlu se zaplňuje (nebo mu docházejí inody).",
"A fresh log with each \"still there\".": "Čerstvý log s každým „stále trvá“.",
"A label of the problem": "Štítek problému",
"A problem whose key, title or words hold one of these is never raised. Muted problems are listed below.": "Problém, jehož klíč, název nebo text obsahuje něco z toho, se nikdy nezaloží. Ztlumené problémy jsou níže.",
"A real ticket is raised in Jira now, saying it is a test from otp - whatever the trial and the limits. It can be closed at once.": "V Jiře se teď založí skutečný tiket s tím, že jde o test z otp – bez ohledu na zkoušku a limity. Lze ho hned uzavřít.",
"A request of a service desk (customers see it on the portal) or a plain issue of a project.": "Požadavek service desku (zákazníci ho vidí na portálu) nebo obyčejný úkol projektu.",
"A step waits for a person on the node - the command is in the text above.": "Na uzlu čeká krok na člověka – příkaz je v textu výše.",
"A storm": "Bouře",
"A team takes the teams below it. Empty: any - and otp's own.": "Tým zahrnuje týmy pod sebou. Prázdné: jakýkoli – i vlastní věci otp.",
"A test fails": "Test selhává",
"A test from otp - it can be closed": "Zkouška z otp - lze uzavřít",
"A text file on each new ticket: what it says, what is known, every step of its last jobs - or, for a problem of the nodes, the warnings of the last day.": "Textový soubor u každého nového tiketu: co říká, co je známo, každý krok posledních úloh – u problému uzlů varování za poslední den.",
"A ticket as it would be": "Tiket, jak by vypadal",
"A ticket closed in Jira": "Tiket uzavřený v Jiře",
"A ticket is": "Tiket je",
"A turn runs by itself every minute on the node that leads.": "Běh se spouští sám každou minutu na vedoucím uzlu.",
"API token": "API token",
"Accept": "Povolit",
"Add a rule": "Přidat pravidlo",
"Address": "Adresa",
"An Active Directory none of whose servers answers.": "Active Directory, jejíž žádný server neodpovídá.",
"An hour": "Za hodinu",
"An upgrade or a system update that failed, a restart waiting.": "Nepovedený upgrade nebo aktualizace systému, čekající restart.",
"Anything else": "Cokoli dalšího",
"As Jira shows it": "Jak to ukáže Jira",
"As much as helps to put it right - never a password, a token or a private key.": "Tolik, kolik pomůže problém vyřešit – nikdy heslo, token ani privátní klíč.",
"As sent": "Jak se posílá",
"Asking Jira…": "Ptám se Jiry…",
"Asking…": "Ptám se…",
"Assignee": "Řešitel",
"Attach the whole log": "Přiložit celý log",
"Attached": "Přiloženo",
"Back": "Zpět",
"Back again": "Znovu zpět",
"Backups": "Zálohy",
"Before a new ticket, Jira is asked for an open one with the problem's label.": "Před novým tiketem se Jira zeptá na otevřený se štítkem problému.",
"Categories": "Kategorie",
"Category": "Kategorie",
"Certificate": "Certifikát",
"Certificate expired": "Certifikát vypršel",
"Check its certificate": "Ověřovat certifikát",
"Check the backup destination and the last backup: Settings → Backups.": "Zkontrolujte cíl zálohy a poslední zálohu: Nastavení → Zálohy.",
"Check the database and its replication: Settings → The database, High availability. A missing key (secrets.key) is put back from a backup.": "Zkontrolujte databázi a její replikaci: Nastavení → Databáze, Vysoká dostupnost. Chybějící klíč (secrets.key) se vrací ze zálohy.",
"Check the database: Settings → The database.": "Zkontrolujte databázi: Nastavení → Databáze.",
"Check the directory's servers and otp's account in it: Settings → Directories. Sign-ins of its realm do not pass meanwhile.": "Zkontrolujte servery adresáře a účet otp v něm: Nastavení → Adresáře. Přihlášení jeho realmu mezitím neprojdou.",
"Check the link between the nodes and the database: Settings → High availability.": "Zkontrolujte spojení mezi uzly a databázi: Nastavení → Vysoká dostupnost.",
"Check the node and the link between the nodes: Settings → High availability.": "Zkontrolujte uzel a spojení mezi uzly: Nastavení → Vysoká dostupnost.",
"Close when over": "Uzavřít, až pomine",
"Closed": "Uzavřeno",
"Closed by a person while the problem lasts: left closed - no comments, not raised again until it is over and back.": "Uzavřel ho člověk, zatímco problém trvá: zůstane zavřený – bez komentářů, znovu se nezaloží, dokud problém nepomine a nevrátí se.",
"Cloud": "Cloud",
"Comment": "Komentář",
"Comment and move": "Komentovat a přesunout",
"Comment every (h)": "Komentovat každých (h)",
"Commented": "Okomentováno",
"Comments are": "Komentáře jsou",
"Components": "Komponenty",
"Connection": "Připojení",
"Czech / English": "Česky / anglicky",
"Czech only": "Jen česky",
"Data Center": "Data Center",
"Delete the rule": "Smazat pravidlo",
"Deployment": "Nasazení",
"Deployment failed": "Nasazení selhalo",
"Deployments": "Nasazení",
"Description": "Popis",
"Detailed": "Podrobný",
"Directories": "Adresáře",
"Disks": "Disky",
"Done": "Hotovo",
"Due now": "K obnovení teď",
"E-mail of the account": "E-mail účtu",
"Each language has its own words; what is between braces is put in, in the ticket's language.": "Každý jazyk má vlastní texty; co je ve složených závorkách, se vloží v jazyce tiketu.",
"Earlier": "Dříve",
"Empty: as the screen says.": "Prázdné: jak říká obrazovka.",
"Empty: only commented.": "Prázdné: jen komentář.",
"Ending, not renewed by itself": "Končí a sám se neobnoví",
"English": "angličtina",
"Error": "Chyba",
"Every ticket goes where Connection says. Add a rule to send a team's certificates elsewhere, or to leave a lab out.": "Každý tiket jde tam, kam říká Připojení. Přidejte pravidlo, chcete-li poslat certifikáty týmu jinam nebo vynechat laboratoř.",
"Everything otp sees wrong now, and what the helpdesk does with it - as set and saved.": "Vše, co otp teď vidí špatně, a co s tím helpdesk udělá – podle uloženého nastavení.",
"Failed in a row": "Selhalo za sebou",
"Fault or warning": "Chyba, nebo varování",
"Faults": "Chyby",
"Faults go through": "Chyby projdou",
"Floods": "Proti zahlcení",
"For Data Center behind the firm's own CA: its root (and intermediates).": "Pro Data Center za firemní CA: její kořen (a mezilehlé).",
"For good": "Natrvalo",
"For the helpdesk": "Pro helpdesk",
"Forget": "Zapomenout",
"Forget it": "Zapomenout",
"Forget the ticket": "Zapomenout tiket",
"Forgotten": "Zapomenuto",
"Form": "Podoba",
"Found": "Nalezeno",
"Free space on the node: Settings → Disks and logs.": "Uvolněte místo na uzlu: Nastavení → Disky a logy.",
"From": "Od",
"Held - quiet": "Pozdrženo – klid",
"Held - the limit": "Pozdrženo – limit",
"Held in maintenance": "Pozdržet při údržbě",
"How long it lasts": "Jak dlouho trvá",
"In the description; the whole job is in the log attached.": "V popisu; celá úloha je v přiloženém logu.",
"In the problem's label - two installations raising into one Jira never take each other's tickets.": "Ve štítku problému – dvě instalace zakládající do jedné Jiry si nikdy nevezmou tikety navzájem.",
"In which language the tickets are written - or in both, Czech first - and whether Jira shows them formatted.": "V jakém jazyce se tikety píší – nebo v obou, nejdřív česky – a zda je Jira zobrazí formátované.",
"Internal": "Interní",
"Issue type": "Typ úkolu",
"It is back.": "Je to zpět.",
"It is over - otp sees it no more.": "Pominulo - otp to už nevidí.",
"Its category": "Jeho kategorie",
"Its name, the status it goes to, or its number.": "Jeho název, stav, do kterého vede, nebo číslo.",
"Its own labels": "Vlastní štítky",
"Its team": "Jeho tým",
"Jira": "Jira",
"Jira 8.14 and newer": "Jira 8.14 a novější",
"Jira Service Management": "Jira Service Management",
"Jira issue": "Úkol v Jiře",
"Jira offers none": "Jira žádné nenabízí",
"Jira wiki markup": "Jira wiki markup",
"Key": "Klíč",
"Kind": "Druh",
"Labels": "Štítky",
"Language": "Jazyk",
"Language and form": "Jazyk a podoba",
"Last deployed": "Naposledy nasazeno",
"Last error": "Poslední chyba",
"Last run": "Naposledy spuštěn",
"Last tried": "Naposledy zkoušeno",
"Last worked": "Naposledy fungoval",
"Lasts": "Trvá",
"Lasts at least (min)": "Trvá alespoň (min)",
"Later": "Později",
"Leave it out": "Vynechat",
"Left closed": "Ponecháno zavřené",
"Left out": "Vynecháno",
"Level": "Úroveň",
"Limits": "Limity",
"Lines of the last job": "Řádky poslední úlohy",
"Linux / Unix server (SSH)": "Server Linux / Unix (SSH)",
"Live": "Ostrý provoz",
"Live: what lasts long enough becomes a ticket in Jira.": "Ostrý provoz: co trvá dost dlouho, se stane tiketem v Jiře.",
"Load from Jira": "Načíst z Jiry",
"Log": "Log",
"Look for it first": "Nejdřív ho hledat",
"Made at id.atlassian.com → Security → API tokens, for an account that may raise requests in the service desk.": "Vytvoří se na id.atlassian.com → Security → API tokens, pro účet, který smí zakládat požadavky v service desku.",
"Mail, SMS and logs": "Maily, SMS a logy",
"Maintenance - held": "Údržba – pozdrženo",
"Merged into each ticket's fields - the ids of custom fields differ on every Jira (Load the fields of the request type).": "Přidají se k polím každého tiketu – ID vlastních polí se v každé Jiře liší (Zobrazit pole typu požadavku).",
"More problems beginning together than this - one cause, most often: one ticket that lists them all, closed when every one is over.": "Víc problémů začínajících najednou – nejčastěji jedna příčina: jeden tiket, který je všechny vypíše, uzavřený, až pominou všechny.",
"More than": "Víc než",
"Mute a day": "Ztlumit na den",
"Muted": "Ztlumeno",
"NO": "NE",
"Names": "Jména",
"Never sent": "Nikdy se neposílá",
"New tickets at most - the rest wait, the faults first, the oldest first. Comments and closing are not counted.": "Nejvýše tolik nových tiketů – ostatní čekají, chyby a nejstarší první. Komentáře a uzavírání se nepočítají.",
"No new ticket then - it waits for the morning. Faults may still go.": "Tehdy žádný nový tiket – počká do rána. Chyby mohou projít.",
"No ticket at all for what this rule matches.": "Pro to, čemu pravidlo odpovídá, žádný tiket.",
"Node": "Uzel",
"Nodes and the cluster": "Uzly a cluster",
"None chosen: every one.": "Nic nevybráno: všechny.",
"Not at once: a problem that comes and goes would close and open tickets all day.": "Ne hned: problém, který přichází a odchází, by celý den zavíral a otevíral tikety.",
"Not sent": "Neposílá se",
"Not used with the language chosen": "Se zvoleným jazykem se nepoužije",
"Nothing": "Nic",
"Nothing is muted. Mute a problem on the Overview.": "Nic není ztlumené. Problém ztlumíte v Přehledu.",
"Now": "Teď",
"OK": "OK",
"Of a problem there is now, or an example of each kind - as set here, saved or not.": "Pro problém, který teď je, nebo příklad každého druhu – podle nastavení zde, uloženého i neuloženého.",
"Off": "Vypnuto",
"Off only for a test - anyone between could read the token.": "Vypínat jen pro zkoušku – kdokoli mezi by mohl přečíst token.",
"Off where the screen has no priority.": "Vypněte, kde obrazovka prioritu nemá.",
"On every ticket - without spaces.": "Na každém tiketu – bez mezer.",
"One ticket a problem while it lasts; closed when it has been over long enough.": "Jeden tiket na problém, dokud trvá; uzavře se, až je dost dlouho pryč.",
"One ticket a problem. A comment now and then that it is still there.": "Jeden tiket na problém. Občas komentář, že stále trvá.",
"Open in otp:": "Otevřít v otp:",
"Open in otp: and the address": "Otevřít v otp: a adresa",
"Open otp at the link below.": "Otevřete otp odkazem níže.",
"Other fields (JSON)": "Další pole (JSON)",
"Over": "Přes",
"Over for at least (min)": "Pryč alespoň (min)",
"Overview": "Přehled",
"Participants": "Účastníci",
"Password or token": "Heslo nebo token",
"Personal access token": "Osobní přístupový token",
"Plain text": "Běžný text",
"Priority": "Priorita",
"Problem": "Problém",
"Profile → Personal Access Tokens on Jira 8.14 and newer; a password where basic sign-in is allowed.": "Profil → Personal Access Tokens v Jira 8.14 a novější; heslo tam, kde je povolené základní přihlášení.",
"Project": "Projekt",
"Public": "Veřejné",
"Put in - click one": "Vložit – klikněte",
"Quiet hours": "Klidové hodiny",
"Quiet hours now": "Teď klidové hodiny",
"RADIUS in trouble": "RADIUS má potíže",
"RADIUS not answering": "RADIUS neodpovídá",
"Raise a test ticket": "Založit testovací tiket",
"Raise it": "Založit",
"Raised": "Založeno",
"Raised on behalf of": "Založit jménem",
"Renewal failed": "Obnovení selhalo",
"Renews itself": "Obnovuje se sám",
"Request type": "Typ požadavku",
"Resolution": "Řešení",
"Result": "Výsledek",
"Routing": "Směrování",
"Run a turn now": "Spustit běh hned",
"Save the settings first": "Nejdřív uložte nastavení",
"Security": "Zabezpečení",
"See Settings → High security and SELinux.": "Viz Nastavení → Vysoké zabezpečení a SELinux.",
"See Settings → Time.": "Viz Nastavení → Čas.",
"See Settings → Upgrades and maintenance, and System updates.": "Viz Nastavení → Upgrady a údržba a Aktualizace systému.",
"See the log of the node and Settings → RADIUS.": "Viz log uzlu a Nastavení → RADIUS.",
"Serial": "Sériové číslo",
"Server / on premises": "Server / u vás",
"Service desk": "Service desk",
"Service desk request": "Požadavek service desku",
"Set the priority": "Nastavovat prioritu",
"Short": "Krátký",
"Show the fields of the request type": "Zobrazit pole typu požadavku",
"Sign-ins through this node do not pass. Check the otp service on the node (systemctl status otp), its log, and that nothing else holds the RADIUS ports: Settings → RADIUS. The other node answers meanwhile, if there is one.": "Přihlášení přes tento uzel neprojdou. Zkontrolujte službu otp na uzlu (systemctl status otp), její log a že porty RADIUS nedrží nic jiného: Nastavení → RADIUS. Mezitím odpovídá druhý uzel, je-li.",
"Signing in": "Přihlašování",
"Since": "Od kdy",
"Since when": "Od kdy",
"Site": "Místo",
"Site tag": "Značka místa",
"Source": "Zdroj",
"Start from": "Začít z",
"State": "Stav",
"Still there.": "Stále trvá.",
"Summary": "Shrnutí",
"Switched off - no ticket is raised.": "Vypnuto – žádný tiket se nezakládá.",
"Target": "Cíl",
"Target agents": "Agenti cílů",
"Teams": "Týmy",
"Test": "Test",
"Texts": "Texty",
"The address only": "Jen adresa",
"The database": "Databáze",
"The debug lines too": "I ladicí řádky",
"The description has both, Czech first, a line between.": "Popis má oba jazyky, nejdřív češtinu, mezi nimi čára.",
"The last actions - raised, commented, closed, found, errors and, in the trial, what it would do.": "Poslední akce – založené, okomentované, uzavřené, nalezené, chyby a ve zkoušce to, co by udělal.",
"The last job": "Poslední úloha",
"The log at most (kB)": "Log nejvýše (kB)",
"The node": "Uzel",
"The one of Settings → Proxy.": "Tu z Nastavení → Proxy.",
"The other node sends": "Posílá druhý uzel",
"The problem": "Problém",
"The problem in one line": "Problém na jeden řádek",
"The problem's key": "Klíč problému",
"The problem: category, level, node, team, since, how long, site, version, key": "Problém: kategorie, úroveň, uzel, tým, od kdy, jak dlouho, místo, verze, klíč",
"The replication behind": "Replikace pozadu",
"The rule that sent it": "Pravidlo, které ho poslalo",
"The same problem back soon is the same ticket - commented, and moved back as set.": "Stejný problém, který se brzy vrátí, je stejný tiket – okomentovaný a vrácený podle nastavení.",
"The security check, high security, SELinux.": "Kontrola zabezpečení, vysoké zabezpečení, SELinux.",
"The site, without /jira or /servicedesk.": "Adresa webu, bez /jira nebo /servicedesk.",
"The steps of its last job (as many lines as set)": "Kroky jeho poslední úlohy (tolik řádků, kolik je nastaveno)",
"The summary of both": "Shrnutí u obou jazyků",
"The team it belongs to": "Tým, kterému patří",
"The trial: it says in the log what it would raise - nothing is sent to Jira.": "Zkouška: v záznamu říká, co by založil – do Jiry se nic neposílá.",
"The whole weekend": "Celý víkend",
"The words of a ticket": "Texty tiketu",
"Then": "Potom",
"They see the request and get its mails.": "Vidí požadavek a dostávají jeho maily.",
"Things to do by hand": "Věci k udělání ručně",
"This installation": "Tato instalace",
"Through the proxy": "Přes proxy",
"Ticket": "Tiket",
"Tickets open": "Otevřené tikety",
"Time and clocks": "Čas a hodiny",
"Timeout (s)": "Časový limit (s)",
"To": "Komu",
"Token": "Token",
"Transition": "Přechod",
"Transition back": "Přechod zpět",
"Trial": "Zkouška",
"Tried again": "Zkusí se znovu",
"Try the connection": "Vyzkoušet připojení",
"Unmute": "Zrušit ztlumení",
"Updates": "Aktualizace",
"User": "Uživatel",
"User and token": "Uživatel a token",
"User-Agent": "User-Agent",
"Valid until": "Platí do",
"Validation": "Validace",
"Version": "Verze",
"Version on it": "Verze na něm",
"Versions and updates": "Verze a aktualizace",
"Waits": "Čeká",
"Warnings too": "I varování",
"What each problem gets now": "Co se teď děje s kterým problémem",
"What goes with it": "Co jde s ním",
"What is sent": "Co se posílá",
"What it did": "Co udělal",
"What it said": "Co server řekl",
"What otp knows of it": "Co o tom otp ví",
"What otp knows of it: the certificate, the target, the test, the last error": "Co o něm otp ví: certifikát, cíl, test, poslední chyba",
"What otp says of it": "Co o něm otp říká",
"What otp sees wrong that is in none of the above.": "Co otp vidí špatně a nepatří do žádné z výše uvedených.",
"What to do": "Co dělat",
"What to do - a hint for its kind": "Co dělat – rada podle druhu",
"What was sent and answered, in full - for the one who digs.": "Co se poslalo a co přišlo zpět, celé – pro toho, kdo pátrá.",
"When it is over": "Když pomine",
"When something is, it is listed here with what happens to it.": "Až něco nebude, uvidíte to tady i s tím, co se s tím stane.",
"Where": "Kde",
"Where it is and how otp signs in. The token is kept sealed and never shown again.": "Kde je a jak se otp přihlašuje. Token je uložený zapečetěný a už se nikdy nezobrazí.",
"Where tickets go": "Kam tikety jdou",
"Which Jira": "Která Jira",
"While a node is in maintenance or upgraded, nothing new is raised.": "Když je uzel v údržbě nebo se aktualizuje, nic nového se nezakládá.",
"While it lasts": "Dokud trvá",
"With its context path, if it has one.": "I s kontextovou cestou, pokud ji má.",
"With the comments too": "I ke komentářům",
"Within (h)": "Během (h)",
"Within (min)": "Během (min)",
"Words in it": "Obsahuje slova",
"Words left out": "Vynechaná slova",
"a Jira issue needs the project and the issue type": "úkol v Jiře potřebuje projekt a typ úkolu",
"a comment is internal or public": "komentář je interní, nebo veřejný",
"a fault": "chyba",
"a list is expected": "čeká se seznam",
"a name or an address": "jméno nebo adresa",
"a node is in maintenance or upgraded - held": "uzel je v údržbě nebo se aktualizuje – pozdrženo",
"a project key is capital letters and digits (e.g. HD)": "klíč projektu jsou velká písmena a číslice (např. HD)",
"a project's issue": "úkol projektu",
"a ticket is a service desk request or a Jira issue": "tiket je požadavek service desku, nebo úkol v Jiře",
"a ticket is open for it": "má otevřený tiket",
"a warning": "varování",
"accountId (empty: as Jira assigns)": "accountId (prázdné: jak přidělí Jira)",
"accountId (empty: the account itself)": "accountId (prázdné: sám účet)",
"accountIds, comma between": "accountId, oddělené čárkou",
"action": "akce",
"agent": "agent",
"agents": "agentů",
"an OAuth / service account token": "token OAuth / servisního účtu",
"as set": "nastaveno",
"as written": "jak je napsáno",
"attached": "připojený",
"backups": "zálohy",
"bad": "chybný",
"both": "obojí",
"busy": "vytížení",
"certificates": "certifikáty",
"check": "kontrola",
"checked": "zkontrolováno",
"closed": "zavřený",
"closed in Jira": "uzavřeno v Jiře",
"code": "kód",
"command line": "příkazová řádka",
"connection": "spojení",
"debug": "ladění",
"deploy": "nasazovat",
"details": "podrobnosti",
"disks": "disky",
"done": "hotovo",
"due": "k obnovení",
"e-mail and API token": "e-mail a API token",
"everything that helps to put it right": "vše, co pomůže problém vyřešit",
"failed": "selhalo",
"fails": "selže",
"fault": "chyba",
"file": "soubor",
"first": "nejdřív respondér",
"for good": "natrvalo",
"forgotten": "zapomenuto",
"format": "formát",
"found": "nalezeno",
"from": "z",
"gone": "nedostupný",
"good": "v pořádku",
"headings, tables, the log as code": "nadpisy, tabulky, log jako kód",
"held": "pozdržený",
"http": "http",
"in 24 h": "za 24 h",
"in the storm ticket": "v tiketu bouře",
"input": "vstup",
"issue": "vystavení",
"issuer": "vydavatel",
"its category is switched off": "jeho kategorie je vypnutá",
"its name": "jeho název",
"its number": "jeho číslo",
"its request types": "jeho typy požadavků",
"jobs": "úlohy",
"key": "klíč",
"label": "štítek",
"last turn": "poslední běh",
"last turn - an error": "poslední běh – chyba",
"limit": "limit",
"live": "živě",
"made": "vytvořen",
"maintenance": "údržba",
"method": "metoda",
"ms": "ms",
"muted": "ztlumeno",
"name": "jméno",
"names": "jména",
"no": "ne",
"no limit": "bez omezení",
"node": "uzel",
"note": "poznámka",
"nothing": "nic",
"nothing yet": "zatím nic",
"number": "číslo",
"off": "vypnuto",
"on": "zapnuto",
"one a line, e.g. staging or lab-": "jeden na řádek, např. staging nebo lab-",
"only said": "jen říká",
"open": "otevřená",
"other": "jiné",
"otp": "otp",
"otp can raise tickets here. Nothing is wrong.": "otp sem umí zakládat tikety. Nic není špatně.",
"otp forgets which ticket this problem has - Jira is not touched. The next turn may raise a new one.": "otp zapomene, který tiket tento problém má – Jiry se to nedotkne. Další běh může založit nový.",
"otp's own certificate: Settings → Certificates and TLS (or Automatic certificates).": "Vlastní certifikát otp: Nastavení → Certifikáty a TLS (nebo Automatické certifikáty).",
"otp's own certificates": "Vlastní certifikáty otp",
"otp's version": "Verze otp",
"otp-… on each ticket: the same problem is never raised twice, even after the state was lost.": "otp-… na každém tiketu: stejný problém se nikdy nezaloží dvakrát, ani když se ztratí stav.",
"over - closing soon": "pominulo – brzy se uzavře",
"owner": "vlastník",
"path": "cesta",
"person": "osoba",
"plain": "základní",
"problem": "problém",
"problems now": "problémů teď",
"public": "veřejný",
"quiet": "mlčí",
"raised": "založeno",
"read": "načteno",
"ready": "připraven",
"replace": "nahradí",
"request": "požadavek",
"required": "povinný",
"right": "správně",
"role": "role",
"rows": "řádky",
"saved": "uloženo",
"seen": "vidět",
"sent": "odesláno",
"settings": "nastavení",
"shown": "zobrazeno",
"site.atlassian.net": "site.atlassian.net",
"size": "velikost",
"storm": "bouře",
"target": "cíl",
"team": "tým",
"team ": "tým ",
"teams": "týmů",
"test": "test",
"text": "text",
"the CA is a PEM certificate (-----BEGIN CERTIFICATE-----)": "CA je certifikát PEM (-----BEGIN CERTIFICATE-----)",
"the Jira is cloud or dc (Data Center / Server)": "Jira je cloud, nebo dc (Data Center / Server)",
"the address": "adresa",
"the address of Jira is needed first": "nejdřív je potřeba adresa Jiry",
"the categories are an object": "kategorie jsou objekt",
"the connection is not set": "připojení není nastavené",
"the format is plain or wiki (Jira wiki markup)": "podoba je plain, nebo wiki (Jira wiki markup)",
"the language is cs, en, both or empty (the alerts' own)": "jazyk je cs, en, both nebo prázdný (jazyk upozornění)",
"the level is bad or warn": "úroveň je bad, nebo warn",
"the limit of new tickets is reached - it waits": "limit nových tiketů je vyčerpaný – čeká",
"the muted problems are an object {key: until}": "ztlumené problémy jsou objekt {klíč: do}",
"the other fields are too long": "další pole jsou příliš dlouhá",
"the problem and the link": "problém a odkaz",
"the project and the issue type are not set": "projekt a typ úkolu nejsou nastavené",
"the projects": "projekty",
"the quiet hours - it waits": "klidové hodiny – čeká",
"the quiet hours are an object": "klidové hodiny jsou objekt",
"the routing is a list of rules": "směrování je seznam pravidel",
"the service desk and its request type are not set": "service desk a jeho typ požadavku nejsou nastavené",
"the service desks": "service desky",
"the settings are an object": "nastavení je objekt",
"the summary of both languages is first or both": "shrnutí u obou jazyků je first, nebo both",
"the timeout": "časový limit",
"the token (or the password) is needed first": "nejdřív je potřeba token (nebo heslo)",
"the token has characters it cannot have": "token obsahuje znaky, které mít nesmí",
"this hour": "tuto hodinu",
"tickets open": "otevřených tiketů",
"tickets raised": "zakládá tikety",
"trial": "zkouška",
"unmuted": "ztlumení zrušeno",
"until": "do",
"until is a time (0: for good)": "do je čas (0: natrvalo)",
"user": "uživatel",
"user and password": "uživatelem a heslem",
"username (empty: as Jira assigns)": "uživatelské jméno (prázdné: jak přidělí Jira)",
"username (empty: the account itself)": "uživatelské jméno (prázdné: sám účet)",
"usernames, comma between": "uživatelská jména, oddělená čárkou",
"version": "verze",
"violet": "fialová",
"waiting": "čeká",
"warning": "varování",
"went well": "povedlo se",
"what Jira it is": "jaká je to Jira",
"what to do first, the facts after": "nejdřív co dělat, pak fakta",
"when it is over: comment_transition, comment or nothing": "když pomine: comment_transition, comment, nebo nothing",
"which problem?": "který problém?",
"who otp signs in as": "jako kdo se otp přihlašuje",
"why": "proč",
"words": "slov",
"yes": "ano",
"{details} and {steps}: the certificate, the target or the test, the last error, the last job.": "{details} a {steps}: certifikát, cíl nebo test, poslední chyba, poslední úloha.",
"Čeština": "Čeština"
}
CS_P = [(re.compile(a), b) for a, b in [
[
"^the\\ ticket\\ of\\ (.+?)\\ was\\ used\\ already\\ \\-\\ sent\\ again\\ \\(a\\ replay\\?\\)\\Z",
"lístek {0} už byl použit – poslán znovu (opakování?)"
],
[
"^Asks\\ the\\ domain\\ controller\\ for\\ Kerberos\\ tickets:\\ (.+?)\\ and\\ (.+?)\\Z",
"Požádá řadič domény o lístky Kerbera: {0} a {1}"
],
[
"^Kerberos:\\ a\\ ticket\\ for\\ (.+?)\\ from\\ the\\ domain\\ controller\\ (.+?):(.+?)\\ \\((.+?)\\),\\ as\\ (.+?)\\Z",
"Kerberos: lístek pro {0} od řadiče domény {1}:{2} ({3}), jako {4}"
],
[
"^a\\ Jira\\ label\\ has\\ no\\ spaces:\\ \"(.+?)\"\\Z",
"štítek v Jiře nemá mezery: „{0}“"
],
[
"^a\\ test\\ ticket\\ (.+?)\\ was\\ raised\\ in\\ Jira\\ by\\ (.+?)\\Z",
"{1} založil v Jiře testovací tiket {0}"
],
[
"^a\\ ticket\\ (.+?)\\ was\\ raised\\ in\\ Jira:\\ (.+?)\\Z",
"v Jiře byl založen tiket {0}: {1}"
],
[
"^the\\ helpdesk\\ \\(Jira\\)\\ could\\ not\\ be\\ reached\\ or\\ refused:\\ (.+?)\\Z",
"helpdesk (Jira) nebyl dostupný nebo odmítl: {0}"
],
[
"^the\\ keytab's\\ realm\\ is\\ (.+?),\\ the\\ ticket's\\ (.+?):\\ Kerberos\\ realms\\ are\\ case\\-sensitive\\.\\ Make\\ the\\ keytab\\ again\\ with\\ \\-princ\\ HTTP/<name>@(.+?)\\Z",
"realm keytabu je {0}, ticketu {1}: Kerberos rozlišuje velká a malá písmena. Vytvořte keytab znovu s -princ HTTP/<jméno>@{2}"
]
]]
'''

_HELPDESK = {'m': None, 'err': ''}


def helpdesk_mod():
    if _HELPDESK['m'] is None:
        import types
        m = types.ModuleType('otp_helpdesk')
        m.__dict__['E'] = sys.modules[__name__]
        exec(compile(HELPDESK_SRC, '<otp-helpdesk>', 'exec'), m.__dict__)
        _HELPDESK['m'] = m
    return _HELPDESK['m']


def helpdesk_tick(store):
    # A turn of the helpdesk (on the node that sends the alerts): at most once a minute, in a
    # thread of its own; nothing at all while it is off. Never raises.
    try:
        raw = store.get_meta('helpdesk:config')
        if not raw or '"on": true' not in raw.replace('"on":true', '"on": true'):
            return
        helpdesk_mod().tick(store)
    except Exception as e:                              # noqa: BLE001
        log_sparing('helpdesk', 'the helpdesk (Jira): %s' % e, 'warn', every=900)
