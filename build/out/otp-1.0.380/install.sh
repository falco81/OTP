#!/usr/bin/env bash
#
# install.sh — set up otp on AlmaLinux 9 (and Rocky / RHEL 9 and 10, and,
# with less of it automatic, Debian and Ubuntu).
#
# The same shape as isemon's installer: packages, a fixed PHP (php2shell),
# the service account, the configuration, the systemd unit, log rotation,
# nginx with TLS and a php-fpm pool of otp's own, SELinux, the firewall, the
# first account, a RADIUS client for testing from this machine, and a check
# that it all works. Run it from inside the unpacked folder, as root:
#
#     sudo ./install.sh
#
# Everything it asks can be given on the command line; --help lists it.
# --dry-run prints what would happen and changes nothing. --upgrade replaces
# the program and the pages, brings PHP up to the fixed release and restarts,
# keeping the database, the configuration and the accounts. --uninstall
# removes the service and the pages and keeps everything recorded.
#
set -Eeuo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERSION="$(sed -n "s/^__version__ = '\(.*\)'.*/\1/p" "$SOURCE_DIR/otp.py" 2>/dev/null | head -n1)"
VERSION="${VERSION:-unknown}"
SERVICE_USER="otp"
WEB_GROUP="otp-web"
POOL_USER="otp-www"
LIB_DIR="/usr/local/lib/otp"
BIN_LINK="/usr/local/bin/otp"
CONFIG_DIR="/etc/otp"
CONFIG_FILE="$CONFIG_DIR/config.json"
STATE_DIR="/var/lib/otp"
LOG_DIR="/var/log/otp"
WEB_DIR="/var/www/otp"
CERT_DIR="/etc/nginx/certs"
NGINX_CONF="/etc/nginx/conf.d/otp.conf"
UPGRADE_PATH_UNIT="/etc/systemd/system/otp-upgrade.path"
UPGRADE_SERVICE_UNIT="/etc/systemd/system/otp-upgrade.service"
WEB_PATH_UNIT="/etc/systemd/system/otp-web.path"
WEB_SERVICE_UNIT="/etc/systemd/system/otp-web.service"
UNIT_FILE="/etc/systemd/system/otp.service"
LOGROTATE_FILE="/etc/logrotate.d/otp"
CONSOLE_SYSCTL="/etc/sysctl.d/80-otp-console.conf"
RCVBUF_SYSCTL="/etc/sysctl.d/90-otp.conf"
RCVBUF_MAX=16777216

DRY_RUN=""
ASSUME_YES=""
WITH_WEB="yes"
DO_UPGRADE=""
REWRITE_NGINX=""
DO_UNINSTALL=""
WITH_DB=""
NO_DB_RESTART=""
PY_FORCE=""
PY_SYSTEM=""
OTP_PY=""
DB_RESTART_AGAIN=""
PHP_UPDATE="yes"
# What this run found as root, for root-facts.json (1.0.258): the daemon cannot see it itself.
FACT_NGINX_ADD=""
# A database server of its own for otp, and its agent (1.0.289, deploy/db-server.sh): nothing of
# it runs without --db-server or --db-agent.
DB_SERVER=""
DB_AGENT=""
DB_AGENT_NEW_CODE=""
DB_AGENT_PORT="9443"
DB_AGENT_PORT_GIVEN=""
OTP_NODES=""
DBS_NAME="otp"
DBS_USER="otp"
DBS_PASSWORD=""
DBS_PASSWORD_FILE=""
DBS_PASSWORD_ARGV=""
DBS_ENGINE=""
DBS_PORT=""
FACT_NGINX_GUARD=""
FACT_SELINUX_MODULE=""
FACT_FIREWALL=""
PHP_STREAM="8.3"
USE_REMI=""

SERVER_NAME="otp.example.local"
ADMIN_ALLOW=""
PORTAL_ALLOW=""
RADIUS_FROM=""
ADMIN_USER="admin"
ADMIN_PASSWORD=""
CERT_FILE=""
KEY_FILE=""
LEGACY_ROOT=""
ISEMON_TARGET=""
ISEMON_HOSTNAME=""
SITE_NAME=""

# ---------------------------------------------------------------------------
# Saying things
# ---------------------------------------------------------------------------
if [[ -t 1 ]]; then
    C_HEAD=$'\033[1;36m'; C_OK=$'\033[32m'; C_WARN=$'\033[33m'
    C_BAD=$'\033[1;31m'; C_DIM=$'\033[2m'; C_OFF=$'\033[0m'
else
    C_HEAD=""; C_OK=""; C_WARN=""; C_BAD=""; C_DIM=""; C_OFF=""
fi
# How far an upgrade is, for the pages (1.0.299): $WEB_DIR/.upgrade.json - root's, written whole
# (a temporary file renamed over it), read by PHP straight from the disk while the daemon, nginx
# and PHP restart; nginx serves no dot name. Only while --upgrade runs; never a reason to stop.
UPG_TELL=""; UPG_PART=0; UPG_PARTS=0; UPG_WORDS=""; UPG_ID=""; UPG_FROM=""; UPG_BY=""
UPG_NODE=""; UPG_STARTED=0; UPG_DOWN=false; UPG_ENDED=""; UPG_AFTER=""
upg_clean() { printf '%s' "${1:-}" | tr -d '\000-\037\177"\\' | cut -c1-200 || true; }
upgrade_tell() {        # STATE [WORDS] [SAID]
    [[ -n "$UPG_TELL" && -z "${DRY_RUN:-}" && -d "$WEB_DIR" && ! -L "$WEB_DIR" ]] || return 0
    local st="$1" words="${2:-$UPG_WORDS}" said="${3:-}" tmp=""
    if (( UPG_PART > UPG_PARTS )); then UPG_PARTS=$UPG_PART; fi
    tmp="$(mktemp "$WEB_DIR/.upgrade.json.XXXXXX" 2>/dev/null)" || return 0
    if printf '{"state":"%s","id":"%s","version":"%s","from":"%s","by":"%s","node":"%s","part":%d,"parts":%d,"words":"%s","started":%d,"at":%d,"said":"%s","downgrade":%s}\n' \
            "$st" "$(upg_clean "$UPG_ID")" "$(upg_clean "$VERSION")" "$(upg_clean "$UPG_FROM")" \
            "$(upg_clean "$UPG_BY")" "$(upg_clean "$UPG_NODE")" "$UPG_PART" "$UPG_PARTS" \
            "$(upg_clean "$words")" "$UPG_STARTED" "$(date +%s)" "$(upg_clean "$said")" "$UPG_DOWN" \
            > "$tmp" 2>/dev/null && chmod 0644 "$tmp" 2>/dev/null && mv -f "$tmp" "$WEB_DIR/.upgrade.json" 2>/dev/null; then
        return 0
    fi
    rm -f "$tmp" 2>/dev/null || true
    return 0
}
# The end of --upgrade, said once (1.0.299): done, or failed with what runs now.
upgrade_told_end() {
    local rc="${1:-0}"
    [[ -n "$UPG_TELL" && -z "$UPG_ENDED" ]] || return 0
    UPG_ENDED=yes
    if [[ "$rc" -eq 0 ]]; then
        upgrade_tell done "otp $VERSION runs"
    else
        upgrade_tell failed "$UPG_WORDS" "install.sh --upgrade stopped (exit $rc) - ${UPG_AFTER:-look at what it said}"
    fi
    return 0
}
step()  {
    printf '\n%s==> %s%s\n' "$C_HEAD" "$1" "$C_OFF"
    if [[ -n "$UPG_TELL" ]]; then UPG_PART=$((UPG_PART + 1)); UPG_WORDS="$1"; upgrade_tell running "$1"; fi
    return 0
}
say()   { printf '    %s\n' "$1"; }
note()  { printf '    %s%s%s\n' "$C_DIM" "$1" "$C_OFF"; }
good()  { printf '    %s%s%s\n' "$C_OK" "$1" "$C_OFF"; }
warn()  { printf '    %s%s%s\n' "$C_WARN" "$1" "$C_OFF"; }
fail()  { printf '\n%sERROR: %s%s\n' "$C_BAD" "$1" "$C_OFF" >&2; exit 1; }
# Whatever stops this script says what and where - never a silent end.
# shellcheck disable=SC2154
trap 'rc=$?; printf "\n%sERROR: line %s: \"%s\" ended with %s; nothing after it was done.%s\n" "${C_BAD:-}" "$LINENO" "$BASH_COMMAND" "$rc" "${C_OFF:-}" >&2; exit "$rc"' ERR

run() {
    if [[ -n "$DRY_RUN" ]]; then
        note "[would run] $*"
        return 0
    fi
    "$@"
}

write_file() {      # write_file DEST MODE < content
    local dest="$1" mode="${2:-0644}" body
    body="$(cat)"
    if [[ -n "$DRY_RUN" ]]; then
        note "[would write] $dest (${#body} bytes, mode $mode)"
        return 0
    fi
    # Written beside it and renamed over it (1.0.94): a redirect follows a
    # link, and /etc/otp is the otp account's to change - a link put there
    # between the two steps made root write over any file it pointed to. A
    # rename replaces the name itself, whatever it was.
    # ...and written in a folder only root can enter (1.0.101): a file made
    # in /etc/otp itself could be swapped for a link by the otp account
    # between mktemp and the redirect. The folder is made beside the target
    # folder, so the rename stays on one file system.
    local dir tmpd
    dir="$(dirname -- "$dest")"
    # Made only when missing (1.0.103): install -d also set the mode of one
    # that was there - /etc/otp lost the otp group's write on every upgrade.
    [[ -d "$dir" ]] || install -d -m 0755 "$dir" 2>/dev/null || true
    tmpd="$(mktemp -d "$(dirname -- "$dir")/.otp-write.XXXXXX")" || fail "cannot write beside $dir"
    chmod 0700 "$tmpd"
    printf '%s\n' "$body" > "$tmpd/f"
    chmod "$mode" "$tmpd/f"
    mv -fT -- "$tmpd/f" "$dest"
    rmdir -- "$tmpd" 2>/dev/null || true
}

# A folder inside one the otp account owns (1.0.44): made and set by the otp
# account itself, never by root through a path otp could swap for a link -
# install -d as root follows a link and would hand its target to otp.
# The copies of nginx's file, out of conf.d where they piled up (1.0.47).
NGINX_BAK_DIR=/etc/nginx/otp-backups
nginx_backups_tidy() {
    [[ -n "$DRY_RUN" ]] && return 0
    mkdir -p "$NGINX_BAK_DIR"
    chmod 0750 "$NGINX_BAK_DIR"
    local f
    for f in /etc/nginx/conf.d/otp.conf.before-* /etc/nginx/conf.d/opt.conf.before-*; do
        [[ -f "$f" ]] && mv -f "$f" "$NGINX_BAK_DIR/"
    done
    # The last ten kept.
    ls -1t "$NGINX_BAK_DIR"/ 2>/dev/null | tail -n +11 | while read -r f; do
        rm -f "$NGINX_BAK_DIR/$f"
    done
    return 0
}

otp_subdir() {
    local d="$1"
    [[ -L "$d" ]] && fail "$d is a symbolic link, which it never should be here; look at it before running this again"
    if [[ -n "$DRY_RUN" ]]; then echo "  would make $d as $SERVICE_USER"; return 0; fi
    if [[ ! -e "$d" ]]; then
        runuser -u "$SERVICE_USER" -- mkdir -m 0750 "$d" \
            || fail "$d could not be made as $SERVICE_USER"
    elif [[ "$(stat -c %U "$d")" != "$SERVICE_USER" ]]; then
        chown -h "$SERVICE_USER:$SERVICE_USER" "$d"      # -h: a link is never followed
    fi
    runuser -u "$SERVICE_USER" -- chmod 0750 "$d" 2>/dev/null || true
}

not_a_link() {
    local one
    for one in "$@"; do
        [[ -L "$one" ]] && fail "$one is a symbolic link, which it never should be here; look at it before running this again"
    done
    return 0
}

cidr_list_ok() {
    python3 - "$1" <<'PY'
import ipaddress, sys
bad = []
for one in sys.argv[1].split(','):
    one = one.strip()
    if not one:
        continue
    try:
        ipaddress.ip_network(one, strict=False)
    except ValueError:
        bad.append(one)
if bad:
    sys.stderr.write('not an address or a network: %s\n' % ', '.join(bad))
    sys.exit(1)
PY
}

ask() {          # ask VAR "prompt" "default"
    local var="$1" prompt="$2" default="${3:-}" answer
    if [[ -n "$ASSUME_YES" ]]; then
        printf -v "$var" '%s' "${!var:-$default}"
        return
    fi
    if [[ -n "${!var:-}" ]]; then default="${!var}"; fi
    if [[ -n "$default" ]]; then
        read -r -p "    $prompt [$default]: " answer
    else
        read -r -p "    $prompt: " answer
    fi
    printf -v "$var" '%s' "${answer:-$default}"
}

ask_secret() {
    local var="$1" prompt="$2" answer again
    [[ -n "$ASSUME_YES" ]] && return
    while true; do
        read -r -s -p "    $prompt: " answer; echo
        [[ -z "$answer" ]] && { printf -v "$var" '%s' ''; return; }
        if (( ${#answer} < 8 )); then
            warn "that is shorter than eight characters"
            continue
        fi
        read -r -s -p "    and again: " again; echo
        [[ "$answer" == "$again" ]] && { printf -v "$var" '%s' "$answer"; return; }
        warn "those two are not the same"
    done
}

confirm() {      # confirm "question" [default y|n]
    local default="${2:-y}" answer
    [[ -n "$ASSUME_YES" ]] && [[ "$default" == "y" ]] && return 0
    [[ -n "$ASSUME_YES" ]] && return 1
    read -r -p "    $1 [$( [[ $default == y ]] && echo Y/n || echo y/N )] " answer
    answer="${answer:-$default}"
    [[ "$answer" =~ ^[Yy] ]]
}

usage() {
    cat <<EOF
otp installer $VERSION — a one-time password server (RADIUS, TOTP, enrolment, AD)

Usage: sudo ./install.sh [options]

  --server-name HOST        the pages' hostname (default $SERVER_NAME)
  --admin-allow CIDR[,..]   who may reach the administration pages (nginx allow)
  --portal-allow CIDR[,..]  who may reach the enrolment pages (nginx allow)
                            (both default to the RFC 1918 networks)
  --radius-from CIDR[,..]   who may send RADIUS (UDP 1812/1813) through firewalld:
                            the VPN concentrators. Without it, anybody may - and
                            otp answers only its clients either way
  --admin-user NAME         the first account of the administration pages (admin)
  --admin-password -        its password, read from the terminal or standard input
                            (or OTP_ADMIN_PASSWORD; otherwise one is made and printed)
  --cert FILE --key FILE    the TLS certificate and key for nginx
  --import-legacy ROOT      bring an old totpcgi + FreeRADIUS server over: its
                            clients, realms, directory, groups, settings and every
                            token. ROOT holds its etc/raddb and etc/totpcgi
                            (the unpacked otp.zip of the old server)
  --isemon HOST[:PORT][/tcp] send the logs to isemon's syslog receiver
  --isemon-hostname NAME    the host name isemon files them under (default: otp)
  --site-name NAME          what to call this installation on the pages
  --with-db ENGINE          the Python driver for mariadb, postgres or both
                            (the file on this machine needs none)

  PHP (php2shell, CVE-2026-109618 / CVE-2026-109619 - fixed 21 October 2026):
  --php-stream X.Y          the AppStream module stream to put PHP on (default 8.3,
                            fixed in 8.3.36; 8.2 is fixed in 8.2.35)
  --remi                    take PHP 8.4 from Remi's repository instead
                            (offered by itself when AppStream has no fixed build)
  --no-php-update           leave PHP exactly as it is (it is still checked);
                            a PHP already installed and fixed is left as it is anyway

  --no-web                  the daemon only: no pages, no nginx, no PHP
  --python PATH             run otp on this Python (3.8 or newer) rather than the
                            newest one found or installed (3.13, 3.12, 3.11)
  --system-python           run otp on the system's own python3, as before 1.0.97
  --no-db-restart           the pages may not restart a PostgreSQL on this machine
                            (remembered for every later upgrade)
  --db-restart              they may again, after --no-db-restart
                            after tuning it (they show the command instead)
  --upgrade                 replace the program and the pages, bring PHP up to the
                            fixed release, restart; keep everything else
  --rewrite-nginx           write the nginx file afresh even where one is there
                            (it is otherwise kept, and only brought up to date)
  --uninstall               remove the service and the pages; keep the database
                            (with --yes it still asks: removing is never a default)
  --dry-run                 print what would happen and change nothing
  --yes                     never ask; take the defaults
  --help                    this

  A database server of its own for otp (docs/external-database.md) - run on THAT
  server, never on the otp node; nothing of otp itself is installed:
  --db-server ENGINE        postgres: PostgreSQL 16 (EL: postgresql:16 module or PGDG;
                            Debian/Ubuntu: PGDG), initialised, started, listening, wal_level
                            logical, the database and the account for otp;
                            mariadb: the distribution's MariaDB, secured, the same
                            ...and otp-db-agent, the firewall for the otp nodes, a join code
  --db-agent                otp-db-agent alone, for a database server installed already
                            (run again: upgraded, its nodes stay joined)
  --db-agent-port N         the agent's port (9443)
  --new-code                a join code printed even though the agent was installed already
                            (only a new install prints one by itself - an upgrade does not)
  --otp-node ADDRESS        an otp node using this server (again for each one): let into
                            pg_hba.conf / the accounts and the firewall
  --db-name NAME --db-user NAME   otp's database and account (otp, otp)
  --db-password-file FILE   the account's password, the first line of FILE (made up and shown
                            once without it; --db-password PASS works too, but every account
                            on the machine sees a command line)
  --db-server/--db-agent --uninstall   the agent taken away; the database stays
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --server-name)     SERVER_NAME="$2"; shift 2;;
        --admin-allow)     ADMIN_ALLOW="$2"; shift 2;;
        --portal-allow)    PORTAL_ALLOW="$2"; shift 2;;
        --radius-from)     RADIUS_FROM="$2"; shift 2;;
        --admin-user)      ADMIN_USER="$2"; shift 2;;
        --admin-password)  ADMIN_PASSWORD="$2"; shift 2;;
        --cert)            CERT_FILE="$2"; shift 2;;
        --key)             KEY_FILE="$2"; shift 2;;
        --import-legacy)   LEGACY_ROOT="$2"; shift 2;;
        --isemon)          ISEMON_TARGET="$2"; shift 2;;
        --isemon-hostname) ISEMON_HOSTNAME="$2"; shift 2;;
        --site-name)       SITE_NAME="$2"; shift 2;;
        --with-db)         WITH_DB="$2"
                           case "$WITH_DB" in mariadb|mysql|postgres|postgresql|both) ;;
                               *) fail "--with-db takes mariadb, postgres or both";; esac
                           shift 2;;
        --php-stream)      PHP_STREAM="$2"; shift 2;;
        --remi)            USE_REMI="yes"; shift;;
        --no-php-update)   PHP_UPDATE=""; shift;;
        --no-web)          WITH_WEB=""; shift;;
        --no-db-restart)   NO_DB_RESTART="yes"; shift;;
        --python)          PY_FORCE="$2"; shift 2;;
        --system-python)   PY_SYSTEM="yes"; shift;;
        --db-restart)      DB_RESTART_AGAIN="yes"; shift;;
        --upgrade)         DO_UPGRADE="yes"; shift;;
        --rewrite-nginx)   REWRITE_NGINX="yes"; shift;;
        --uninstall)       DO_UNINSTALL="yes"; shift;;
        --dry-run)         DRY_RUN="yes"; shift;;
        --db-server)       DB_SERVER="${2:-}"; shift 2;;
        --db-agent)        DB_AGENT="yes"; shift;;
        --new-code)        DB_AGENT_NEW_CODE="yes"; shift;;
        --db-agent-port)   DB_AGENT_PORT="${2:-}"; DB_AGENT_PORT_GIVEN="yes"; shift 2;;
        --otp-node)        OTP_NODES="${OTP_NODES:+$OTP_NODES }${2:-}"; shift 2;;
        --db-name)         DBS_NAME="${2:-}"; shift 2;;
        --db-user)         DBS_USER="${2:-}"; shift 2;;
        --db-password)     DBS_PASSWORD="${2:-}"; DBS_PASSWORD_ARGV="yes"; shift 2;;
        --db-password-file) DBS_PASSWORD_FILE="${2:-}"; shift 2;;
        --db-engine)       DBS_ENGINE="${2:-}"; shift 2;;
        -y|--yes)          ASSUME_YES="yes"; shift;;
        -h|--help)         usage; exit 0;;
        *) fail "I do not know the option $1 — try --help";;
    esac
