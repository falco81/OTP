import re
"""t_fix.py - 1.0.346: what a role sees of a token (both roles) and the keys of tokens a token administrator may
be given - each refused by the server as it comes, allowed when switched on, within its domains; the
pieces not seen never sent; the pages' pieces in place.

    python3 t_fix.py VERSION
"""
import importlib.util, inspect, json, os, shutil, subprocess, sys, tempfile, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.346'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r346_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r346', 'DROP ROLE IF EXISTS r346',
                "CREATE ROLE r346 LOGIN PASSWORD 'r346-test-pw'", 'CREATE DATABASE r346 OWNER r346'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r346',
               'db_user': 'r346', 'db_password': 'r346-test-pw', 'node_name': 'fx346', 'api_port': 29969},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx346', 'api_port': 29968}, open(D + '/config.json', 'w'))
ENV = dict(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
os.environ.update(ENV)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
m.sealing_key(make=True)
st = m.Storage(m.open_db())
st.db.make_tables()
d = m.Daemon(st, serve=False)
tk = d.tokens
ROLE = {'readonly': 0, 'tokenadmin': 1, 'fulladmin': 2}


class H(object):
    """The request as the routes see it, without HTTP - and refused as ApiHandler.me refuses it."""
    def __init__(self, role, method, path, body=None, args=None):
        self.role, self._body, self.args = role, body or {}, args or {}
        self.route_method, self.route_path = method, path
        self.store, self.d = st, d
        self.reader = st
        self._token_locks = []

    def me(self, role='readonly'):
        if ROLE[self.role] < ROLE[role]:
            raise m.ApiError(403, 'not yours')
        s = {'name': 'adm-' + self.role, 'role': self.role}
        if self.role != 'fulladmin':
            m.rbac_need(self, s, m.RBAC_ROUTE.get((self.route_method, self.route_path)))
        return s

    def body(self):
        return self._body

    def arg(self, k, default=''):
        return self.args.get(k, default)

    def num(self, k, default=0, lo=None, hi=None):
        return int(self.args.get(k, default))

    def client_ip(self):
        return '127.0.0.1'

    def throttle(self, *a, **k):
        return None


def route(method, path, role='fulladmin', body=None, args=None):
    try:
        return 200, m.ROUTES[(method, path)](H(role, method, path, body, args))
    except m.ApiError as e:
        return e.status, {'error': str(e), 'extra': getattr(e, 'extra', None)}


for n in ('alice@fnol.loc', 'bob@fnol.loc', 'carol@ad.fnol.loc', 'eve@other.cz', 'dave@fnol.loc'):
    tk.enroll(n, 'test', pending=(n == 'dave@fnol.loc'))


def last_event():
    return (st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 1") or [{'words': ''}])[0]['words']


for n in ('alice@fnol.loc', 'bob@fnol.loc', 'carol@ad.fnol.loc', 'eve@other.cz', 'dave@fnol.loc'):
    tk.enroll(n, 'test', pending=(n == 'dave@fnol.loc'))


def last_event():
    return (st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 1") or [{'words': ''}])[0]['words']


def setp(roles, scope=None):
    b = {'roles': roles}
    if scope is not None:
        b['scope'] = {'tokenadmin': scope}
    c, x = route('POST', '/api/rbac', body=b)
    assert c == 200, (c, x)
    return x


KEYS = ('tok.qr', 'tok.code', 'tok.codes', 'tok.scratch', 'tok.mail', 'tok.totp', 'tok.rename')
VIEWS = ('view.open', 'view.history', 'view.used', 'view.dest', 'view.note', 'view.dir', 'view.mailed')

# ---- 0 as it comes ------------------------------------------------------------------------------
r = m.rbac_read(st, fresh=True)
ok('0 every new switch there', all(k in m.RBAC_BY_KEY for k in KEYS + VIEWS), [k for k in KEYS + VIEWS if k not in m.RBAC_BY_KEY])
ok('0 the keys: off for a token administrator, as before', not any(r['roles']['tokenadmin'][k] for k in KEYS), r['roles']['tokenadmin'])
ok('0 the keys: not a reader\'s at all', not any(k in r['roles']['readonly'] for k in KEYS))
ok('0 what of a token is seen: all of it, for both, as before', all(r['roles'][ro][k] for ro in ('tokenadmin', 'readonly') for k in VIEWS))
ok('0 the old switches that did nothing are gone', 'tok.import' not in m.RBAC_BY_KEY and 'tok.export' not in m.RBAC_BY_KEY)
may, _ = m.rbac_mine(st, 'tokenadmin')
ok('0 the page told the keys are off', all(may[k] is False for k in KEYS) and all(may[k] is True for k in VIEWS), may)
may, _ = m.rbac_mine(st, 'fulladmin')
ok('0 a full administrator: all', all(may.values()))
st.token_write('alice@fnol.loc', {'note': 'desk 12', 'dest': 'alice@fnol.cz', 'last_from': '10.0.0.9', 'last_used': 1700000000})

# ---- 1 the keys refused as before ---------------------------------------------------------------
for act, extra in (('show', {}), ('code_now', {'first': True}), ('codes', {}), ('scratch', {}),
                   ('mail', {'mail_to': 'x@fnol.cz'}), ('rename', {'to': 'alice2@fnol.loc'})):
    c, x = route('POST', '/api/token', 'tokenadmin', dict({'action': act, 'name': 'alice@fnol.loc'}, **extra))
    ok('1 a token administrator: %s refused, as before' % act, c == 403 and 'Settings - Roles' in x['error'], (c, x))
c, x = route('POST', '/api/tokens/export', 'tokenadmin', {'name': 'alice@fnol.loc', 'passphrase': 'longenough1'})
ok('1 ...and .totp refused', c == 403, (c, x))
c, x = route('POST', '/api/token', 'readonly', {'action': 'show', 'name': 'alice@fnol.loc'})
ok('1 a reader: refused', c == 403, (c, x))
c, x = route('POST', '/api/token', 'fulladmin', {'action': 'show', 'name': 'alice@fnol.loc'})
ok('1 a full administrator: shown, as before', c == 200 and x.get('made'), (c, str(x)[:200]))
c, x = route('POST', '/api/token', 'fulladmin', {'action': 'code_now', 'name': 'alice@fnol.loc', 'first': True})
ok('1 ...the code now too', c == 200 and len(str(x.get('code'))) == 6, (c, x))

# ---- 2 the keys given -------------------------------------------------------------------------------
x = setp({'tokenadmin': {k: True for k in KEYS}}, ['fnol.loc'])
ok('2 saved, written down', 'may now' in last_event() and 'QR code' in last_event(), last_event())
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'show', 'name': 'alice@fnol.loc'})
ok('2 the QR code shown', c == 200 and x.get('made'), (c, str(x)[:200]))
ok('2 ...and the look written down', 'adm-tokenadmin looked at the key' in last_event(), last_event())
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'show', 'name': 'eve@other.cz'})
ok('2 ...not of another domain', c == 403 and 'fnol.loc' in x['error'], (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'show', 'name': 'dave@fnol.loc', 'which': 'waiting'})
ok('2 a waiting key shown', c == 200 and x.get('made'), (c, str(x)[:200]))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'code_now', 'name': 'carol@ad.fnol.loc', 'first': True})
ok('2 the code now (a subdomain)', c == 200 and len(str(x.get('code'))) == 6, (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'scratch', 'name': 'bob@fnol.loc'})
ok('2 new recovery codes', c == 200 and len(x.get('scratch') or []) >= 5, (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'codes', 'name': 'bob@fnol.loc'})
ok('2 the recovery codes', c == 200 and x.get('scratch'), (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'mail', 'name': 'bob@fnol.loc', 'mail_to': 'nothing'})
ok('2 by mail: let through to its own checks', c == 400 and 'mail address' in x['error'], (c, x))
c, x = route('POST', '/api/tokens/export', 'tokenadmin', {'name': 'alice@fnol.loc', 'passphrase': 'longenough1'})
ok('2 .totp', c == 200 and x.get('count') == 1 and x.get('locked'), (c, str(x)[:200]))
c, x = route('POST', '/api/tokens/export', 'tokenadmin', {'name': 'eve@other.cz', 'passphrase': 'longenough1'})
ok('2 ...not of another domain', c == 403, (c, x))
c, x = route('POST', '/api/tokens/export', 'tokenadmin', {'names': ['alice@fnol.loc', 'eve@other.cz', 'bob@fnol.loc'], 'passphrase': 'longenough1'})
ok('2 many: another domain left out', c == 200 and x.get('count') == 2, (c, str(x)[:300]))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'rename', 'name': 'bob@fnol.loc', 'to': 'bob@other.cz'})
ok('2 moved: not into another domain', c == 403, (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'rename', 'name': 'bob@fnol.loc', 'to': 'bobby@fnol.loc'})
ok('2 moved within its domain', c == 200 and st.token('bobby@fnol.loc') and not st.token('bob@fnol.loc'), (c, x))
route('POST', '/api/token', 'fulladmin', {'action': 'rename', 'name': 'bobby@fnol.loc', 'to': 'bob@fnol.loc'})
setp({'tokenadmin': {'tok.codes': False}})
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'mail', 'name': 'bob@fnol.loc', 'mail_to': 'x@fnol.cz', 'mail_codes': True})
ok('2 by mail with its recovery codes: only where they may see them', c == 403, (c, x))
setp({'tokenadmin': {'tok.codes': True}}, [])
m.CONFIG['admin_show_key'] = 0
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'show', 'name': 'alice@fnol.loc'})
ok('2 showing keys switched off: nobody, given or not', c == 403 and 'switched off' in x['error'], (c, x))
c, x = route('GET', '/api/rbac', 'fulladmin')
ok('2 ...and the pane says so', x.get('show_key') is False, x.get('show_key'))
m.CONFIG['admin_show_key'] = 1
setp({'tokenadmin': {k: False for k in KEYS}})
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'show', 'name': 'alice@fnol.loc'})
ok('2 off again: refused', c == 403, (c, x))