done
# The first account's password not on the command line (1.0.249): `ps`, the shell's history and
# process accounting keep it. "-" reads it from the terminal or standard input, or from
# OTP_ADMIN_PASSWORD; a value given there still works, said.
if [[ "$ADMIN_PASSWORD" == "-" ]]; then
    ADMIN_PASSWORD=""
    if [[ -t 0 ]]; then
        IFS= read -r -s -p "The password of the first account: " ADMIN_PASSWORD; echo
        IFS= read -r -s -p "Again: " _again; echo
        [[ "$_again" == "$ADMIN_PASSWORD" ]] || fail "--admin-password -: the two were not the same"
        unset _again
    else
        IFS= read -r ADMIN_PASSWORD || true
    fi
    [[ -n "$ADMIN_PASSWORD" ]] || fail "--admin-password -: no password was read"
elif [[ -n "$ADMIN_PASSWORD" ]]; then
    warn "--admin-password: the password is on the command line (ps, the shell's history) -"
    warn "  next time give --admin-password - (read from the terminal) or OTP_ADMIN_PASSWORD"
elif [[ -n "${OTP_ADMIN_PASSWORD:-}" ]]; then
    ADMIN_PASSWORD="$OTP_ADMIN_PASSWORD"
fi
unset OTP_ADMIN_PASSWORD
# Checked on every path (1.0.61), the upgrade's too: --admin-allow all went
# through there and opened the administration pages to everybody.
for v in ADMIN_ALLOW PORTAL_ALLOW RADIUS_FROM; do
    [[ -n "${!v}" ]] && { cidr_list_ok "${!v}" || fail "$v takes addresses and networks, comma separated"; }
done

# The database server's own options (1.0.289): the password from a file, never asked on a
# command line; --new-code only there.
if [[ -n "$DBS_PASSWORD_FILE" ]]; then
    [[ -f "$DBS_PASSWORD_FILE" && -r "$DBS_PASSWORD_FILE" ]] || fail "--db-password-file: $DBS_PASSWORD_FILE cannot be read"
    IFS= read -r DBS_PASSWORD < "$DBS_PASSWORD_FILE" || true
    [[ -n "$DBS_PASSWORD" ]] || fail "--db-password-file: $DBS_PASSWORD_FILE has no password on its first line"
elif [[ -n "${DBS_PASSWORD_ARGV:-}" ]]; then
    warn "--db-password is on the command line, where every account on this machine sees it: --db-password-file FILE is better"
fi
if [[ -n "$DB_AGENT_NEW_CODE" && -z "$DB_SERVER" && -z "$DB_AGENT" ]]; then
    fail "--new-code is for the database server: install.sh --db-agent --new-code there (or python3 -I /usr/local/lib/otp-db-agent/otp_db_agent.py --new-code)"
fi
if [[ -z "$DB_SERVER" && -z "$DB_AGENT" ]] && [[ -n "$OTP_NODES$DBS_PASSWORD_FILE$DBS_PASSWORD_ARGV$DBS_ENGINE$DB_AGENT_PORT_GIVEN" ]]; then
    fail "--otp-node, --db-password(-file), --db-engine and --db-agent-port are for the database server: with --db-server or --db-agent"
fi

[[ $EUID -eq 0 ]] || fail "run this as root: sudo ./install.sh"
[[ -f "$SOURCE_DIR/otp.py" ]] || fail "otp.py is not beside this script; run it from inside the unpacked folder"

OS_PRETTY="$( . /etc/os-release 2>/dev/null; printf '%s' "${PRETTY_NAME:-}" )"
OS_MAJOR="$( . /etc/os-release 2>/dev/null; v="${VERSION_ID:-}"; printf '%s' "${v%%.*}" )"   # none on Debian testing (1.0.146)
case "$( . /etc/os-release 2>/dev/null; printf '%s%s' "${ID:-}" "${ID_LIKE:-}" )" in
    *rhel*|*fedora*|*centos*|*almalinux*|*rocky*) PKG="dnf";;
    *debian*|*ubuntu*) PKG="apt";;
    *) PKG="";;
esac

if [[ -n "$DB_SERVER" || -n "$DB_AGENT" ]]; then
    # A database server of its own and its agent (1.0.289): this, and nothing else of otp.
    # shellcheck source=deploy/db-server.sh
    . "$SOURCE_DIR/deploy/db-server.sh"
    db_server_main
    exit 0
fi

# ---------------------------------------------------------------------------
# Taking it away
# ---------------------------------------------------------------------------
php_fpm_units() {
    local found="" unit listed
    systemctl cat php-fpm.service >/dev/null 2>&1 && found="php-fpm"
    listed="$(systemctl list-unit-files --no-legend 'php*-fpm.service' 2>/dev/null || true)"
    while read -r unit _rest; do
        unit="${unit%.service}"
        [[ -n "$unit" && "$unit" != "php-fpm" && "$unit" =~ ^php[0-9.]*-fpm$ ]] && found="$found $unit"
    done <<< "$listed"
    echo "$found"
}

if [[ -n "$DO_UNINSTALL" ]]; then
    step "Removing otp $VERSION"
    say "The database, the key of the tokens, the configuration and the accounts are kept:"
    say "  $STATE_DIR  and  $CONFIG_DIR"
    # Asked even with --yes, as --help says (1.0.146): it said nothing and
    # changed nothing, and exited 0.
    if [[ -n "$ASSUME_YES" && ! -t 0 ]]; then
        fail "removing is never a default: run --uninstall on a terminal, it asks"
    fi
    ASSUME_YES="" confirm "Go ahead?" n || { say "Nothing was changed."; exit 0; }
    # A database agent this node joined stays joined (1.0.289), as $STATE_DIR is kept: otp
    # installed again goes on with it. A node going away for good leaves it first with
    # otp --db-agent-leave --yes, or is taken away on the database server:
    # otp_db_agent.py --forget NODE.
    if [[ -f "$STATE_DIR/db-agent/agent.json" ]]; then
        say "This node stays joined to its database agent (kept in $STATE_DIR/db-agent). Going away"
        say "for good: otp --db-agent-leave --yes before this, or otp_db_agent.py --forget NODE"
        say "on the database server."
    fi
    # An upgrade going on is not cut off under its own feet (1.0.44) - looked
    # at before anything is stopped or taken away (1.0.146).
    if [[ -z "$DRY_RUN" ]] && systemctl is-active --quiet otp-upgrade.service 2>/dev/null; then
        fail "an upgrade from the pages is running (otp-upgrade.service); wait for it, then again"
    fi
    run systemctl disable --now otp.service 2>/dev/null || true
    run systemctl disable --now otp-upgrade.path 2>/dev/null || true
    run systemctl disable --now otp-web.path 2>/dev/null || true
    # keepalived only where the file is otp's own (the web address).
    if head -1 /etc/keepalived/keepalived.conf 2>/dev/null | grep -q '^# written by otp'; then
        run systemctl disable --now keepalived 2>/dev/null || true
        run rm -f /etc/keepalived/keepalived.conf
        say "keepalived stopped: its file was otp's (the web address)"
    fi
    [[ -e /etc/nginx/conf.d/otp_vip.conf ]] && run rm -f /etc/nginx/conf.d/otp_vip.conf
    [[ -e /etc/nginx/conf.d/otp_lbport.conf ]] && run rm -f /etc/nginx/conf.d/otp_lbport.conf
    # The certificate's own server and its authorities (1.0.278): left, they named nginx's zones of
    # otp.conf, gone - nginx did not start again at all.
    [[ -e /etc/nginx/conf.d/otp_certlogin.conf ]] && run rm -f /etc/nginx/conf.d/otp_certlogin.conf
    [[ -e /etc/nginx/certs/otp-certlogin-ca.pem ]] && run rm -f /etc/nginx/certs/otp-certlogin-ca.pem
    [[ -e /usr/libexec/keepalived/otp-vip-check ]] && run rm -f /usr/libexec/keepalived/otp-vip-check
    for one in "$UNIT_FILE" "$LOGROTATE_FILE" "$CONSOLE_SYSCTL" "$RCVBUF_SYSCTL" "$NGINX_CONF" "$BIN_LINK" \
               "$UPGRADE_PATH_UNIT" "$UPGRADE_SERVICE_UNIT" "$WEB_PATH_UNIT" "$WEB_SERVICE_UNIT" \
               /etc/polkit-1/rules.d/49-otp-database.rules "$CONFIG_DIR/may-restart-database" \
               /etc/php-fpm.d/otp.conf /etc/php/*/fpm/pool.d/otp.conf /etc/profile.d/zz-otp-console.sh /etc/otp-console-login; do
        [[ -e "$one" ]] && run rm -f "$one"
    done
    # sshd's PAM no longer asking an otp that is gone (1.0.206): every password
    # and code over SSH was refused after it - keys alone went on working.
    if [[ -f "$SOURCE_DIR/deploy/otp_web.py" ]]; then
        run python3 -I "$SOURCE_DIR/deploy/otp_web.py" --pam-off || warn "sshd's PAM could not be put back: take otp's block out of /etc/pam.d/sshd by hand"
    fi
    # otp's SELinux module (1.0.233): only labels, gone with it. The mode SELinux is in, its
    # booleans and the ports labelled are the machine's, left as they are.
    if command -v semodule >/dev/null 2>&1 && semodule -l 2>/dev/null | awk '$1=="otp_server"{f=1} END{exit !f}'; then
        run semodule -r otp_server 2>/dev/null || warn "SELinux: semodule -r otp_server did not go"
    fi
    # otp's local rules too (1.0.300): put in from Settings → High security → SELinux.
    if command -v semodule >/dev/null 2>&1 && semodule -l 2>/dev/null | awk '$1=="otp_local"{f=1} END{exit !f}'; then
        run semodule -r otp_local 2>/dev/null || warn "SELinux: semodule -r otp_local did not go"
    fi
    [[ -d "$LIB_DIR" ]] && run rm -rf "$LIB_DIR"
    [[ -d "$WEB_DIR" ]] && run rm -rf "$WEB_DIR"
    run systemctl daemon-reload
    for unit in $(php_fpm_units); do run systemctl restart "$unit" || true; done
    if command -v nginx >/dev/null; then
        if nginx -t >/dev/null 2>&1; then
            run systemctl reload nginx 2>/dev/null || true
        else
            say "nginx does not read its configuration any more - nginx -t says why; otp's files are gone"
        fi
    fi
    good "Gone. $STATE_DIR and $CONFIG_DIR were left alone."
    say "To remove the rest:  rm -rf $STATE_DIR $CONFIG_DIR $LOG_DIR; userdel $SERVICE_USER; userdel $POOL_USER; groupdel $WEB_GROUP"
    # What it opened and made beside it, said rather than guessed at (1.0.44).
    [[ -e /etc/nginx/certs/otp.pem ]] && say "  its certificate:  rm -f /etc/nginx/certs/otp.pem /etc/nginx/certs/otp.key"
    if command -v firewall-cmd >/dev/null 2>&1; then
        say "  the firewall openings for RADIUS:  firewall-cmd --permanent --remove-port=1812/udp --remove-port=1813/udp; firewall-cmd --reload"
        say "  (and any rich rules for 1812/1813:  firewall-cmd --list-rich-rules)"
    fi
    exit 0
fi

# ---------------------------------------------------------------------------
# PHP, fixed against php2shell
# ---------------------------------------------------------------------------
# On 21 October 2026 PHP fixed two remote code execution flaws reached through
# how PHP takes a request apart before any page runs (CVE-2026-109618,
# CVE-2026-109619). Fixed upstream: 8.2.35, 8.3.36, 8.4.27, 8.5.12. The
# distributions rebuilt their streams the same day - AlmaLinux 9's php:8.3 is
# 8.3.36 and php:8.2 is 8.2.35; its default 8.0 has the fix backported and
# keeps its number - so the version alone does not always say it, and the
# package's changelog is read as well.
#
# What this does: puts PHP on the stream asked for (8.3 unless told), brings
# every PHP package up to the newest build, and checks the result by the
# version and by the CVE in the changelog. Where AppStream has no fixed build
# it offers Remi's PHP 8.4 (fixed in 8.4.27). Either way the guard goes on:
# upload progress off for every PHP on the machine, otp's own pool taking no
# request body apart, and nginx refusing every multipart body.

php_fpm_bin() {         # the php-fpm that serves the pages: the newest one installed
    local b
    b="$(command -v php-fpm 2>/dev/null || true)"
    [[ -z "$b" && -x /usr/sbin/php-fpm ]] && b=/usr/sbin/php-fpm
    if [[ -z "$b" ]]; then
        b="$(ls -1 /usr/sbin/php-fpm[0-9]* 2>/dev/null | sort -V | tail -n 1 || true)"
    fi
    echo "$b"
}

php_fpm_version() {     # its version, 8.3.36 - from php-fpm itself, not from the
    local b v           # command-line php, which may be another one or missing (1.0.36)
    b="$(php_fpm_bin)"
    [[ -n "$b" ]] || { echo ""; return; }
    v="$("$b" -v 2>/dev/null | head -n 1 | awk '{print $2}')"
    echo "${v%%[-+~]*}"
}

ver_ge() { [[ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n 1)" == "$2" ]]; }

php_fixed() {           # is the PHP that php-fpm runs fixed? 0 yes, 1 no
    local v b f log
    v="$(php_fpm_version)"
    [[ -n "$v" ]] || return 1
    b="$(echo "$v" | cut -d. -f1,2)"
    case "$b" in
        8.2) f=8.2.35 ;; 8.3) f=8.3.36 ;; 8.4) f=8.4.27 ;; 8.5) f=8.5.12 ;;
        *) if ver_ge "$b" 8.6; then return 0; fi; f="" ;;
    esac
    [[ -n "$f" ]] && ver_ge "$v" "$f" && return 0
    # A backport keeps the old number: the changelog says it instead. Read
    # whole first and searched after (1.0.36): `rpm | grep -q` under
    # pipefail failed when grep found it early and rpm died on the pipe.
    if [[ "$PKG" == "dnf" ]]; then
        log="$(rpm -q --changelog php-fpm php-common 2>/dev/null || true)"
        grep -q 'CVE-2026-109618' <<< "$log" && return 0
    elif [[ "$PKG" == "apt" ]]; then
        for log in /usr/share/doc/php*-fpm/changelog.Debian.gz /usr/share/doc/php*-common/changelog.Debian.gz; do
            [[ -f "$log" ]] || continue
            grep -q 'CVE-2026-109618' <<< "$(zcat "$log" 2>/dev/null || true)" && return 0
        done
    fi
    return 1
}

php_says() {
    local v
    v="$(php_fpm_version)"; v="${v:-?}"
    if php_fixed; then
        good "PHP $v has the php2shell fix (CVE-2026-109618, CVE-2026-109619)"
    else
        warn "PHP $v does NOT have the php2shell fix (CVE-2026-109618, CVE-2026-109619)"
    fi
}

php_guard() {           # the second layer, for every PHP on the machine
    local dir
    for dir in /etc/php.d /etc/php/*/fpm/conf.d /etc/php/*/cli/conf.d; do
        [[ -d "$dir" ]] || continue
        if [[ -f "$dir/99-php2shell.ini" ]] && grep -q 'upload_progress.enabled *= *0' "$dir/99-php2shell.ini"; then
            continue
        fi
        run install -m 0644 "$SOURCE_DIR/deploy/99-php2shell.ini" "$dir/99-php2shell.ini"
        PHP_RELOAD=yes
        good "$dir/99-php2shell.ini - session upload progress off, sessions strict"
    done
}

remi_php() {
    [[ "$PKG" == "dnf" ]] || { warn "Remi's repository is for the RHEL family only"; return 1; }
    local major="${OS_MAJOR:-9}"
    say "Remi's repository (rpms.remirepo.net), PHP 8.4"
    if ! rpm -q remi-release >/dev/null 2>&1; then
        run dnf install -y "https://rpms.remirepo.net/enterprise/remi-release-${major}.rpm" \
            || { warn "remi-release could not be installed (is rpms.remirepo.net reachable?)"; return 1; }
    fi
    if dnf module list php 2>/dev/null | grep -q 'remi-8.4'; then
        run dnf module reset -y php
        run dnf module enable -y php:remi-8.4
    else
        run dnf config-manager --set-enabled remi-modular 2>/dev/null || true
        run dnf module reset -y php || true
        run dnf module enable -y php:remi-8.4 || { warn "php:remi-8.4 could not be enabled"; return 1; }
    fi
    run dnf distro-sync -y 'php*'
    run dnf install -y php-fpm php-cli php-common
}

ensure_php() {
    step "PHP, and php2shell"
    if [[ -z "$PHP_UPDATE" ]]; then
        note "--no-php-update: PHP is left as it is"
        php_says
        php_guard
        return 0
    fi
    # PHP that is there and fixed is left exactly as it is (1.0.26): no
    # install, no stream switched, no restart. Updating it further is the
    # system's own business - dnf/apt upgrade - and any newer build or
    # stream is welcome; nothing here pins a version.
    local had_php=""
    if command -v php-fpm >/dev/null 2>&1 || ls /usr/sbin/php-fpm* >/dev/null 2>&1; then had_php=yes; fi
    if [[ -n "$had_php" && -z "$USE_REMI" ]] && php_fixed; then
        note "PHP is installed and fixed: left as it is (updates come with dnf/apt upgrade)"
        php_says
        php_guard
        return 0
    fi
    if [[ "$PKG" == "dnf" ]]; then
        if [[ -n "$USE_REMI" ]]; then
            remi_php || true
        elif [[ -n "$had_php" ]]; then
            # There, but not fixed: only the packages already installed are
            # brought up to date, on whatever stream they are on.
            say "PHP is installed but not fixed: updating the packages that are there"
            run dnf upgrade -y --refresh 'php*' || true
        else
            # Not there at all. A stream is chosen only where none is enabled
            # yet - an enabled one, older or newer, is never switched. On 10
            # PHP is one stream already. dnf exits 1 for "no enabled stream"
            # on a machine that never had PHP, so its output is taken first
            # and read afterwards (set -e, pipefail).
            local streams now
            streams="$(dnf -q module list php 2>/dev/null || true)"
            now="$(dnf -q module list --enabled php 2>/dev/null || true)"
            now="$(awk '/^php /{print $2; exit}' <<< "$now")"
            if [[ -z "$now" ]] && grep -qE "^php +${PHP_STREAM//./\\.}( |$)" <<< "$streams"; then
                say "PHP comes from the stream php:$PHP_STREAM"
                run dnf module enable -y "php:$PHP_STREAM"
            elif [[ -n "$now" ]]; then
                note "the PHP stream php:$now is enabled already: it is kept"
            fi
            run dnf install -y php-fpm php-cli php-common
        fi
    elif [[ "$PKG" == "apt" ]]; then
        if [[ -n "$had_php" ]]; then
            say "PHP is installed but not fixed: updating the packages that are there"
            run apt-get update
            local have
            have="$(dpkg-query -W -f='${Package} ${Status}\n' 'php*' 2>/dev/null | awk '/ installed$/{print $1}' | tr '\n' ' ' || true)"
            [[ -n "$have" ]] && { run apt-get install -y --only-upgrade $have || true; }
        else
            run apt-get update
            run apt-get install -y php-fpm php-cli
        fi
    else
        warn "this distribution is not one this knows: install php-fpm yourself, fixed against php2shell"
    fi
    [[ -n "$DRY_RUN" ]] && { php_guard; return 0; }
    if ! php_fixed && [[ "$PKG" == "dnf" && -z "$USE_REMI" ]]; then
        warn "the PHP AppStream has here is not fixed yet: $(php_fpm_version)"
        # Never on its own in an upgrade (1.0.44): it moves every PHP site on
        # the machine to 8.4. Asked of a person, or --remi.
        if [[ -n "$DO_UPGRADE" || -n "${OTP_UPGRADE_FROM_PAGES:-}" ]]; then
            note "Remi's PHP 8.4 is not taken during an upgrade by itself: ./install.sh --upgrade --remi"
        elif confirm "Take PHP 8.4 from Remi's repository instead (fixed in 8.4.27)?" y; then
            remi_php || true
        fi
    fi
    php_says
    # PHP 8 at least (1.0.94): the pages' relay is written for it, and on a
    # 7.4 every page was a 500 after an install that said it went well.
    local pv
    pv="$(php_fpm_version)"
    if [[ -n "$pv" && -z "$DRY_RUN" ]] && ! ver_ge "$pv" 8.0; then
        fail "php-fpm here is $pv: otp's pages need PHP 8.0 or newer (on Debian 11 / Ubuntu 20.04 add a PHP 8 repository first, or install with --no-web)"
    fi
    if ! php_fixed; then
        warn "Until it is fixed: dnf upgrade --refresh 'php*' (or apt upgrade) as soon as the"
        warn "fixed build is out, and ./install.sh --upgrade. otp's pages are guarded meanwhile:"
        warn "its pool takes no request body apart, upload progress is off everywhere, and nginx"
        warn "refuses every multipart body."
    fi
    php_guard
    # The new build only counts once php-fpm runs it.
    local unit
    for unit in $(php_fpm_units); do
        run systemctl enable "$unit" >/dev/null 2>&1 || true
        run systemctl restart "$unit" || warn "$unit would not restart"
    done
    if grep -lE ' /(usr|lib|otp).*\(deleted\)$' /proc/[0-9]*/maps 2>/dev/null | grep -q .; then
        note "some processes still run files an update replaced; they pick the new ones up when restarted"
    fi
}

# ---------------------------------------------------------------------------
# The pages: the pool, nginx, the certificate
# ---------------------------------------------------------------------------
allow_lines() {         # allow_lines "a,b" -> nginx allow lines, or the defaults
    local list="$1" out="" one
    if [[ -z "$list" ]]; then
        printf '        allow 192.168.0.0/16;\n        allow 172.16.0.0/12;\n        allow 10.0.0.0/8;'
        return
    fi
    IFS=',' read -r -a cidrs <<< "$list"
    for one in "${cidrs[@]}"; do
        one="$(echo "$one" | xargs)"
        [[ -n "$one" ]] && out+="        allow $one;"$'\n'
    done
    printf '%s' "${out%$'\n'}"
}

php_pool_dir() {
    if [[ -d /etc/php-fpm.d ]]; then echo /etc/php-fpm.d; return; fi
    # The pool folder of the php-fpm that is installed (1.0.36): the first
    # folder by name was a 7.4 left behind by a removed package, whose pool
    # nobody ran, and nginx answered 502.
    local b v d
    b="$(php_fpm_bin)"
    v="${b##*/php-fpm}"
    if [[ -n "$v" && -d "/etc/php/$v/fpm/pool.d" ]]; then echo "/etc/php/$v/fpm/pool.d"; return; fi
    for d in $(ls -1d /etc/php/*/fpm/pool.d 2>/dev/null | sort -V -r || true); do
        v="$(echo "$d" | cut -d/ -f4)"
        [[ -x "/usr/sbin/php-fpm$v" ]] && { echo "$d"; return; }
    done
    echo ""
}

install_pages() {
    step "The pages"
    run install -d -m 0755 "$WEB_DIR" "$WEB_DIR/admin" "$WEB_DIR/assets" "$WEB_DIR/lang"
    run install -m 0644 "$SOURCE_DIR/web/index.php" "$SOURCE_DIR/web/otp-api.php" "$SOURCE_DIR/web/healthz.php" \
        "$SOURCE_DIR/web/otp-page.php" "$SOURCE_DIR/web/otp-art.php" "$SOURCE_DIR/web/acme.php" \
        "$SOURCE_DIR/web/metrics.php" "$SOURCE_DIR/web/.user.ini" "$WEB_DIR/"
    run install -m 0644 "$SOURCE_DIR/web/admin/index.php" "$WEB_DIR/admin/"
    # Every file of assets/, its folders too (1.0.365: the Spectro look's looks/spectro/ and fonts/ -
    # a flat assets/* stopped at a folder).
    local asset
    while IFS= read -r asset; do
        run install -D -m 0644 "$SOURCE_DIR/web/assets/$asset" "$WEB_DIR/assets/$asset"
    done < <(cd "$SOURCE_DIR/web/assets" && find . -type f ! -name '*.pyc' -printf '%P\n' | LC_ALL=C sort)
    run chmod 0755 $(cd "$SOURCE_DIR/web/assets" && find . -mindepth 1 -type d -printf "$WEB_DIR/assets/%P\n") 2>/dev/null || true
    run install -m 0644 "$SOURCE_DIR"/web/lang/*.json "$WEB_DIR/lang/"
    run chown -R root:root "$WEB_DIR"
    good "$WEB_DIR"

    # ---- the pool ------------------------------------------------------------
    local pool_dir sock owner
    pool_dir="$(php_pool_dir)"
    if [[ -z "$pool_dir" ]]; then
        warn "no php-fpm pool folder was found; the pages need php-fpm"
    else
        if [[ "$pool_dir" == /etc/php-fpm.d ]]; then
            sock=/run/php-fpm/otp.sock; owner=nginx
        else
            sock="/run/php/otp.sock"; owner=www-data
            id nginx >/dev/null 2>&1 && owner=nginx
        fi
        local pool_new pool_changed=yes
        pool_new="$(sed -e "s|^listen = .*|listen = $sock|" \
                -e "s|^listen.owner = .*|listen.owner = $owner|" \
                -e "s|^listen.group = .*|listen.group = $owner|" \
                "$SOURCE_DIR/deploy/php-fpm-otp.conf")"
        if [[ -f "$pool_dir/otp.conf" ]] && [[ "$(cat "$pool_dir/otp.conf")" == "$pool_new" ]]; then
            pool_changed=""
        fi
        if [[ -n "$DRY_RUN" ]]; then
            note "[would write] $pool_dir/otp.conf ($sock, for $owner)"
        elif [[ -n "$pool_changed" ]]; then
            # What was there kept beside it (1.0.61): a pool tuned by hand
            # (pm.max_children, timeouts) was lost without a trace.
            if [[ -f "$pool_dir/otp.conf" ]]; then
                cp -p "$pool_dir/otp.conf" "$pool_dir/otp.conf.before-$VERSION"
                note "the pool as it was is in $pool_dir/otp.conf.before-$VERSION - carry your own changes over"
            fi
            printf '%s\n' "$pool_new" > "$pool_dir/otp.conf"
            chmod 0644 "$pool_dir/otp.conf"
        fi
        good "$pool_dir/otp.conf - a pool of otp's own, as $POOL_USER, on $sock"
        # Reloaded only when the pool changed or its socket is missing
        # (1.0.36): every install restarted every php-fpm on the machine,
        # other sites' too.
        for unit in $(php_fpm_units); do
            run systemctl enable "$unit" >/dev/null 2>&1 || true
            if [[ -n "$pool_changed" || -n "${PHP_RELOAD:-}" || ! -S "$sock" ]] || ! systemctl is-active --quiet "$unit"; then
                if systemctl is-active --quiet "$unit"; then
                    run systemctl reload "$unit" || run systemctl restart "$unit" \
                        || warn "$unit would not reload - php-fpm -t says why"
                else
                    run systemctl restart "$unit" || warn "$unit would not start - php-fpm -t says why"
                fi
            fi
        done
    fi

    # ---- the certificate -------------------------------------------------------
    run install -d -m 0755 "$CERT_DIR"
    if [[ -n "$CERT_FILE" && -n "$KEY_FILE" ]]; then
        run install -m 0644 "$CERT_FILE" "$CERT_DIR/otp.pem"
        run install -m 0600 "$KEY_FILE" "$CERT_DIR/otp.key"
        good "your certificate is in $CERT_DIR"
    elif [[ -f "$CERT_DIR/otp.pem" && -f "$CERT_DIR/otp.key" ]]; then
        good "$CERT_DIR/otp.pem is already there"
    else
        warn "no certificate given - making one this machine signs itself"
        note "Browsers will complain about it. Replace $CERT_DIR/otp.pem and otp.key with a"
        note "real pair and reload nginx: people type their directory password on these pages."
        run openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
            -keyout "$CERT_DIR/otp.key" -out "$CERT_DIR/otp.pem" \
            -subj "/CN=$SERVER_NAME" -addext "subjectAltName=DNS:$SERVER_NAME" 2>/dev/null
        run chmod 0600 "$CERT_DIR/otp.key"
    fi

    # ---- nginx ---------------------------------------------------------------------
    # A file that is there is kept and brought up to date, upgrade or not
    # (1.0.36): installing again wrote it afresh, and its server name, its
    # allow lists and the trusted proxy went back to the defaults.
    if [[ -f "$NGINX_CONF" && -z "$REWRITE_NGINX" ]]; then
        good "$NGINX_CONF is already there and its allow lists are kept (--rewrite-nginx writes it afresh)"
        run install -D -m 0644 "$SOURCE_DIR/deploy/nginx-otp.conf" "$LIB_DIR/nginx-otp.conf"
        note "the one this version ships is $LIB_DIR/nginx-otp.conf, for comparing"
        # What later versions need of it, put in where it is missing - with a
        # copy kept and nginx asked before anything is reloaded: a database
        # put back from the page (1.0.10, the file as the body, up to 4 GB)
        # and the load balancer's health check (1.0.13).
        if [[ -z "$DRY_RUN" ]]; then
            # Copies kept out of conf.d, the last ten (1.0.47); a retry of
            # the same version keeps the first copy (1.0.44).
            nginx_backups_tidy
            NGINX_BAK="$NGINX_BAK_DIR/otp.conf.before-$VERSION"
            [[ -e "$NGINX_BAK" ]] && NGINX_BAK="$NGINX_BAK.$(date +%Y%m%d%H%M%S)"
            cp -a "$NGINX_CONF" "$NGINX_BAK"
            python3 - "$NGINX_CONF" <<'PY'
import re, sys
p = sys.argv[1]
text = open(p).read()
said = []
admin = 'fastcgi_param  SCRIPT_FILENAME $document_root/admin/index.php;'
# Asked of the admin block itself, for any size (1.0.255): nginx_upload_guard
# turns its 4g into 32m where nginx has no auth_request, the next install put
# a second client_max_body_size in, nginx -t refused the file - and every
# other addition of the upgrade went with it.
ablk = re.search(r'(?ms)^([ \t]*)location = /admin/ \{\n(.*?)^\1\}\n', text)
if ablk and admin in ablk.group(2):
    sized = 'client_max_body_size' in ablk.group(2)
else:
    sized = 'client_max_body_size 4g' in text
if admin in text and not sized:
    text = text.replace(admin, admin + """
        # Putting a copy of the database back: the file itself is the body.
        client_max_body_size 4g;
        client_body_timeout  900s;
        fastcgi_request_buffering off;""", 1)
    text = re.sub(r'(admin/index\.php;[\s\S]*?fastcgi_read_timeout )120s;', r'\g<1>900s;', text, count=1)
    said.append('a database file may be put back from the page')
# The port-80 server's ACME location refuses a multipart body too (1.0.249).
acme_loc = 'location ^~ /.well-known/acme-challenge/ {'
if acme_loc in text and 'acme-challenge/ {\n        # No multipart' not in text:
    text = text.replace(acme_loc, acme_loc + '''
        # No multipart body to PHP here either (1.0.249, php2shell): only the HTTPS server refused it.
        if ($http_content_type ~* "multipart") { return 403; }''', 1)
    said.append('port 80 refuses multipart bodies too')
if 'location = /healthz' not in text and 'location /assets/' in text:
    block = """    # The load balancer's question: does this node answer? (otp 1.0.13)
    location = /healthz {
        fastcgi_pass   %s;
        fastcgi_param  SCRIPT_FILENAME $document_root/healthz.php;
        fastcgi_param  HTTPS on;
        include        fastcgi_params;
        fastcgi_read_timeout 10s;
        access_log off;
    }

""" % (re.search(r'fastcgi_pass\s+([^;]+);', text).group(1))
    text = text.replace('    location /assets/', block + '    location /assets/', 1)
    said.append('GET /healthz for a load balancer')
# 1.0.254: the icon of a shortcut on a home screen, where Safari asks for it first.
if 'apple-touch-icon' not in text and 'location /assets/' in text:
    block = """    # A shortcut put on an iPad's or iPhone's home screen asks here first (otp 1.0.254).
    location ~ ^/apple-touch-icon(-precomposed)?(-[0-9]+x[0-9]+)?\\.png$ {
        rewrite ^ /assets/apple-touch-icon.png last;
    }
"""
    text = text.replace('    location /assets/', block + '    location /assets/', 1)
    said.append('the icon of a shortcut on a home screen')
# 1.0.173: Prometheus asks /metrics of each node, with its token.
if 'location = /metrics' not in text and 'location /assets/' in text:
    zone = re.search(r'limit_req_zone\s+\$binary_remote_addr\s+zone=([A-Za-z0-9_]+):', text)
    block = """    # Prometheus' scrape of this node, with its token (otp 1.0.173)
    location = /metrics {
%s        fastcgi_pass   %s;
        fastcgi_param  SCRIPT_FILENAME $document_root/metrics.php;
        fastcgi_param  HTTPS on;
        include        fastcgi_params;
        fastcgi_read_timeout 15s;
        access_log off;
    }

""" % (('        limit_req zone=%s burst=10 nodelay;\n        limit_req_status 429;\n' % zone.group(1)) if zone else '',
       re.search(r'fastcgi_pass\s+([^;]+);', text).group(1))
    text = text.replace('    location /assets/', block + '    location /assets/', 1)
    said.append('GET /metrics for Prometheus')
# 1.0.274: a Kerberos ticket in one header can be larger than nginx's 8 kB.
if 'large_client_header_buffers' not in text and 'limit_req_zone' in text:
    m = re.search(r'(?m)^limit_req_zone[^\n]*\n', text)
    if m:
        text = text[:m.end()] + ('# Signing in with Windows (Kerberos, otp 1.0.274): the ticket in one header.\n'
                                 'large_client_header_buffers 4 32k;\n') + text[m.end():]
        said.append('room for a Kerberos ticket in a header')
# 1.0.15: the health check rate-limited like everything else (the zone is
# whichever one the conf keeps for everybody; otp_all, as shipped).
# Looked for in the whole block (1.0.67): the access lists put in front of
# it by the pages (HEALTH-ALLOW) made it look missing, a second limit_req was
# added, nginx refused it - and every other addition of the upgrade with it.
m = re.search(r'(?m)^(\s*)location = /healthz \{\n', text)
hblock = re.search(r'(?ms)^\s*location = /healthz \{.*?^\s*\}', text)
zone = re.search(r'limit_req_zone\s+\$binary_remote_addr\s+zone=([A-Za-z0-9_]+):', text)
if m and zone and not (hblock and 'limit_req ' in hblock.group(0)):
    pad = m.group(1) + '    '
    text = text.replace(m.group(0), m.group(0) + pad + 'limit_req zone=%s burst=10 nodelay;\n' % zone.group(1)
                        + pad + 'limit_req_status 429;\n', 1)
    said.append('/healthz rate-limited')
# 1.0.15: sign-in attempts counted on the whole query string, not $arg_api,
# which takes the first of two api= and decodes nothing.
old_map = re.search(r'map \$arg_api \$otp_login_key \{\n\s*"login"\s+\$binary_remote_addr;', text)
if old_map:
    text = text.replace(old_map.group(0),
                        'map $args $otp_login_key {\n    "~(^|&)api=login(&|$)"   $binary_remote_addr;', 1)
    said.append('the sign-in limit sees every spelling of api=login')
# 1.0.15: no second Content-Security-Policy from nginx - the pages send their
# own, with a nonce, and a browser given two enforces both.
text, n = re.subn(r'(?m)^\s*add_header\s+Content-Security-Policy\s+"[^"]*"[^\n]*\n', '', text)
if n:
    said.append("the Content-Security-Policy is the pages' own only")
# 1.0.61: the body taken whole by nginx before PHP is asked - handed on as it
# came, a few slow requests held every PHP worker, health check and all.
text, n = re.subn(r'(?m)^(\s*)fastcgi_request_buffering\s+off;', r'\1fastcgi_request_buffering on;', text)
if n:
    text = re.sub(r'(?m)^(\s*)client_body_timeout\s+900s;', r'\1client_body_timeout  60s;', text)
    said.append('nginx takes a body whole before PHP sees it')
open(p, 'w').write(text)
print('; '.join(said))
PY
            if nginx -t >/dev/null 2>&1; then
                good "$NGINX_CONF brought up to this version (its copy: $NGINX_BAK)"
                FACT_NGINX_ADD=ok
            else
                cp -a "$NGINX_BAK" "$NGINX_CONF"
                warn "nginx did not take the additions, so $NGINX_CONF is as it was"
                # Kept for the pages (1.0.258): Settings → Upgrades says it until an upgrade gets them in.
                FACT_NGINX_ADD=failed
            fi
        fi
        if ! grep -qiE 'content_type[^;]*multipart' "$NGINX_CONF"; then
            warn "$NGINX_CONF does not refuse multipart bodies (php2shell); add inside server { }:"
            warn '  if ($http_content_type ~* "multipart") { return 403; }'
        fi
    elif [[ -n "$DRY_RUN" ]]; then
        note "[would write] $NGINX_CONF for $SERVER_NAME"
    else
        nginx_backups_tidy
        [[ -f "$NGINX_CONF" ]] && cp -a "$NGINX_CONF" "$NGINX_BAK_DIR/otp.conf.before-$VERSION.$(date +%Y%m%d%H%M%S)"
        python3 - "$SOURCE_DIR/deploy/nginx-otp.conf" "$NGINX_CONF" "$SERVER_NAME" \
                  "$(allow_lines "$ADMIN_ALLOW")" "$(allow_lines "$PORTAL_ALLOW")" "${sock:-}" <<'PY'
import re, sys
src, dst, host, admin, portal, sock = sys.argv[1:7]
text = open(src).read().replace('otp.example.local', host)
if sock:
    text = text.replace('unix:/run/php-fpm/otp.sock;', 'unix:%s;' % sock)
for mark, lines in (('ADMIN', admin), ('PORTAL', portal)):
    text, n = re.subn(r'(# %s-ALLOW-BEGIN\n).*?(\n\s*# %s-ALLOW-END)' % (mark, mark),
                      lambda m: m.group(1) + lines + m.group(2), text, flags=re.S)
    if n != 1:
        sys.exit('the %s allow lines were not where they were expected' % mark)
import os
if not os.path.exists('/proc/net/if_inet6'):
    # No IPv6 on this machine (switched off in the kernel): nginx refuses to
    # start on a [::] listen line, so the IPv6 ones are left out.
    text = re.sub(r'(?m)^\s*listen\s+\[::\][^\n]*\n', '', text)
open(dst, 'w').write(text)
PY
        good "$NGINX_CONF for $SERVER_NAME"
        FACT_NGINX_ADD=ok
    fi
    if command -v nginx >/dev/null; then
        if [[ -z "$DRY_RUN" ]] && ! nginx -t >/dev/null 2>&1; then
            nginx -t || true
            fail "nginx does not read its configuration; sort that out and run this again"
        fi
        run systemctl enable nginx >/dev/null 2>&1 || true
        lbport_selinux_label
        run systemctl restart nginx || warn "nginx could not be started again - systemctl status nginx; journalctl -u nginx -n 30"
    fi

    nginx_upload_guard

    # ---- SELinux ---------------------------------------------------------------
    selinux_module
    if command -v getenforce >/dev/null && [[ "$(getenforce)" != "Disabled" ]]; then
        say "SELinux is $(getenforce)"
        run setsebool -P httpd_can_network_connect 1 2>/dev/null || warn "could not set httpd_can_network_connect"
        command -v restorecon >/dev/null && run restorecon -R "$WEB_DIR" 2>/dev/null || true
        good "the pages may talk to the daemon on 127.0.0.1"
        note "If the pages say the token is unreadable: ausearch -m avc -ts recent | audit2allow -M otp-local"
    fi
}

# The balancer's own port (1.0.259) let to nginx where SELinux is on (1.0.262): the pages write
# otp_lbport.conf, and a port that is neither http_port_t nor http_cache_port_t kept nginx from
# starting on an enforcing node - at the restart of an upgrade, which stopped there. Labelled
# only when it is not yet; never taken from another service (semanage -a only).
lbport_selinux_label() {
    local f=/etc/nginx/conf.d/otp_lbport.conf port
    [[ -f "$f" ]] || return 0
    command -v getenforce >/dev/null 2>&1 || return 0
    [[ "$(getenforce 2>/dev/null)" != "Disabled" ]] || return 0
    port="$(sed -nE 's/^[[:space:]]*listen[[:space:]]+([0-9]+)([[:space:]][^;]*)?;.*$/\1/p' "$f" | head -n1)"
    [[ "$port" =~ ^[0-9]+$ ]] || return 0
    if ! command -v semanage >/dev/null 2>&1; then
        warn "SELinux: semanage is not here, so the balancer's port $port may be shut to nginx (dnf install policycoreutils-python-utils)"
        return 0
    fi
    if semanage port -l 2>/dev/null | awk -v p="$port" '
            ($1 == "http_port_t" || $1 == "http_cache_port_t") && $2 == "tcp" {
                for (i = 3; i <= NF; i++) { v = $i; gsub(/,/, "", v); n = split(v, r, "-")
                    if (p + 0 >= r[1] + 0 && p + 0 <= (n > 1 ? r[2] : r[1]) + 0) f = 1 } }
            END { exit f ? 0 : 1 }'; then
        return 0
    fi
    if run semanage port -a -t http_port_t -p tcp "$port" >/dev/null 2>&1; then
        good "SELinux: nginx may listen on the balancer's port $port"
    else
        warn "SELinux: port $port could not be labelled http_port_t (another service's?) - nginx may not listen there; choose another port for the balancer (web_proxy_port)"
    fi
}

# otp's SELinux module (1.0.233): only labels - /run/otp as the web server's own run files,
# so the pages may read the API token under enforcing. Kept beside the program always; put
# into the policy where SELinux is on, and only when it changed (semodule takes its time).
# Where SELinux is disabled nothing is done: "Prepare" on the pages puts it in.
# The tools SELinux is looked after with (1.0.236), where the system has them in its own
# repositories (RHEL, Rocky, AlmaLinux): put in when missing, at every install and upgrade, with
# SELinux disabled too - "Make it ready" and otp --selinux-check need them; the mode is not
# touched. auditd started where SELinux is on (without it nothing refused is written down).
# Offline: said, not fatal.
selinux_tools() {
    [[ "${PKG:-}" == "dnf" ]] || return 0
    [[ -d /etc/selinux || -x /usr/sbin/getenforce ]] || return 0
    local want=() p
    for p in policycoreutils libselinux-utils policycoreutils-python-utils audit selinux-policy-targeted; do
        rpm -q "$p" >/dev/null 2>&1 || want+=("$p")
    done
    if (( ${#want[@]} )); then
        if run dnf install -y "${want[@]}" >/dev/null 2>&1; then
            good "SELinux: put in ${want[*]}"
        else
            warn "SELinux: ${want[*]} could not be put in (no repository reached?) - dnf install -y ${want[*]}"
        fi
    fi
    if command -v getenforce >/dev/null 2>&1 && [[ "$(getenforce 2>/dev/null)" != "Disabled" ]] &&
            command -v auditd >/dev/null 2>&1 && ! systemctl is-active --quiet auditd 2>/dev/null; then
        # auditd refuses to be started by systemctl on some releases: service(8) then.
        { run systemctl enable --now auditd >/dev/null 2>&1 || run service auditd start >/dev/null 2>&1; } &&
            good "SELinux: auditd started - what SELinux refuses is written down" ||
            warn "SELinux: auditd could not be started - systemctl enable --now auditd"
    fi
    return 0
}

selinux_module() {
    selinux_tools
    [[ -f "$SOURCE_DIR/deploy/otp_server.cil" ]] || return 0
    local had=""
    # Compared with the one last put into the policy (1.0.234), not with the copy beside the
    # program: a semodule that failed once left the copy new and the policy old for good.
    cmp -s "$SOURCE_DIR/deploy/otp_server.cil" "$LIB_DIR/otp_server.cil.in-policy" 2>/dev/null && had=1
    run install -D -m 0644 "$SOURCE_DIR/deploy/otp_server.cil" "$LIB_DIR/otp_server.cil"
    command -v getenforce >/dev/null 2>&1 || return 0
    command -v semodule >/dev/null 2>&1 || return 0
    [[ "$(getenforce)" == "Disabled" ]] && return 0
    if [[ -z "$had" ]] || ! semodule -l 2>/dev/null | awk '$1=="otp_server"{f=1} END{exit !f}'; then
        if run semodule -i "$LIB_DIR/otp_server.cil" 2>/dev/null; then
            run install -m 0644 "$LIB_DIR/otp_server.cil" "$LIB_DIR/otp_server.cil.in-policy"
            good "SELinux: otp's module (otp_server) is in the policy"
            FACT_SELINUX_MODULE=in
        else
            warn "SELinux: otp's module could not be put in: semodule -i $LIB_DIR/otp_server.cil"
            FACT_SELINUX_MODULE=failed
        fi
    else
        FACT_SELINUX_MODULE=in
    fi
    [[ -d /run/otp ]] && command -v restorecon >/dev/null 2>&1 && run restorecon -R /run/otp 2>/dev/null || true
    # Upgraded from a version before 1.0.248 (1.0.249): when otp's needs were last put in is
    # kept in root's folder now, the one in otp's own is not read - said, so that refusals put
    # right long ago, shown again, are not taken for new ones.
    # Once, at the upgrade that lost it - with the machine's start then noted, after which what is
    # counted is new.
    if [[ -f "$STATE_DIR/web/selinux-applied" && ! -f /var/lib/otp-root/selinux-applied &&
          ! -f /var/lib/otp-root/selinux-upgrade-boot && -z "$DRY_RUN" ]]; then
        install -d -m 0700 /var/lib/otp-root 2>/dev/null || true
        cat /proc/sys/kernel/random/boot_id > /var/lib/otp-root/selinux-upgrade-boot 2>/dev/null || true
        chmod 0600 /var/lib/otp-root/selinux-upgrade-boot 2>/dev/null || true
        warn "SELinux: Security check counts again what SELinux refused since the machine started -"
        warn "  also what was put right before this upgrade (when otp's needs were put in is kept in"
        warn "  root's folder now; the old note is not read). Not new refusals: they go at the next"
        warn "  restart of the machine, or when \"Put in what otp needs\" changes something."
    fi
    # Said when the policy does not label it (1.0.234): the pages could not read the API token
    # under enforcing - Settings - High security - SELinux says what else is missing.
    if command -v matchpathcon >/dev/null 2>&1 && [[ -z "$DRY_RUN" ]]; then
        local want=""
        want="$(matchpathcon /run/otp 2>/dev/null || true)"
        case "$want" in
            *httpd_var_run_t*|*httpd_runtime_t*) ;;
            *) warn "SELinux: the policy does not label /run/otp for the pages (${want:-nothing}) - otp --selinux-check";;
        esac
    fi
}

# ---------------------------------------------------------------------------
# The program, the account, the folders
# ---------------------------------------------------------------------------
# The Python otp runs on (1.0.97): the newest the distribution offers beside
# its own - python3.14 where AppStream has it (1.0.204), else python3.12 on
# RHEL, Rocky and AlmaLinux 9 (the system's python3 is 3.9) - with the database
# driver for it, and only one that is shown to run otp. From the distribution
# only, never one built or fetched by otp: its security fixes come with the
# system updates. The choice is a link, $LIB_DIR/python, which
# the service and the otp command start; the root helpers stay on the
# system's own python3. --python PATH or --system-python decide instead.
py_mods_wanted() {
    local inuse=""
    inuse="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("db_engine") or "")' \
             "$CONFIG_DIR/config.json" 2>/dev/null || true)"
    case "$inuse $WITH_DB" in *postgres*|*both*) echo psycopg2;; esac
    case "$inuse $WITH_DB" in *mariadb*|*mysql*|*both*) echo pymysql;; esac
}
py_runs_otp() {         # py_runs_otp PYTHON MODULE... -> 0 when it can run otp
    local py="$1"; shift
    [[ -x "$py" ]] || return 1
    "$py" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null || return 1
    "$py" -c 'import ssl, sqlite3, hashlib, json, zipfile; hashlib.scrypt' 2>/dev/null || return 1
    local m
    for m in "$@"; do "$py" -c "import $m" 2>/dev/null || return 1; done
    "$py" "$SOURCE_DIR/otp.py" --version >/dev/null 2>&1
}
runtime_python() {
    step "Python"
    local mods=() cand=() py v m pkg
    mapfile -t mods < <(py_mods_wanted)
    # The choice of --python / --system-python kept for the next upgrade
    # (1.0.147): the pages' upgrade and a plain --upgrade took the newest
    # Python again.
    local kept="$LIB_DIR/python-choice"
    if [[ -n "$PY_FORCE" ]]; then
        [[ -z "$DRY_RUN" ]] && printf '%s\n' "$PY_FORCE" > "$kept"
    elif [[ -n "$PY_SYSTEM" ]]; then
        [[ -z "$DRY_RUN" ]] && printf 'system\n' > "$kept"
    elif [[ -f "$kept" && ! -L "$kept" ]]; then
        local was=""
        was="$(head -n1 "$kept" 2>/dev/null || true)"
        [[ "$was" == "system" ]] && was=/usr/bin/python3
        if [[ "$was" == /* && -x "$was" ]]; then
            # First, and the newest after it should it no longer run otp.
            cand=("$was")
            note "the Python chosen before is tried first: $was (--python PATH or --system-python to change it)"
        fi
    fi
    if [[ ${#cand[@]} -gt 0 ]]; then cand+=(/usr/bin/python3.14 /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11 /usr/bin/python3)
    elif [[ -n "$PY_FORCE" ]]; then cand=("$PY_FORCE")
    elif [[ -n "$PY_SYSTEM" ]]; then cand=("/usr/bin/python3")
    else cand=(/usr/bin/python3.14 /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11 /usr/bin/python3); fi
    OTP_PY=""
    for py in "${cand[@]}"; do
        v="${py##*/python}"
        if [[ ! -x "$py" && "$v" =~ ^3\.[0-9]+$ && "$PKG" == "dnf" && -z "$DRY_RUN" ]]; then
            dnf install -y "python$v" >/dev/null 2>&1 || true
        fi
        [[ -x "$py" ]] || continue
        for m in "${mods[@]}"; do
            "$py" -c "import $m" 2>/dev/null && continue
            [[ -n "$DRY_RUN" ]] && continue
            case "$m" in psycopg2) pkg=psycopg2;; pymysql) pkg=PyMySQL;; esac
            if [[ "$PKG" == "dnf" ]]; then
                if [[ "$v" =~ ^3\.[0-9]+$ ]]; then dnf install -y "python$v-$pkg" >/dev/null 2>&1 || true
                else dnf install -y "python3-$pkg" >/dev/null 2>&1 || true; fi
            elif [[ "$PKG" == "apt" && ! "$v" =~ ^3\.[0-9]+$ ]]; then
                apt-get install -y "python3-${pkg,,}" >/dev/null 2>&1 || true
            fi
        done
        if [[ -n "$DRY_RUN" ]] || py_runs_otp "$py" "${mods[@]}"; then OTP_PY="$py"; break; fi
        note "$py ($("$py" --version 2>&1)) cannot run otp here (a module missing: ${mods[*]:-none}) - the next one is tried"
    done
    [[ -n "$OTP_PY" ]] || fail "no Python here runs otp${mods[*]:+ with ${mods[*]}} - install python3.14 and python3.14-psycopg2 (or python3.12, python3.12-psycopg2) with dnf, or say which with --python"
    run ln -sfn "$OTP_PY" "$LIB_DIR/python"
    good "otp runs on $("$OTP_PY" --version 2>&1) - $OTP_PY${mods[*]:+ (with ${mods[*]})}"
    if [[ "$OTP_PY" == /usr/bin/python3 && -z "$PY_SYSTEM" && -z "$PY_FORCE" ]] && \
            /usr/bin/python3 -c 'import sys; sys.exit(0 if sys.version_info < (3, 11) else 1)' 2>/dev/null; then
        note "the system's own python3 is used; a newer one (dnf install python3.14 python3.14-psycopg2, or python3.12) is faster, and is taken by the next upgrade"
    fi
}