# ---- 3 what of a token is seen --------------------------------------------------------------------
c, x = route('GET', '/api/token', 'readonly', args={'name': 'alice@fnol.loc'})
ok('3 as before: all of it', c == 200 and x['token']['note'] == 'desk 12' and x['token']['dest'] == 'alice@fnol.cz'
   and x['token']['last_from'] == '10.0.0.9' and x['hidden'] == [], (c, str(x)[:300]))
setp({'readonly': {k: False for k in VIEWS if k != 'view.open'}})
c, x = route('GET', '/api/token', 'readonly', args={'name': 'alice@fnol.loc'})
t = x.get('token') or {}
ok('3 a reader: the pieces not sent', c == 200 and t.get('note') == '' and t.get('dest') == '' and t.get('last_from') is None
   and t.get('last_used') is None and t.get('dir') is None and x['checks'] == [] and x['requests'] == [] and x['mailed'] == {}, (c, str(x)[:400]))
ok('3 ...and told which', sorted(x['hidden']) == sorted(k for k in VIEWS if k != 'view.open'), x.get('hidden'))
c, x = route('GET', '/api/tokens', 'readonly', args={'q': 'alice'})
row = (x.get('rows') or [{}])[0]
ok('3 the list too', c == 200 and row.get('note') == '' and row.get('dest') == '' and row.get('last_from') is None, (c, str(x)[:300]))
c, x = route('GET', '/api/token', 'tokenadmin', args={'name': 'alice@fnol.loc'})
ok('3 a token administrator: its own switches, all on', c == 200 and x['token']['note'] == 'desk 12' and x['hidden'] == [], (c, str(x)[:200]))
c, x = route('GET', '/api/token', 'fulladmin', args={'name': 'alice@fnol.loc'})
ok('3 a full administrator: never narrowed', c == 200 and x['token']['note'] == 'desk 12' and x['hidden'] == [], (c, str(x)[:200]))
setp({'readonly': {'view.open': False}})
c, x = route('GET', '/api/token', 'readonly', args={'name': 'alice@fnol.loc'})
ok('3 not to be opened: refused', c == 403 and 'open a token' in x['error'], (c, x))
c, x = route('GET', '/api/tokens', 'readonly', args={'q': 'alice'})
ok('3 ...the list still there', c == 200 and x.get('rows'), (c, str(x)[:200]))
setp({'tokenadmin': {'view.note': False, 'view.dest': False}})
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'note', 'name': 'alice@fnol.loc', 'note': ''})
ok('3 a note not seen: not written over', c == 403 and st.token('alice@fnol.loc')['note'] == 'desk 12', (c, x))
c, x = route('POST', '/api/tokens/bulk', 'tokenadmin', {'action': 'note', 'how': 'set', 'note': '', 'names': ['alice@fnol.loc']})
ok('3 ...not by the menu either', c == 403 and st.token('alice@fnol.loc')['note'] == 'desk 12', (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'dest', 'name': 'alice@fnol.loc', 'dest': ''})
ok('3 where the codes go, not seen: not written over', c == 403, (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'disable', 'name': 'alice@fnol.loc'})
ok('3 the rest as it was', c == 200, (c, x))
route('POST', '/api/token', 'tokenadmin', {'action': 'enable', 'name': 'alice@fnol.loc'})
may, _ = m.rbac_mine(st, 'readonly')
ok('3 the page told', may['view.open'] is False and may['view.note'] is False, may)