install_program() {
    step "The daemon"
    run install -D -m 0755 "$SOURCE_DIR/otp.py" "$LIB_DIR/otp.py"
    for extra in INSTALL.md README.md CHANGELOG.md; do
        [[ -f "$SOURCE_DIR/$extra" ]] && run install -D -m 0644 "$SOURCE_DIR/$extra" "$LIB_DIR/$extra"
    done
    for d in docs test deploy; do
        if [[ -d "$SOURCE_DIR/$d" ]]; then
            run rm -rf "$LIB_DIR/$d"
            run cp -r "$SOURCE_DIR/$d" "$LIB_DIR/$d"
        fi
    done
    # The drivers asked for with --with-db kept for the next upgrade (1.0.206): a
    # later --upgrade - one from the pages too - has none, and took a Python
    # without them; the database could no longer be moved from the pages.
    local drivers="$LIB_DIR/db-drivers"
    if [[ -n "$WITH_DB" && -z "$DRY_RUN" ]]; then
        printf '%s\n' "$WITH_DB" > "$drivers" && chmod 600 "$drivers"
    elif [[ -z "$WITH_DB" && -f "$drivers" && ! -L "$drivers" ]]; then
        WITH_DB="$(head -n1 "$drivers" 2>/dev/null | tr -cd 'a-z')"
        [[ -n "$WITH_DB" ]] && note "the database drivers asked for before are kept: $WITH_DB (--with-db to change)"
    fi
    runtime_python
    # The command, on the same Python as the daemon (1.0.97): a link to
    # otp.py ran it on whatever python3 is first in PATH.
    if [[ -z "$DRY_RUN" ]]; then
        rm -f "$BIN_LINK"
        # Imported, not run as a script (1.0.136): its compiled form is kept,
        # so a command no longer spends most of a second compiling otp.py;
        # -I: nothing from the folder it is run in, nor PYTHON* settings.
        printf '#!/bin/sh\n# otp, on the Python install.sh chose (%s/python)\nexec %s/python -I -c '"'"'import sys; sys.path.insert(0, "%s"); sys.argv[0] = "otp"; import otp; otp.entry()'"'"' "$@"\n' \
            "$LIB_DIR" "$LIB_DIR" "$LIB_DIR" > "$BIN_LINK"
        chmod 0755 "$BIN_LINK"
        "$LIB_DIR/python" -I -m py_compile "$LIB_DIR/otp.py" 2>/dev/null || true
    else
        note "[would write] $BIN_LINK"
    fi
    good "$BIN_LINK"
    not_a_link "$STATE_DIR" "$STATE_DIR/backups" "$LOG_DIR" "$CONFIG_DIR"
    run install -d -m 0750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$STATE_DIR"
    otp_subdir "$STATE_DIR/backups"
    run install -d -m 0750 -o "$SERVICE_USER" -g "$SERVICE_USER" "$LOG_DIR"
    # The daemon writes config.json itself when the database is moved, so the
    # folder is its group's - and nothing else in it is anybody's but root's.
    run install -d -m 2770 -o root -g "$SERVICE_USER" "$CONFIG_DIR"
    run install -D -m 0644 "$SOURCE_DIR/deploy/otp.service" "$UNIT_FILE"
    # What the pages set kept (1.0.329): every upgrade put 30 files of 200 MB back.
    LR_ROT=""; LR_MAX=""
    if [[ -f "$LOGROTATE_FILE" ]]; then
        LR_ROT="$(sed -n 's/^[[:space:]]*rotate[[:space:]]\+\([0-9]\+\)[[:space:]]*$/\1/p' "$LOGROTATE_FILE" | head -1)"
        LR_MAX="$(sed -n 's/^[[:space:]]*maxsize[[:space:]]\+\([0-9]\+[kMG]\?\)[[:space:]]*$/\1/p' "$LOGROTATE_FILE" | head -1)"
    fi
    run install -D -m 0644 "$SOURCE_DIR/deploy/otp.logrotate" "$LOGROTATE_FILE"
    if [[ -n "$LR_ROT" ]]; then run sed -i "s/^\([[:space:]]*\)rotate[[:space:]]\+[0-9]\+[[:space:]]*\$/\1rotate $LR_ROT/" "$LOGROTATE_FILE"; fi
    if [[ -n "$LR_MAX" ]]; then run sed -i "s/^\([[:space:]]*\)maxsize[[:space:]]\+[0-9]\+[kMG]\?[[:space:]]*\$/\1maxsize $LR_MAX/" "$LOGROTATE_FILE"; fi
    console_quiet
    rcvbuf_max
    install_upgrader
    run systemctl daemon-reload
    if [[ -f "$UPGRADE_PATH_UNIT" ]]; then
        run systemctl enable --now otp-upgrade.path >/dev/null 2>&1 \
            || warn "otp-upgrade.path did not start; upgrades from the pages wait for it"
    fi
    if [[ -f "$WEB_PATH_UNIT" ]]; then
        # Restarted, not only enabled (1.0.52): a path unit that is already
        # running keeps watching what its old file named.
        # One left failed by systemd's start limit (before 1.0.159) watches nothing.
        run systemctl reset-failed otp-web.service otp-web.path >/dev/null 2>&1 || true
        { run systemctl enable otp-web.path >/dev/null 2>&1 && run systemctl restart otp-web.path >/dev/null 2>&1; } \
            || warn "otp-web.path did not start; TLS and the web address from the pages wait for it"
    fi
}

# Upgrades from the pages (1.0.37): root's helper, the keys it trusts, and
# the systemd units that start it when the pages ask. The keys are root's
# alone, in the program's folder - never anywhere the otp account may write.
# The machine's console shows errors only (1.0.210): with every message of the
# kernel's up to debug on it, each systemctl daemon-reload of an update (dnf's,
# otp's own) wrote "rc.local is not marked executable" over the console and over
# otp's own screen there. The journal keeps every message as before. An admin's
# own kernel.printk anywhere in sysctl.d is left as it is.
console_quiet() {
    local own
    own=$(grep -ls '^[[:space:]]*kernel\.printk' /etc/sysctl.d/*.conf /etc/sysctl.conf 2>/dev/null | grep -v "^$CONSOLE_SYSCTL\$" || true)
    if [[ -n "$own" ]]; then
        say "kernel.printk is set by hand ($own): the console's messages left as they are"
        return 0
    fi
    if [[ -n "$DRY_RUN" ]]; then
        say "would write $CONSOLE_SYSCTL (kernel.printk = 4 4 1 7: only errors on the console)"
        return 0
    fi
    printf '%s\n' '# Written by otp (install.sh): only errors of the kernel and of systemd on the' \
        '# machine'"'"'s console - every message is still in the journal (journalctl -k).' \
        '# Take this file away (or set kernel.printk elsewhere) for the old behaviour.' \
        'kernel.printk = 4 4 1 7' > "$CONSOLE_SYSCTL"
    chmod 0644 "$CONSOLE_SYSCTL"
    sysctl -q -p "$CONSOLE_SYSCTL" >/dev/null 2>&1 || true
}

# RADIUS's receive buffer (1.0.265): the daemon asks for 8 MB on each RADIUS socket - a burst
# of a few thousand requests (a NAS reconnecting its VPN users) held until a worker takes it.
# Running as the otp account it gets no more than net.core.rmem_max, 208 KB by default, and
# the kernel dropped the rest unseen. 16 MB allowed here (the kernel counts twice what is
# asked for). Never lowered: a value set elsewhere in sysctl.d, or one already higher, is
# left as it is. Taken away with --uninstall.
rcvbuf_max() {
    local own now
    own=$(grep -ls '^[[:space:]]*net\.core\.rmem_max' /etc/sysctl.d/*.conf /etc/sysctl.conf 2>/dev/null | grep -v "^$RCVBUF_SYSCTL\$" || true)
    if [[ -n "$own" ]]; then
        say "net.core.rmem_max is set by hand ($own): left as it is"
        return 0
    fi
    now=$(cat /proc/sys/net/core/rmem_max 2>/dev/null || echo 0)
    if [[ ! -e "$RCVBUF_SYSCTL" && "$now" =~ ^[0-9]+$ && "$now" -ge "$RCVBUF_MAX" ]]; then
        return 0
    fi
    if [[ -n "$DRY_RUN" ]]; then
        say "would write $RCVBUF_SYSCTL (net.core.rmem_max = $RCVBUF_MAX: RADIUS's receive buffer)"
        return 0
    fi
    printf '%s\n' '# Written by otp (install.sh): room for RADIUS'"'"'s receive buffer - the daemon asks' \
        '# for 8 MB on each RADIUS socket and gets no more than this allows. Removed by' \
        '# install.sh --uninstall.' \
        "net.core.rmem_max = $RCVBUF_MAX" > "$RCVBUF_SYSCTL"
    chmod 0644 "$RCVBUF_SYSCTL"
    sysctl -q -p "$RCVBUF_SYSCTL" >/dev/null 2>&1 || warn "sysctl -p $RCVBUF_SYSCTL did not go: RADIUS keeps a smaller receive buffer until the next boot"
}

install_upgrader() {
    [[ -f "$SOURCE_DIR/deploy/otp_upgrade.py" ]] || return 0
    run install -D -m 0755 "$SOURCE_DIR/deploy/otp_upgrade.py" "$LIB_DIR/otp_upgrade.py"
    run install -d -m 0755 -o root -g root "$LIB_DIR/release-keys"
    local k
    for k in "$SOURCE_DIR"/deploy/release-keys/*.pub; do
        [[ -f "$k" ]] && run install -m 0644 -o root -g root "$k" "$LIB_DIR/release-keys/"
    done
    # Exactly the package's keys (1.0.44): one a release no longer ships is
    # trusted no longer.
    compgen -G "$SOURCE_DIR/deploy/release-keys/*.pub" >/dev/null && for k in "$LIB_DIR"/release-keys/*.pub; do
        [[ -f "$k" ]] || continue
        [[ -f "$SOURCE_DIR/deploy/release-keys/$(basename "$k")" ]] || run rm -f "$k"
    done
    otp_subdir "$STATE_DIR/upgrade"
    # How far back this machine may go (1.0.143): the highest floor of every
    # version put in here - an older version's install.sh leaves it as it is,
    # so going back never lowers it. Root's alone.
    local floor new
    new="$(sed -n "s/^DOWNGRADE_FLOOR = '\([0-9.]*\)'.*/\1/p" "$SOURCE_DIR/otp.py" | head -n 1)"
    if [[ -n "$new" ]]; then
        floor=""
        if [[ -L "$LIB_DIR/downgrade-floor" ]]; then run rm -f "$LIB_DIR/downgrade-floor"
        elif [[ -f "$LIB_DIR/downgrade-floor" ]]; then
            floor="$(head -c 32 "$LIB_DIR/downgrade-floor" | tr -cd '0-9.' || true)"
        fi
        if [[ -z "$floor" ]] || ! ver_ge "$floor" "$new"; then floor="$new"; fi
        if [[ -n "$DRY_RUN" ]]; then note "[would write] $LIB_DIR/downgrade-floor: $floor"
        else printf '%s\n' "$floor" > "$LIB_DIR/downgrade-floor"; chown root:root "$LIB_DIR/downgrade-floor"; chmod 0644 "$LIB_DIR/downgrade-floor"; fi
    fi
    # TLS and the cluster's web address from the pages (1.0.47): root's helper,
    # keepalived's check, and the units that start the helper when asked.
    if [[ -f "$SOURCE_DIR/deploy/otp_web.py" ]]; then
        run install -D -m 0755 "$SOURCE_DIR/deploy/otp_web.py" "$LIB_DIR/otp_web.py"
        run install -D -m 0755 "$SOURCE_DIR/deploy/otp-vip-check" "$LIB_DIR/otp-vip-check"
        # Where keepalived's scripts belong (1.0.47): SELinux lets keepalived
        # run what is in /usr/libexec/keepalived (keepalived_unconfined_script_exec_t),
        # and nothing it would refuse elsewhere.
        run install -D -m 0755 "$SOURCE_DIR/deploy/otp-vip-check" /usr/libexec/keepalived/otp-vip-check
        command -v restorecon >/dev/null 2>&1 && run restorecon -R /usr/libexec/keepalived >/dev/null 2>&1 || true
        otp_subdir "$STATE_DIR/web"
        run install -D -m 0644 "$SOURCE_DIR/deploy/otp-web.service" "$WEB_SERVICE_UNIT"
        run install -D -m 0644 "$SOURCE_DIR/deploy/otp-web.path" "$WEB_PATH_UNIT"
    fi
    run install -D -m 0644 "$SOURCE_DIR/deploy/otp-upgrade.service" "$UPGRADE_SERVICE_UNIT"
    run install -D -m 0644 "$SOURCE_DIR/deploy/otp-upgrade.path" "$UPGRADE_PATH_UNIT"
    good "upgrades from the pages: otp-upgrade.path, packages signed by $(ls "$LIB_DIR/release-keys" 2>/dev/null | sed 's/\.pub$//' | paste -sd, - || true)"
}

as_otp() {             # a command of otp's, as its own account
    if [[ -n "$DRY_RUN" ]]; then note "[would run as $SERVICE_USER] otp $*"; return 0; fi
    runuser -u "$SERVICE_USER" -- env OTP_CONFIG="$CONFIG_FILE" "$BIN_LINK" "$@"
}

# What root found and the daemon cannot see (1.0.258): which install.sh put the root parts in, and
# what nginx, SELinux and the firewall made of it - in a file of root's beside the program, for
# the otp account to read (Settings → Upgrades → To be done by hand, otp --after). Never a secret:
# versions, words and times. A value this run did not look at is kept from the run before it;
# written last before the daemon starts, so it starts knowing it.
root_facts_write() {
    [[ -n "$DRY_RUN" ]] && { note "[would write] $LIB_DIR/root-facts.json"; return 0; }
    [[ -d "$LIB_DIR" && ! -L "$LIB_DIR" ]] || return 0
    FACT_VERSION="$VERSION" FACT_KIND="${DO_UPGRADE:+upgrade}" FACT_NGINX_ADD="$FACT_NGINX_ADD" \
        FACT_NGINX_GUARD="$FACT_NGINX_GUARD" FACT_SELINUX_MODULE="$FACT_SELINUX_MODULE" \
        FACT_FIREWALL="$FACT_FIREWALL" python3 - "$LIB_DIR/root-facts.json" <<'PY' || warn "$LIB_DIR/root-facts.json could not be written - the pages may say the root parts are older"
import json, os, re, sys, time
path = sys.argv[1]
was = {}
try:
    if os.path.isfile(path) and not os.path.islink(path):
        with open(path) as f:
            was = json.load(f)
except (OSError, ValueError):
    was = {}
was = was if isinstance(was, dict) else {}
env = os.environ.get
now = int(time.time())
def word(v):
    return v if re.match(r'^[a-z]{1,12}$', v or '') else ''
out = {'installer': re.sub(r'[^0-9.]', '', env('FACT_VERSION') or '')[:20], 'at': now,
       'kind': 'upgrade' if env('FACT_KIND') else 'install',
       'nginx': was.get('nginx') if isinstance(was.get('nginx'), dict) else {},
       'selinux_module': word(str(was.get('selinux_module') or '')),
       'firewall': was.get('firewall') if isinstance(was.get('firewall'), dict) else {}}
for key, name in (('additions', 'FACT_NGINX_ADD'), ('guard', 'FACT_NGINX_GUARD')):
    if word(env(name)):
        out['nginx'] = dict(out['nginx'], **{key: env(name), 'at': now})
if word(env('FACT_SELINUX_MODULE')):
    out['selinux_module'] = env('FACT_SELINUX_MODULE')
if word(env('FACT_FIREWALL')):
    out['firewall'] = {'state': env('FACT_FIREWALL'), 'at': now}
tmp = path + '.new'
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0), 0o644)
with os.fdopen(fd, 'w') as f:
    json.dump(out, f, indent=1, sort_keys=True)
    f.write('\n')