# ---- 4 a record of 1.0.345 -------------------------------------------------------------------------
old = {'roles': {'tokenadmin': {p: True for p in ('see.overview', 'tok.create', 'tok.import', 'tok.export', 'tok.switch')},
                 'readonly': {'see.events': False}}, 'scope': {'tokenadmin': []}, 'at': 1, 'by': 'admin'}
st.set_meta(m.RBAC_META, json.dumps(old))
r = m.rbac_read(st, fresh=True)
ok('4 saved by 1.0.345: the keys still off, the views on', not any(r['roles']['tokenadmin'][k] for k in KEYS)
   and all(r['roles']['tokenadmin'][k] for k in VIEWS) and r['roles']['readonly']['see.events'] is False
   and 'tok.import' not in r['roles']['tokenadmin'], r)

# ---- 5 the ready-made sets --------------------------------------------------------------------------
bad = [(ro, p[0], k) for ro in m.RBAC_PRESETS for p in m.RBAC_PRESETS[ro] for k in p[3]
       if k not in m.RBAC_BY_KEY or ro not in m.RBAC_BY_KEY[k][2]]
ok('5 every set names switches of its role', not bad, bad)
for ro in m.RBAC_ROLES:
    allp = m.RBAC_PRESETS[ro][0]
    ok('5 %s: "Everything" is as it comes' % ro, allp[0] == 'all' and sorted(allp[3]) == sorted(
        k for k, p in m.RBAC_BY_KEY.items() if ro in p[2] and p[4]))
    ok('5 %s: "Almost nothing" there' % ro, any(p[0] == 'little' and not p[3] for p in m.RBAC_PRESETS[ro]))