os.chmod(tmp, 0o644)
os.rename(tmp, path)
PY
    chown root:root "$LIB_DIR/root-facts.json" 2>/dev/null || true
    return 0
}

# What an update left to be done by hand (1.0.258), said at the end: the same as Settings →
# Upgrades → To be done by hand, and otp --after.
after_says() {
    [[ -n "$DRY_RUN" ]] && return 0
    step "To be done by hand"
    as_otp --after --after-brief || true
}

restart_daemon() {
    run systemctl reenable otp.service >/dev/null 2>&1 || run systemctl enable otp.service >/dev/null
    run systemctl restart otp.service
    [[ -n "$DRY_RUN" ]] && return 0
    sleep 2
    # Still running ten seconds later, not started again meanwhile (1.0.287): a daemon that falls over
    # while it opens the database was "running" at 2 s - and systemd starts it again by itself.
    if otp_stays_up; then
        good "otp.service is running"
    else
        warn "it did not start - the last of its log:"
        journalctl -u otp -n 20 --no-pager || true
        fail "sort that out and run this again"
    fi
}

# The version before an upgrade, kept until the new one runs (1.0.287): a release whose daemon does not
# start here (a module missing, a crash at its start) was left in place - the rescue started it again,
# and the node stayed without RADIUS until somebody repaired it by hand. Its program, deploy/ and pages.
UPGRADE_OLD="$LIB_DIR/.before-upgrade"
otp_stays_up() {
    local n0 n1
    n0="$(systemctl show -p NRestarts --value otp.service 2>/dev/null || true)"
    sleep 10
    n1="$(systemctl show -p NRestarts --value otp.service 2>/dev/null || true)"
    systemctl is-active --quiet otp.service && [[ "${n0:-0}" == "${n1:-0}" ]] &&
        "$LIB_DIR/python" "$LIB_DIR/otp.py" --version >/dev/null 2>&1      # and the program there runs at all
}
upgrade_keep_old() {
    [[ -n "$DRY_RUN" || ! -f "$LIB_DIR/otp.py" ]] && return 0
    rm -rf "$UPGRADE_OLD"
    mkdir -p -m 0700 "$UPGRADE_OLD" || return 0
    cp -p "$LIB_DIR/otp.py" "$UPGRADE_OLD/otp.py" || { rm -rf "$UPGRADE_OLD"; return 0; }
    # Never a reason to stop the upgrade: a copy that cannot be made (a full disk) is none.
    if [[ -d "$LIB_DIR/deploy" ]]; then cp -rp "$LIB_DIR/deploy" "$UPGRADE_OLD/deploy" || { rm -rf "$UPGRADE_OLD"; return 0; }; fi
    if [[ -f "$LIB_DIR/CHANGELOG.md" ]]; then cp -p "$LIB_DIR/CHANGELOG.md" "$UPGRADE_OLD/CHANGELOG.md" || true; fi
    if [[ -f "$UNIT_FILE" ]]; then cp -p "$UNIT_FILE" "$UPGRADE_OLD/otp.service" || { rm -rf "$UPGRADE_OLD"; return 0; }; fi
    if [[ -d "$WEB_DIR" && ! -L "$WEB_DIR" ]]; then cp -rp "$WEB_DIR" "$UPGRADE_OLD/web" || { rm -rf "$UPGRADE_OLD"; return 0; }; fi
    touch "$UPGRADE_OLD/complete" || rm -rf "$UPGRADE_OLD"
    return 0
}
upgrade_put_old_back() {
    [[ -f "$UPGRADE_OLD/complete" ]] || return 1
    warn "the version before is put back: its program, deploy/ and pages"
    install -m 0755 "$UPGRADE_OLD/otp.py" "$LIB_DIR/otp.py" || return 1
    if [[ -d "$UPGRADE_OLD/deploy" ]]; then rm -rf "$LIB_DIR/deploy"; cp -rp "$UPGRADE_OLD/deploy" "$LIB_DIR/deploy"; fi
    if [[ -f "$UPGRADE_OLD/CHANGELOG.md" ]]; then cp -p "$UPGRADE_OLD/CHANGELOG.md" "$LIB_DIR/CHANGELOG.md" || true; fi
    # root's helpers as that version had them, its unit (and systemd told), its pages
    local f
    for f in otp_web.py otp_upgrade.py otp-vip-check; do
        if [[ -f "$LIB_DIR/deploy/$f" && -f "$LIB_DIR/$f" ]]; then install -m 0755 "$LIB_DIR/deploy/$f" "$LIB_DIR/$f" || true; fi
    done
    if [[ -f "$UPGRADE_OLD/otp.service" ]]; then
        install -m 0644 "$UPGRADE_OLD/otp.service" "$UNIT_FILE" || true
        systemctl daemon-reload >/dev/null 2>&1 || true
    fi
    if [[ -d "$UPGRADE_OLD/web" ]]; then
        rm -rf "$WEB_DIR"; cp -rp "$UPGRADE_OLD/web" "$WEB_DIR"
        if command -v restorecon >/dev/null 2>&1; then restorecon -R "$WEB_DIR" >/dev/null 2>&1 || true; fi
    fi
    return 0
}

install_colour() {      # colorama: the command line in colour, as isemon's
    # Nothing needs it - without it otp writes the same escape sequences
    # itself - so it is offered and never insisted on.
    if python3 -c 'import colorama' 2>/dev/null; then
        good "python3-colorama is here - the command line is in colour"
        return 0
    fi
    if [[ "$PKG" == "dnf" ]]; then
        run dnf install -y python3-colorama >/dev/null 2>&1 || true
    elif [[ "$PKG" == "apt" ]]; then
        run apt-get install -y python3-colorama >/dev/null 2>&1 || true
    fi
    # Not in the distribution's own repositories (on RHEL 9 it is EPEL's):
    # pip, where there is one, for the system Python.
    if ! python3 -c 'import colorama' 2>/dev/null && python3 -m pip --version >/dev/null 2>&1; then
        run python3 -m pip install --quiet colorama >/dev/null 2>&1 || true
    fi
    if [[ -n "$DRY_RUN" ]] || python3 -c 'import colorama' 2>/dev/null; then
        good "python3-colorama installed - the command line is in colour"
    else
        note "python3-colorama is not available; colour is written by hand instead,"
        note "which works on this terminal and is the only difference."
    fi
}

install_db_drivers() {
    # The engine in use too (1.0.206): moved to PostgreSQL from the pages and
    # upgraded without --with-db, its pg_dump never came - the nightly dumps
    # quietly became the portable copies.
    local inuse0=""
    inuse0="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("db_engine") or "")' \
              "$CONFIG_DIR/config.json" 2>/dev/null || true)"
    [[ -n "$WITH_DB" || "$inuse0" == postgres || "$inuse0" == mariadb ]] || return 0
    step "Database drivers"
    local want=()
    case "$WITH_DB" in
        mariadb|mysql) want=("pymysql:python3-PyMySQL:PyMySQL");;
        postgres|postgresql) want=("psycopg2:python3-psycopg2:psycopg2-binary");;
        both) want=("pymysql:python3-PyMySQL:PyMySQL" "psycopg2:python3-psycopg2:psycopg2-binary");;
    esac
    local one mod pkg pipname
    for one in "${want[@]}"; do
        IFS=: read -r mod pkg pipname <<< "$one"
        if "${OTP_PY:-python3}" -c "import $mod" 2>/dev/null; then good "$mod is already here"; continue; fi
        if [[ "$PKG" == "dnf" ]]; then run dnf install -y "$pkg" || true
        elif [[ "$PKG" == "apt" ]]; then run apt-get install -y "${pkg,,}" || true; fi
        python3 -c "import $mod" 2>/dev/null || run pip3 install $(pip3 install --help 2>/dev/null | grep -q -- --break-system-packages && echo --break-system-packages) "$pipname" || true
        python3 -c "import $mod" 2>/dev/null && good "$mod installed" || warn "$mod could not be installed"
    done
    # The engine's own programs, for the nightly dumps and for putting one
    # back (Settings -> The database -> The dumps it keeps). The clients
    # only, never a server.
    # Only the client of the engine actually in use (the config file says
    # which): --with-db both is for the drivers, so that the pages can move
    # to either - it is not a reason to put the MariaDB client on a machine
    # that runs on PostgreSQL. Switch engines and run --upgrade again, and
    # the other one's client comes. (1.0.11)
    local tools=() inuse=""
    inuse="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("db_engine") or "")' \
             "$CONFIG_DIR/config.json" 2>/dev/null || true)"
    case "$inuse" in
        mariadb) tools=("mariadb-dump:mariadb:mariadb-client");;
        postgres) tools=("pg_dump:postgresql:postgresql-client");;
        *) case "$WITH_DB" in
               mariadb|mysql) tools=("mariadb-dump:mariadb:mariadb-client");;
               postgres|postgresql) tools=("pg_dump:postgresql:postgresql-client");;
           esac;;
    esac
    local bin rpm deb
    for one in "${tools[@]}"; do
        IFS=: read -r bin rpm deb <<< "$one"
        if command -v "$bin" >/dev/null || { [[ "$bin" == mariadb-dump ]] && command -v mysqldump >/dev/null; }; then
            good "$bin is already here"; continue
        fi
        if [[ "$PKG" == "dnf" ]]; then run dnf install -y "$rpm" || true
        elif [[ "$PKG" == "apt" ]]; then run apt-get install -y "$deb" || true; fi
        command -v "$bin" >/dev/null && good "$bin installed (for the dumps)" \
            || warn "$bin could not be installed: the nightly dump is a portable copy instead"
    done
}

# PostgreSQL's settings that take effect only at its start (shared_buffers
# above all): the pages may restart it - restart, nothing else, and only a
# postgresql*.service - when a full admin asks, as on isemon. Taken away
# with --no-db-restart; the pages then show the command to run instead.
install_db_restart() {
    local rules="/etc/polkit-1/rules.d/49-otp-database.rules"
    local mark="$CONFIG_DIR/may-restart-database"
    # Remembered where only root writes (1.0.94): every later upgrade - the
    # pages' own among them - wrote the rule back.
    local forbid="/etc/polkit-1/rules.d/.otp-no-db-restart"
    if [[ -n "$DB_RESTART_AGAIN" ]]; then
        [[ -e "$forbid" ]] && run rm -f "$forbid"
    elif [[ -e "$forbid" ]]; then
        NO_DB_RESTART="yes"
    fi
    if [[ -n "$NO_DB_RESTART" ]]; then
        [[ -e "$rules" || -e "$mark" ]] && { run rm -f "$rules" "$mark"; good "the pages may no longer restart the database server"; }
        if [[ -d /etc/polkit-1/rules.d && ! -e "$forbid" && -z "$DRY_RUN" ]]; then
            printf 'install.sh --no-db-restart; install.sh --db-restart allows it again\n' > "$forbid"
        fi
        return 0
    fi
    [[ -d /etc/polkit-1/rules.d ]] || { note "no polkit here: the pages show the command to restart PostgreSQL instead"; return 0; }
    write_file "$rules" 0644 <<EOR
// Written by otp's install.sh (1.0.10).
//
// The otp service account may RESTART a PostgreSQL that runs on this
// machine - restart it, and nothing else: not stop it, not start it, not
// touch any other service. Settings -> The database tunes the server for
// its machine, and some of PostgreSQL's settings (shared_buffers, the one
// that matters most) take effect only when it is next started; this is what
// lets the pages finish the job when a full admin asks them to.
//
// Take it away with  install.sh --upgrade --no-db-restart  (or delete this
// file and $mark).
polkit.addRule(function (action, subject) {
    if (action.id === "org.freedesktop.systemd1.manage-units" &&
        subject.user === "$SERVICE_USER") {
        var unit = action.lookup("unit") || "";
        var verb = action.lookup("verb") || "";
        if (verb === "restart" &&
            /^postgresql(-[0-9]+)?(@[A-Za-z0-9_.-]+)?\.service\$/.test(unit)) {
            return polkit.Result.YES;
        }
    }
});
EOR
    printf 'polkit rule %s\n' "$rules" | write_file "$mark" 0644
    good "the pages may restart PostgreSQL on this machine for its tuning (--no-db-restart to forbid)"
}

# The administration's big bodies - a database put back, a new version - go
# to a place of their own where nginx asks the daemon whether a full
# administrator sends them before it reads a byte (1.0.98, auth_request):
# 4 GB was taken on anybody's say-so within the admin networks, and written
# to disk before PHP could refuse it. Everything else on the page is held to
# 32 MB. Put into the file that is there, if nginx has auth_request; nginx
# asked first, and the file put back as it was if it does not take it.
nginx_upload_guard() {
    [[ -f "$NGINX_CONF" && -z "$DRY_RUN" ]] || return 0
    if grep -q 'location = /admin/upload/' "$NGINX_CONF"; then
        FACT_NGINX_GUARD=ok
        # A backup from another machine put back goes this way too (1.0.136):
        # left out, it was refused at 32 MB.
        if grep -q 'api=(db-restore|upgrade-package)(&|\$)' "$NGINX_CONF"; then
            local bak0="$NGINX_BAK_DIR/otp.conf.before-rbackup-upload.$(date +%Y%m%d%H%M%S)"
            mkdir -p "$NGINX_BAK_DIR"; cp -a "$NGINX_CONF" "$bak0"
            sed -i 's/api=(db-restore|upgrade-package)(&|\$)/api=(db-restore|upgrade-package|rbackup-upload)(\&|$)/' "$NGINX_CONF"
            if nginx -t >/dev/null 2>&1; then
                systemctl reload nginx >/dev/null 2>&1 || true
                good "nginx takes a backup from another machine through the guarded upload too"
            else
                cp -a "$bak0" "$NGINX_CONF"
            fi
        fi
        return 0
    fi
    if ! nginx -V 2>&1 | grep -q -- '--with-http_auth_request_module'; then
        # Without the question first, nobody may send 4 GB (1.0.149): nginx
        # wrote whatever anybody on the allow list sent to its disk - the
        # database's disk - before the page could refuse it.
        if grep -q 'client_max_body_size 4g;' "$NGINX_CONF"; then
            local bak1="$NGINX_BAK_DIR/otp.conf.before-upload-limit.$(date +%Y%m%d%H%M%S)"
            mkdir -p "$NGINX_BAK_DIR"; cp -a "$NGINX_CONF" "$bak1"
            sed -i 's/client_max_body_size 4g;/client_max_body_size 32m;/' "$NGINX_CONF"
            if nginx -t >/dev/null 2>&1; then
                systemctl reload nginx >/dev/null 2>&1 || true
            else
                cp -a "$bak1" "$NGINX_CONF"
            fi
        fi
        note "nginx has no auth_request here: files over 32 MB (a database put back, a package) are not taken by the pages - put them in with otp --restore / --upgrade on the server"
        return 0
    fi
    local bak="$NGINX_BAK_DIR/otp.conf.before-upload-guard.$(date +%Y%m%d%H%M%S)"
    mkdir -p "$NGINX_BAK_DIR"; cp -a "$NGINX_CONF" "$bak"
    python3 - "$NGINX_CONF" <<'PY'
import re, sys
p = sys.argv[1]
text = open(p).read()
done = 0
def one(m):
    global done
    pad, body = m.group(1), m.group(2)
    sock = re.search(r'fastcgi_pass\s+([^;]+);', body)
    if not sock or 'client_max_body_size' not in body:
        return m.group(0)
    inner = pad + '    '
    small = re.sub(r'client_max_body_size\s+\S+;', 'client_max_body_size 32m;', body)
    upload = (inner + '# Only these two, and only once nginx has asked whether a full\n' +
              inner + '# administrator signed in sends them (otp 1.0.98).\n' +
              inner + 'if ($args !~ "(^|&)api=(db-restore|upgrade-package|rbackup-upload)(&|$)") { return 404; }\n' +
              body + inner + 'auth_request /admin-upload-who;\n' +
              inner + 'error_page 401 403 = @admin-upload-refused;\n')
    who = (inner + 'internal;\n' + inner + 'fastcgi_pass   %s;\n' % sock.group(1) +
           inner + 'fastcgi_param  SCRIPT_FILENAME $document_root/admin/index.php;\n' +
           inner + 'fastcgi_param  HTTPS on;\n' + inner + 'include        fastcgi_params;\n' +
           inner + 'fastcgi_param  OTP_AUTH_ONLY 1;\n' + inner + 'fastcgi_pass_request_body off;\n' +
           inner + 'fastcgi_param  CONTENT_LENGTH "";\n' + inner + 'fastcgi_read_timeout 15s;\n' +
           inner + '# The question never reads the body: its size is not this one\'s to judge.\n' +
           inner + 'client_max_body_size 0;\n')
    refused = inner + 'default_type application/json;\n' + inner + \
        'return 401 \'{"ok": false, "error": "only a full administrator signed in may send that - sign in again"}\';\n'
    done += 1
    return ('%slocation = /admin/ {\n%s%s}\n\n%slocation = /admin/upload/ {\n%s%s}\n%slocation = /admin-upload-who {\n%s%s}\n'
            '%slocation @admin-upload-refused {\n%s%s}\n' % (pad, small, pad, pad, upload, pad, pad, who, pad,
                                                           pad, refused, pad))
text = re.sub(r'(?ms)^([ \t]*)location = /admin/ \{\n(.*?)^\1\}\n', one, text)
open(p, 'w').write(text)
print(done)
PY
    if nginx -t >/dev/null 2>&1; then
        FACT_NGINX_GUARD=ok
        good "nginx asks who sends a database or a new version before it takes the file (copy: $bak)"
        # Read again now (1.0.103): restarted before the guard was added, nginx
        # answered /admin/upload/ with 404 until something else reloaded it.
        run systemctl reload nginx || warn "nginx could not be reloaded - systemctl reload nginx"
    else
        cp -a "$bak" "$NGINX_CONF"
        FACT_NGINX_GUARD=failed
        warn "nginx did not take the guard for big uploads, so $NGINX_CONF is as it was"
    fi
}