ok('5 keys too: every key', set(KEYS) <= set(dict((p[0], p[3]) for p in m.RBAC_PRESETS['tokenadmin'])['keys']))
c, x = route('GET', '/api/rbac', 'readonly')
ok('5 the pane told what comes', c == 200 and all('default' in p for p in x['perms']) and 'show_key' in x, (c, str(x)[:200]))

# ---- 6 everything as before -----------------------------------------------------------------------
c, x = route('POST', '/api/rbac', body={'action': 'reset'})
DEF = m.RBAC_DEFAULT
ok('6 as it comes again', c == 200 and all(v == DEF[k] for ro in m.RBAC_ROLES for k, v in x['roles'][ro].items()), (c, x))
st.drop_meta(m.RBAC_META)
m.RBAC_CACHE['got'] = None

# ---- 7 the pages' pieces --------------------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
php = open(V + '/web/admin/index.php').read()
css = open(V + '/web/assets/otp.css').read()
ok('7 the page', all(f in js for f in ('function rbacKey(', 'function rbacBar(', "pendingSet('roles'", "rbacKey('tok.qr', name)",
                                        "rbacKey('tok.code', name)", "rbacKey('tok.rename', name)", "may: 'view.open'",
                                        "'view.note', 'see the note of a token'", 'd.hidden.forEach')), [f for f in ('function rbacKey(', 'function rbacBar(') if f not in js])
ok('7 the 1.0.345 pane gone, not twice', js.count('function rbacDraw(') == 1 and "'tok.import'" not in js)
ok('7 no sticky foot of its own: the one save bar', '.rbac-foot{position:sticky' not in css and css.count('.rbac-foot{') == 2)
ok('7 a full administrator still never asked', "if (ADMIN) return true;" in js)
cs = json.load(open(V + '/web/lang/cs.json'))
src = {v['source'] for v in cs['strings'].values()}
miss = [w for w in ('What they see of a token', 'The keys of tokens', 'See the QR code and key', 'See the code now',
                    'Almost nothing', 'Everything, keys too', 'Your role does not see here:', 'Open a token') if w not in src]
ok('7 in Czech', not miss, miss)
node = subprocess.run(['node', '--check', V + '/web/assets/admin.js'], capture_output=True, text=True)
ok('7 the script parses', node.returncode == 0, node.stderr[-400:])
import collections
_all = open(V + '/web/assets/core.js').read() + '\n' + open(V + '/web/assets/cols.js').read() + '\n' + js
_tops = re.findall(r'^(?:async )?function (\w+)|^(?:var|let|const) (\w+)', _all, re.M)
_dup = [k for k, v in collections.Counter(a or b for a, b in _tops).items() if v > 1]
ok('7 no name of the page given twice', not _dup, _dup)

if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    bad = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('10 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, bad or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r346')
    psql('DROP ROLE IF EXISTS r346')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