open_firewall() {
    step "The firewall"
    if ! command -v firewall-cmd >/dev/null || ! systemctl is-active --quiet firewalld; then
        warn "firewalld is not running here, so nothing was opened or narrowed."
        FACT_FIREWALL=none
        note "Whatever filters this machine must let through: TCP 443 (and 80) to the pages,"
        note "UDP 1812 and 1813 from the VPN concentrators${RADIUS_FROM:+ ($RADIUS_FROM)}."
        return 0
    fi
    if [[ -n "$WITH_WEB" ]]; then
        run firewall-cmd --permanent --add-service=https >/dev/null 2>&1 || true
        run firewall-cmd --permanent --add-service=http >/dev/null 2>&1 || true
        good "https (and http, which only sends to https) are open"
    fi
    FACT_FIREWALL=firewalld
    if [[ -n "$RADIUS_FROM" ]]; then
        IFS=',' read -r -a srcs <<< "$RADIUS_FROM"
        for one in "${srcs[@]}"; do
            one="$(echo "$one" | xargs)"; [[ -z "$one" ]] && continue
            # this machine's own packets never meet the firewall
            [[ "$one" == 127.* || "$one" == "::1" || "$one" == "::1/128" ]] && continue
            for port in 1812 1813; do
                run firewall-cmd --permanent --add-rich-rule="rule family=$( [[ "$one" == *:* ]] && echo ipv6 || echo ipv4 ) source address=$one port port=$port protocol=udp accept" >/dev/null 2>&1 || true
            done
        done
        good "RADIUS (UDP 1812, 1813) is open to: $RADIUS_FROM"
    else
        run firewall-cmd --permanent --add-port=1812/udp >/dev/null 2>&1 || true
        run firewall-cmd --permanent --add-port=1813/udp >/dev/null 2>&1 || true
        warn "RADIUS (UDP 1812, 1813) is open to anybody: --radius-from narrows it."
        note "otp answers nothing but its clients either way."
    fi
    run firewall-cmd --reload >/dev/null 2>&1 || true
}

# ===========================================================================
# An upgrade: the program, the pages, PHP - and nothing else
# ===========================================================================

# ---------------------------------------------------------------------------
# From opt to otp (1.0.37). Up to 1.0.36 this program was installed as "opt":
# /usr/local/lib/opt, /var/lib/opt, /etc/opt-otp, opt.service, the accounts
# opt, opt-web and opt-www. All of it is renamed here, once; the databases'
# own names are renamed by  otp --rename-from-opt  further on.
# ---------------------------------------------------------------------------
MIGRATED=""
migrate_from_opt() {
    local old_lib=/usr/local/lib/opt
    [[ -f "$old_lib/opt.py" || -f /etc/systemd/system/opt.service || -d /var/lib/opt || -d /etc/opt-otp ]] || return 0
    step "From opt to otp - the new name, everywhere"
    if [[ -n "$DRY_RUN" ]]; then
        note "[would rename] opt.service, /usr/local/lib/opt, /var/lib/opt, /etc/opt-otp, /var/log/opt, /var/www/opt, the accounts opt, opt-web, opt-www, and the database's names"
        MIGRATED=yes
        return 0
    fi
    [[ -d /var/lib/opt && -d "$STATE_DIR" ]] && fail "both /var/lib/opt and $STATE_DIR are here: look at them and keep one before running this again"
    [[ -d /etc/opt-otp && -d "$CONFIG_DIR" && -n "$(ls -A "$CONFIG_DIR" 2>/dev/null)" ]] && fail "both /etc/opt-otp and $CONFIG_DIR are here: keep one before running this again"
    local u
    for u in opt.service opt-upgrade.path opt-upgrade.service; do
        systemctl stop "$u" >/dev/null 2>&1 || true
        systemctl disable "$u" >/dev/null 2>&1 || true
    done
    rm -f /etc/systemd/system/opt.service /etc/systemd/system/opt-upgrade.path /etc/systemd/system/opt-upgrade.service
    systemctl daemon-reload >/dev/null 2>&1 || true
    good "opt.service is stopped and gone; otp.service takes its place"
    # The accounts: renamed, so every file keeps its owner (the numbers stay).
    # Nothing may run as them meanwhile: php-fpm runs the pages as opt-www,
    # and is started again with the new pool further on.
    for u in $(php_fpm_units); do systemctl stop "$u" >/dev/null 2>&1 || true; done
    if id opt >/dev/null 2>&1 && ! id "$SERVICE_USER" >/dev/null 2>&1; then
        usermod -l "$SERVICE_USER" opt || fail "the account opt could not be renamed - is something still running as it?  ps -u opt"
        getent group opt >/dev/null && ! getent group "$SERVICE_USER" >/dev/null && groupmod -n "$SERVICE_USER" opt
        usermod -d "$STATE_DIR" "$SERVICE_USER" >/dev/null 2>&1 || true
        good "the account opt is now $SERVICE_USER"
    fi
    if getent group opt-web >/dev/null && ! getent group "$WEB_GROUP" >/dev/null; then
        groupmod -n "$WEB_GROUP" opt-web
        good "the group opt-web is now $WEB_GROUP"
    fi
    if id opt-www >/dev/null 2>&1 && ! id "$POOL_USER" >/dev/null 2>&1; then
        usermod -l "$POOL_USER" opt-www || fail "the account opt-www could not be renamed - is something still running as it?  ps -u opt-www"
        getent group opt-www >/dev/null && ! getent group "$POOL_USER" >/dev/null && groupmod -n "$POOL_USER" opt-www
        usermod -d "$WEB_DIR" "$POOL_USER" >/dev/null 2>&1 || true
        good "the account opt-www is now $POOL_USER"
    fi
    # The folders.
    if [[ -d /var/lib/opt ]]; then
        mv /var/lib/opt "$STATE_DIR"
        local x
        for x in "" -wal -shm; do
            [[ -f "$STATE_DIR/opt.db$x" ]] && mv "$STATE_DIR/opt.db$x" "$STATE_DIR/otp.db$x"
        done
        rm -f "$STATE_DIR/opt.lock"
        good "/var/lib/opt is now $STATE_DIR"
    fi
    if [[ -d /var/log/opt ]]; then
        if [[ -d "$LOG_DIR" ]]; then cp -a /var/log/opt/. "$LOG_DIR"/ && rm -rf /var/log/opt; else mv /var/log/opt "$LOG_DIR"; fi
        local f
        for f in "$LOG_DIR"/opt.log*; do [[ -e "$f" ]] && mv "$f" "$LOG_DIR/otp.log${f#"$LOG_DIR"/opt.log}"; done
        good "/var/log/opt is now $LOG_DIR"
    fi
    if [[ -d /etc/opt-otp ]]; then
        if [[ -d "$CONFIG_DIR" ]]; then rmdir "$CONFIG_DIR"; fi
        mv /etc/opt-otp "$CONFIG_DIR"
        [[ -f "$CONFIG_DIR/config.json" ]] && sed -i 's#/etc/opt-otp/#/etc/otp/#g' "$CONFIG_DIR/config.json"
        rm -f "$CONFIG_DIR/may-restart-database"
        good "/etc/opt-otp is now $CONFIG_DIR"
    fi
    # The program, the pages and what was around them go; this version's come in.
    rm -f /usr/local/bin/opt
    [[ "$(readlink /usr/local/bin/otp 2>/dev/null || true)" == "$old_lib/opt.py" ]] && rm -f /usr/local/bin/otp
    rm -rf "$old_lib" /var/www/opt
    rm -f /etc/logrotate.d/opt /etc/polkit-1/rules.d/49-opt-database.rules
    rm -f /etc/php-fpm.d/opt.conf /etc/php/*/fpm/pool.d/opt.conf
    if [[ -f /etc/nginx/conf.d/opt.conf ]]; then
        if [[ ! -f "$NGINX_CONF" ]]; then
            # The administrator's file, with its host name and allow lists,
            # under the new name and pointing at the new places.
            sed -e 's#/var/www/opt\b#/var/www/otp#g' -e 's#/run/php-fpm/opt\.sock#/run/php-fpm/otp.sock#g' \
                -e 's#/run/php/opt\.sock#/run/php/otp.sock#g' -e 's#/var/log/nginx/opt-#/var/log/nginx/otp-#g' \
                -e 's#opt_login#otp_login#g' -e 's#opt_all#otp_all#g' -e 's#shared:OPT:#shared:OTP:#g' \
                -e 's#(opt [0-9.]*)#(otp)#g' \
                /etc/nginx/conf.d/opt.conf > "$NGINX_CONF"
        fi
        mv /etc/nginx/conf.d/opt.conf /etc/nginx/opt.conf.before-otp
        # The certificate and its key, under the new names too.
        local ext
        for ext in pem key; do
            if [[ -f "$CERT_DIR/opt.$ext" && ! -f "$CERT_DIR/otp.$ext" ]]; then
                mv "$CERT_DIR/opt.$ext" "$CERT_DIR/otp.$ext"
            fi
        done
        sed -i -e "s#$CERT_DIR/opt\.pem#$CERT_DIR/otp.pem#g" -e "s#$CERT_DIR/opt\.key#$CERT_DIR/otp.key#g" "$NGINX_CONF"
        good "nginx: /etc/nginx/conf.d/opt.conf is now $NGINX_CONF (the old one is /etc/nginx/opt.conf.before-otp)"
    fi
    MIGRATED=yes
    DO_UPGRADE=yes
}

# The programs backups to another machine use (1.0.109): ssh, sftp and scp for
# SFTP and SCP, smbclient for a Windows or Samba share. Best effort: without
# them those destinations say what is missing, everything else works.
install_backup_tools() {
    local opt=()
    { command -v ssh >/dev/null && command -v sftp >/dev/null && command -v ssh-keygen >/dev/null; } \
        || opt+=("openssh-clients")
    command -v smbclient >/dev/null || opt+=("samba-client")
    ((${#opt[@]})) || return 0
    [[ -n "$DRY_RUN" ]] && { say "would install, for backups: ${opt[*]}"; return 0; }
    if [[ "$PKG" == "dnf" ]]; then
        dnf install -y "${opt[@]}" >/dev/null 2>&1 \
            && good "for backups to SFTP, SCP and SMB: ${opt[*]}" \
            || warn "for backups to SFTP, SCP and SMB, install by hand: dnf install ${opt[*]}"
    elif [[ "$PKG" == "apt" ]]; then
        local deb=()
        for p in "${opt[@]}"; do [[ "$p" == "openssh-clients" ]] && deb+=("openssh-client") || deb+=("smbclient"); done
        apt-get install -y "${deb[@]}" >/dev/null 2>&1 || warn "for backups: apt-get install ${deb[*]}"
    fi
}

# The clock (1.0.122): codes from the app are worked out from it, so chrony
# is put in and started on a fresh install and on every upgrade, wherever it
# is missing or stopped. Its own /etc/chrony.conf (AlmaLinux's pool) is used
# as it is; Settings → Time sets other servers when asked.
install_time_tools() {
    local unit=chronyd
    [[ "$PKG" == "apt" ]] && unit=chrony
    if ! command -v chronyd >/dev/null && ! command -v chronyc >/dev/null; then
        if [[ -n "$DRY_RUN" ]]; then say "would install chrony (the clock)"; return 0; fi
        if [[ "$PKG" == "dnf" ]]; then
            dnf install -y chrony >/dev/null 2>&1 || { warn "chrony could not be installed: dnf install chrony - codes from the app depend on the clock"; return 0; }
        elif [[ "$PKG" == "apt" ]]; then
            apt-get install -y chrony >/dev/null 2>&1 || { warn "chrony could not be installed: apt-get install chrony"; return 0; }
        else
            warn "install chrony by hand - codes from the app depend on the clock"; return 0
        fi
        good "chrony installed (the clock)"
    fi
    [[ -n "$DRY_RUN" ]] && return 0
    # Another time daemon would fight it.
    if systemctl is-active --quiet systemd-timesyncd 2>/dev/null; then
        systemctl disable --now systemd-timesyncd >/dev/null 2>&1 || true
        note "systemd-timesyncd stopped: chrony keeps the clock"
    fi
    if ! systemctl is-enabled --quiet "$unit" 2>/dev/null || ! systemctl is-active --quiet "$unit" 2>/dev/null; then
        systemctl enable --now "$unit" >/dev/null 2>&1 \
            && good "chrony started and enabled ($unit)" \
            || warn "chrony could not be started: systemctl enable --now $unit"
    fi
    timedatectl set-ntp true >/dev/null 2>&1 || true
    if ! grep -Eq '^[[:space:]]*(server|pool|peer|sourcedir)[[:space:]]' /etc/chrony.conf /etc/chrony/chrony.conf 2>/dev/null; then
        warn "chrony has no time server: set them in Settings → Time (or in /etc/chrony.conf)"
    fi
}

# The otp console at login (1.0.130): root signing in at the console or over
# SSH lands in `otp --console`; q leaves it for the shell. On unless switched
# off (`otp --console-at-login off`), which an upgrade leaves as it is.
install_console() {
    if [[ -n "$DRY_RUN" ]]; then note "[would write] /etc/profile.d/zz-otp-console.sh"; return 0; fi
    install -m 0644 "$SOURCE_DIR/deploy/otp-console-login.sh" /etc/profile.d/zz-otp-console.sh
    # The choice is kept in /etc itself (1.0.136), where only root writes -
    # in /etc/otp the otp account could have put a link or a pipe there for
    # root to follow. The old file's word is carried over once, read only
    # when it is a plain file, and the old file taken away.
    local flag=/etc/otp-console-login old=/etc/otp/console-login word=""
    if [[ -f "$old" && ! -L "$old" ]]; then
        word="$(head -c 8 "$old" 2>/dev/null | tr -cd 'onf')"
    fi
    [[ -L "$old" || -e "$old" ]] && rm -f "$old"
    if [[ -L "$flag" ]]; then rm -f "$flag"; fi
    if [[ ! -f "$flag" ]]; then
        [[ "$word" == "off" ]] || word="on"
        printf '%s\n' "$word" > "$flag"
        chmod 0644 "$flag"
    fi
    good "the otp console at login: $(head -c 4 "$flag") (otp --console-at-login on|off)"
}

migrate_from_opt

if [[ -n "$DO_UPGRADE" ]]; then
    step "Upgrading otp to $VERSION"
    id "$SERVICE_USER" >/dev/null 2>&1 || fail "otp is not installed here; run this without --upgrade"
    # How far it is, for the pages (1.0.299): from the pages the root helper has said step 1 (the
    # package checked) already; the steps of an upgrade counted as they will come.
    UPG_ID="$(upg_clean "${OTP_UPGRADE_ID:-cli-$(date +%s)}")"
    UPG_BY="${OTP_UPGRADE_BY:-${SUDO_USER:-root} on the command line}"
    UPG_STARTED="${OTP_UPGRADE_STARTED:-}"
    [[ "$UPG_STARTED" =~ ^[0-9]{9,11}$ ]] || UPG_STARTED="$(date +%s)"
    UPG_FROM="$("$LIB_DIR/python" "$LIB_DIR/otp.py" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
    if [[ -n "$UPG_FROM" && "$UPG_FROM" != "$VERSION" && \
          "$(printf '%s\n%s\n' "$UPG_FROM" "$VERSION" | sort -V | head -n 1 || true)" == "$VERSION" ]]; then
        UPG_DOWN=true
    fi
    UPG_NODE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("node_name") or "")' \
                "$CONFIG_DIR/config.json" 2>/dev/null || true)"
    [[ -n "$UPG_NODE" ]] || UPG_NODE="$(hostname -s 2>/dev/null || true)"
    UPG_PART=1
    if [[ -n "${OTP_UPGRADE_FROM_PAGES:-}" ]]; then UPG_PART=2; fi
    UPG_WORDS="Upgrading otp to $VERSION"
    upg_db="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("db_engine") or "")' \
              "$CONFIG_DIR/config.json" 2>/dev/null || true)"
    # The daemon, Python, the service restarting, Done, To be done by hand - and what may come too.
    UPG_PARTS=$((UPG_PART + 5))
    if [[ -n "$WITH_DB" || "$upg_db" == postgres || "$upg_db" == mariadb ]]; then UPG_PARTS=$((UPG_PARTS + 1)); fi
    if [[ -n "$MIGRATED" ]]; then UPG_PARTS=$((UPG_PARTS + 1)); fi
    if [[ -n "$WITH_WEB" && ( -e "$NGINX_CONF" || -d "$WEB_DIR" ) ]]; then UPG_PARTS=$((UPG_PARTS + 2)); fi
    UPG_AFTER="${UPG_FROM:+otp $UPG_FROM runs as it did}"
    UPG_TELL=yes
    upgrade_tell running
    trap 'upgrade_told_end $?' EXIT
    trap 'exit 130' INT
    trap 'exit 129' HUP
    trap 'exit 143' TERM
    install_backup_tools
    install_time_tools
    install_console
    # This node out of service while it is done (1.0.37): the balancer and
    # the VPN go to the other node first, not after a request has gone
    # unanswered. Asked for on the pages, the daemon has done it already.
    MAINT_BY_US=""
    if [[ -z "${OTP_UPGRADE_FROM_PAGES:-}" && -z "$DRY_RUN" ]] && systemctl is-active --quiet otp.service; then
        if as_otp --maintenance status >/dev/null 2>&1; then
            if as_otp --maintenance on --why "install.sh --upgrade to $VERSION" >/dev/null 2>&1; then
                MAINT_BY_US=yes
                good "this node is in maintenance while it is upgraded"
                if [[ "$(as_otp --ha-status --json 2>/dev/null | python3 -c 'import json,sys
try:
    print(sum(1 for n in json.load(sys.stdin).get("nodes", []) if n.get("alive")))
except Exception:
    print(0)' 2>/dev/null)" -gt 1 ]]; then
                    say "waiting 20 s for the load balancer and the VPN to notice"
                    sleep 20
                fi
            fi
        fi
    fi
    # Whatever stops the upgrade from here on (1.0.44): the daemon is started
    # again and the node comes back into service, rather than staying out
    # with half of it done.
    UPGRADE_STAGE=started
    upgrade_rescue() {
        local rc=${1:-$?}
        [[ "${UPGRADE_STAGE:-}" == started && $rc -ne 0 && -z "$DRY_RUN" ]] || return 0
        warn "the upgrade stopped half way (exit $rc); the daemon is started again as it is"
        systemctl restart otp.service >/dev/null 2>&1 || true
        UPG_AFTER="otp.service was started again as it is"
        # The new program in place and not staying up (1.0.287): the version before, as it was.
        if [[ "${UPGRADE_PROGRAM:-}" == new ]] && ! otp_stays_up && upgrade_put_old_back; then
            systemctl restart otp.service >/dev/null 2>&1 || true
            UPG_AFTER="the version before was put back"
            if otp_stays_up; then
                warn "the version before runs again - look at what stopped the new one (journalctl -u otp)"
                UPG_AFTER="otp ${UPG_FROM:-of before} runs again"
            fi
        fi
        if [[ -n "$MAINT_BY_US" ]]; then
            sleep 3
            if as_otp --maintenance off >/dev/null 2>&1; then
                warn "this node is back in service - look at what stopped the upgrade"
            fi
        fi
        # Never a failure of its own (1.0.303): under set -e a maintenance that would not go off
        # ended the EXIT trap here - the pages' file stayed "running" for 30 min.
        return 0
    }
    # The pages told the end after the rescue (1.0.299): what runs then.
    trap 'upg_rc=$?; upgrade_rescue "$upg_rc" || true; upgrade_told_end "$upg_rc" || true' EXIT
    # Stopped by a signal (1.0.146) - Ctrl-C, a hang-up, otp_upgrade.py's TERM
    # at its deadline - the exit status was 0 and the rescue did nothing:
    # the node stayed in maintenance.
    trap 'exit 130' INT
    trap 'exit 129' HUP
    trap 'exit 143' TERM
    # A machine installed without the pages is upgraded without them
    # (1.0.44): --upgrade from the pages cannot say --no-web.
    if [[ -n "$WITH_WEB" && ! -e "$NGINX_CONF" && ! -d "$WEB_DIR" ]]; then
        WITH_WEB=""
        note "no pages were installed here (no $NGINX_CONF, no $WEB_DIR): the daemon alone is upgraded"
    fi
    upgrade_keep_old
    UPGRADE_PROGRAM=new
    install_program
    install_db_drivers
    if [[ -n "$MIGRATED" ]]; then
        step "The database's names"
        if [[ -n "$DRY_RUN" ]]; then
            note "[would run] otp --rename-from-opt"
        else
            OTP_CONFIG="$CONFIG_FILE" "$LIB_DIR/python" "$LIB_DIR/otp.py" --rename-from-opt \
                || warn "the database's names could not all be changed; it goes on under the old ones"
            # Not through a link (1.0.94): only the file itself, as it is.
            [[ -f "$CONFIG_FILE" && ! -L "$CONFIG_FILE" ]] && chown -h root:"$SERVICE_USER" "$CONFIG_FILE" 2>/dev/null || true
        fi
    fi
    install_db_restart
    install_colour
    if [[ -n "$WITH_WEB" ]]; then
        ensure_php
        install_pages
    else
        # A node without the pages needs otp's module all the same (1.0.375): PostgreSQL reads
        # the cluster's certificates by it - put in only with the pages, a --no-web node kept the
        # one it was installed with, and replication over TLS stopped under enforcing.
        selinux_module
    fi
    # Its own step for the pages (1.0.299): the daemon, and so these pages' API, restart now.
    UPG_PART=$((UPG_PART + 1)); UPG_WORDS="The service restarts"; upgrade_tell running
    root_facts_write
    restart_daemon
    UPGRADE_STAGE=done
    [[ -z "$DRY_RUN" ]] && rm -rf "$UPGRADE_OLD"
    if [[ -n "$MAINT_BY_US" ]]; then
        sleep 3
        if as_otp --status >/dev/null 2>&1; then
            as_otp --maintenance off >/dev/null 2>&1 && good "this node is back in service"
        else
            warn "this node stays in maintenance: it does not answer as it should. When it does:  otp --maintenance off"
        fi
    fi
    step "Done"
    as_otp --status || true
    after_says
    exit 0
fi

# ===========================================================================
# A fresh install
# ===========================================================================
step "Looking at this machine"
say "${OS_PRETTY:-unknown}"
[[ -n "$PKG" ]] || warn "I do not recognise this distribution; no packages will be installed."
python3 --version >/dev/null 2>&1 || fail "python3 is not installed"
say "$(python3 --version)"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' \
    || fail "this Python is too old; otp needs 3.8 or newer"
if ss -ulnp 2>/dev/null | grep -qE ':1812\b'; then
    who="$(ss -ulnp 2>/dev/null | sed -n '/:1812\b/s/.*users:(("\([^"]*\)".*/\1/p' | head -1 || true)"
    if [[ "$who" == "radiusd" || "$who" == "freeradius" ]]; then
        warn "FreeRADIUS ($who) holds UDP 1812. otp answers RADIUS itself and needs the port."
        if confirm "Stop and disable $who?" y; then
            run systemctl disable --now radiusd 2>/dev/null || run systemctl disable --now freeradius 2>/dev/null || true
        fi
    elif [[ -n "$who" && "$who" != "python3" ]]; then
        warn "$who holds UDP 1812; otp will not be able to listen there until it lets go"
    fi
fi

step "Packages"
need=()
command -v openssl >/dev/null || need+=("openssl")
command -v runuser >/dev/null || need+=("util-linux")
if [[ -n "$WITH_WEB" ]]; then
    command -v nginx >/dev/null || need+=("nginx")
fi
if ((${#need[@]})); then
    say "missing: ${need[*]}"
    if [[ "$PKG" == "dnf" ]]; then run dnf install -y "${need[@]}"
    elif [[ "$PKG" == "apt" ]]; then run apt-get update && run apt-get install -y "${need[@]}"
    else fail "install these by hand and run this again: ${need[*]}"; fi
else
    good "everything needed is already here"
fi
install_backup_tools
install_time_tools
install_console
install_db_drivers
install_db_restart
install_colour
# In an if, not after && (1.0.146): a function called after && runs with
# errexit off, and a failure inside it went by unnoticed.
if [[ -n "$WITH_WEB" ]]; then ensure_php; fi

step "The accounts it runs as"
getent group "$WEB_GROUP" >/dev/null || run groupadd --system "$WEB_GROUP"
if id "$SERVICE_USER" >/dev/null 2>&1; then
    good "$SERVICE_USER already exists"
else
    run useradd --system --home-dir "$STATE_DIR" --shell /sbin/nologin --comment "otp daemon" "$SERVICE_USER"
    good "made $SERVICE_USER (the daemon)"
fi
run usermod -a -G "$WEB_GROUP" "$SERVICE_USER"
if [[ -n "$WITH_WEB" ]]; then
    if ! id "$POOL_USER" >/dev/null 2>&1; then
        run useradd --system --no-create-home --home-dir "$WEB_DIR" --shell /sbin/nologin \
            --comment "otp web pages" "$POOL_USER"
        good "made $POOL_USER (the pages' php-fpm pool)"
    fi
    run usermod -a -G "$WEB_GROUP" "$POOL_USER"
    good "$POOL_USER may read the API token, through $WEB_GROUP - and nothing else of otp's"
fi

if [[ -z "$ASSUME_YES" ]]; then
    step "A few questions"
    note "Enter to keep what is in brackets."
    if [[ -n "$WITH_WEB" ]]; then
        ask SERVER_NAME "The pages' hostname"
        ask ADMIN_ALLOW "Who may reach the administration pages (CIDRs, empty = RFC 1918)"
        ask PORTAL_ALLOW "Who may reach the enrolment pages (CIDRs, empty = RFC 1918)"
    fi
    ask RADIUS_FROM "Who sends RADIUS - the VPN concentrators (CIDRs, empty = anybody)"
    ask ISEMON_TARGET "isemon's syslog receiver, host[:port][/tcp] (empty = none for now)"
    if [[ -n "$ISEMON_TARGET" ]]; then
        ask ISEMON_HOSTNAME "The name isemon files this server under" "otp"
    fi
    ask ADMIN_USER "The first account of the administration pages"
    [[ -n "$ADMIN_PASSWORD" ]] || ask_secret ADMIN_PASSWORD "Its password (empty = make one and print it)"
fi
for v in ADMIN_ALLOW PORTAL_ALLOW RADIUS_FROM; do
    [[ -n "${!v}" ]] && { cidr_list_ok "${!v}" || fail "$v takes addresses and networks, comma separated"; }
done

install_program

step "Configuration"
if [[ -L "$CONFIG_FILE" ]]; then
    fail "$CONFIG_FILE is a link - root does not write through one in a folder the otp account may change; put the file itself there (or remove the link) and run this again"
elif [[ -f "$CONFIG_FILE" ]]; then
    good "$CONFIG_FILE is already there and was left alone"
elif [[ -n "$DRY_RUN" ]]; then
    note "[would write] $CONFIG_FILE"
else
    # Made beside it and put in its place (1.0.146): /etc/otp is the otp
    # account's to write, and a link it put there for config.json was
    # followed by root - a file of root's anywhere made the otp group's.
    # Made, its owner and mode set on the open file itself, never by name
    # (1.0.147): a link put in place of the name between the steps was
    # followed by chmod and chown.
    SITE_NAME="${SITE_NAME:-${SERVER_NAME%%.*}}" python3 - "$CONFIG_DIR" "$CONFIG_FILE" "$SERVICE_USER" <<'PY'
import grp, json, os, secrets, sys
folder, final, group = sys.argv[1], sys.argv[2], sys.argv[3]
out = {'db_engine': 'sqlite', 'site_name': os.environ.get('SITE_NAME', '')}
tmp = os.path.join(folder, '.config.json.' + secrets.token_hex(6))
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
try:
    os.fchown(fd, 0, grp.getgrnam(group).gr_gid)
    os.fchmod(fd, 0o660)
    with os.fdopen(fd, 'w') as f:
        fd = None
        json.dump(out, f, indent=2, sort_keys=True)
        f.write('\n')
    os.rename(tmp, final)
except BaseException:
    if fd is not None:
        os.close(fd)
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
PY
    good "$CONFIG_FILE"
fi
note "What is saved on the pages goes into the database. Which database that is lives here."
run install -D -m 0644 "$SOURCE_DIR/deploy/config.json" "$CONFIG_DIR/config.json.example"

step "The first account"
if [[ -z "$DRY_RUN" ]]; then
    exists="$(as_otp --users --json 2>/dev/null | python3 -c 'import json,sys
want = sys.argv[1].strip().lower()
try:
    rows = json.load(sys.stdin).get("users") or []
except ValueError:
    rows = []
print("yes" if any(str(r.get("name","")).lower() == want for r in rows) else "")' "$ADMIN_USER" 2>/dev/null || true)"
    if [[ -n "$exists" ]]; then
        if [[ -n "$ADMIN_PASSWORD" ]]; then
            OTP_PASSWORD="$ADMIN_PASSWORD" as_otp --passwd "$ADMIN_USER" >/dev/null \
                && good "$ADMIN_USER already existed; its password is now the one given here"
        else
            good "$ADMIN_USER already exists and was left alone"
        fi
    else
        if [[ -z "$ADMIN_PASSWORD" ]]; then
            ADMIN_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')"
            MADE_ONE="yes"
        fi
        [[ ${#ADMIN_PASSWORD} -ge 8 ]] || fail "--admin-password needs at least eight characters"
        OTP_PASSWORD="$ADMIN_PASSWORD" as_otp --add-user "$ADMIN_USER" --role fulladmin \
            --note "made by the installer" >/dev/null || fail "the first account could not be made"
        good "$ADMIN_USER may sign in, as a full administrator"
        if [[ -n "${MADE_ONE:-}" ]]; then
            printf '\n    %sname:     %s%s\n' "$C_OK" "$ADMIN_USER" "$C_OFF"
            printf '    %spassword: %s%s\n\n' "$C_OK" "$ADMIN_PASSWORD" "$C_OFF"
            warn "Write that down now — it is not shown again."
        fi
    fi
fi

if [[ -n "$LEGACY_ROOT" ]]; then
    step "Bringing the old server over"
    [[ -d "$LEGACY_ROOT" ]] || fail "$LEGACY_ROOT is not a folder"
    # Read as root (the old files are often root's alone), written as otp.
    if [[ -n "$DRY_RUN" ]]; then
        note "[would import] $LEGACY_ROOT"
    else
        tmp="$(mktemp -d)"
        # A copy that broke off is not imported half (1.0.36).
        if cp -a "$LEGACY_ROOT"/. "$tmp/" && chown -R "$SERVICE_USER" "$tmp" && chmod -R u+rX "$tmp"; then
            as_otp --import-legacy "$tmp" || warn "the import said something went wrong; see above"
        else
            warn "$LEGACY_ROOT could not be copied whole, so nothing was imported"
        fi
        rm -rf "$tmp"
    fi
fi

step "A RADIUS client for testing from this machine"
if [[ -z "$DRY_RUN" ]]; then
    if as_otp --clients --json 2>/dev/null | python3 -c 'import json,sys
rows = json.load(sys.stdin)
import ipaddress
sys.exit(0 if any(ipaddress.ip_address("127.0.0.1") in ipaddress.ip_network(r["address"], strict=False) for r in rows) else 1)'; then
        good "there is a client for 127.0.0.1 already"
    else
        TEST_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
        OTP_SECRET="$TEST_SECRET" as_otp --add-client localhost --address 127.0.0.1 --secret - \
            --note "for radtest and the Test page, from this machine" >/dev/null
        # Its secret never printed (1.0.255): the install's output is kept in logs and
        # terminals' scrollback, and radtest's command line is shown by ps and kept in history.
        unset TEST_SECRET
        good "localhost (127.0.0.1), its secret kept in otp"
        note "try a sign-in:  otp --radtest NAME -   (the password and code are asked for; the secret is that client's)"
    fi
fi

if [[ -n "$ISEMON_TARGET" ]]; then
    as_otp --set isemon=1 --set "isemon_targets=$ISEMON_TARGET" \
        --set "isemon_hostname=${ISEMON_HOSTNAME:-otp}" >/dev/null && good "the logs go to isemon at $ISEMON_TARGET"
fi

step "The service"
root_facts_write
restart_daemon

if [[ -n "$WITH_WEB" ]]; then install_pages
# otp's SELinux module on a node without the pages too (1.0.265): its rules are not only the
# pages' - PostgreSQL reading the authorities of the encrypted link between the databases.
else selinux_module; fi
open_firewall
# Again (1.0.258): the pages, SELinux and the firewall were done after the daemon started.
root_facts_write

step "Does it work"
as_otp --status || true
if [[ -n "$WITH_WEB" && -z "$DRY_RUN" ]]; then
    code_admin="$(curl --noproxy '*' -k -s -o /dev/null -w '%{http_code}' --resolve "$SERVER_NAME:443:127.0.0.1" "https://$SERVER_NAME/admin/" || true)"
    code_multi="$(curl --noproxy '*' -k -s -o /dev/null -w '%{http_code}' --resolve "$SERVER_NAME:443:127.0.0.1" -F a=b "https://$SERVER_NAME/admin/" || true)"
    [[ "$code_admin" == "200" ]] && good "https://$SERVER_NAME/admin/ answers" || warn "https://$SERVER_NAME/admin/ answered $code_admin"
    [[ "$code_multi" == "403" ]] && good "a multipart body is refused (php2shell)" || warn "a multipart body was answered $code_multi, not 403"
    php_says
fi

step "Done"
say "The enrolment pages:      https://$SERVER_NAME/"
say "The administration pages: https://$SERVER_NAME/admin/"
say "Next: Settings -> Active Directory, Realms and Clients (or otp --help), then"
say "      otp --enroll somebody@example.cz  and  otp --radtest somebody 123456"
[[ -n "$ISEMON_TARGET" ]] && say "On the isemon machine: deploy/isemon/11-otp.conf into /etc/rsyslog.d/, and"
[[ -n "$ISEMON_TARGET" ]] && say "      Settings -> The OTP logs switched on, with RADIUS detail."
after_says
exit 0
