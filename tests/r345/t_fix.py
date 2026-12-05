import re
"""t_fix.py - 1.0.345: what a token administrator and a read-only account may see and do - each switch
refused by the server, the domains of a token administrator, the rules saved and written down, the
pages' pieces in place.

    python3 t_fix.py VERSION
"""
import importlib.util, inspect, json, os, shutil, subprocess, sys, tempfile, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.345'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r345_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r345', 'DROP ROLE IF EXISTS r345',
                "CREATE ROLE r345 LOGIN PASSWORD 'r345-test-pw'", 'CREATE DATABASE r345 OWNER r345'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r345',
               'db_user': 'r345', 'db_password': 'r345-test-pw', 'node_name': 'fx345', 'api_port': 29967},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx345', 'api_port': 29966}, open(D + '/config.json', 'w'))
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


# ---- 0 as before --------------------------------------------------------------------------------
ok('0 the routes', ('GET', '/api/rbac') in m.ROUTES and ('POST', '/api/rbac') in m.ROUTES)
ok('0 the real ApiHandler.me asks the switches', 'rbac_need(self, s, RBAC_ROUTE.get(' in inspect.getsource(m.ApiHandler.me))
ok('0 ...and knows how it was asked', 'self.route_method = method' in inspect.getsource(m.ApiHandler.route))
r = m.rbac_read(st, fresh=True)
# As it comes (1.0.346): what was there before on, the keys of tokens a full administrator's.
DEF = getattr(m, 'RBAC_DEFAULT', {})
asb = lambda d: all(v == DEF.get(k, True) for k, v in d.items())     # noqa: E731
ok('0 nothing set: every switch as it comes', asb(r['roles']['tokenadmin']) and asb(r['roles']['readonly'])
   and r['scope']['tokenadmin'] == [], r)
may, scope = m.rbac_mine(st, 'tokenadmin')
ok('0 a token administrator may everything a token administrator could', all(may[p[0]] == DEF.get(p[0], True) for p in m.RBAC_PERMS if 'tokenadmin' in p[2]), may)
may, _ = m.rbac_mine(st, 'readonly')
ok('0 a reader: sees, does nothing', may['see.events'] and not may['tok.switch'], may)
may, _ = m.rbac_mine(st, 'fulladmin')
ok('0 a full administrator: all', all(may.values()))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'disable', 'name': 'alice@fnol.loc'})
ok('0 a token administrator switches a token off, as before', c == 200 and st.token('alice@fnol.loc')['state'] == 'disabled', (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enable', 'name': 'alice@fnol.loc'})
c, x = route('GET', '/api/events', 'readonly', args={})
ok('0 a reader reads the events, as before', c == 200, (c, x))

# ---- 1 the rules saved ---------------------------------------------------------------------------
c, x = route('POST', '/api/rbac', 'tokenadmin', {'roles': {'tokenadmin': {'tok.switch': True}}})
ok('1 a token administrator does not change the rules', c == 403, (c, x))
c, x = route('POST', '/api/rbac', body={'roles': {'fulladmin': {'tok.switch': False}}})
ok('1 a full administrator is never narrowed', c == 400 and 'full administrator' in x['error'], (c, x))
c, x = route('POST', '/api/rbac', body={'roles': {'readonly': {'tok.switch': True}}})
ok('1 a reader given a switch it has not: refused', c == 400 and 'no such switch' in x['error'], (c, x))
c, x = route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.switch': 'no'}}})
ok('1 on or off, nothing else', c == 400, (c, x))
c, x = route('POST', '/api/rbac', body={'roles': {}, 'scope': {'tokenadmin': ['not a domain!']}})
ok('1 not a domain: refused', c == 400 and 'not a domain' in x['error'], (c, x))
c, x = route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.switch': False, 'see.events': False},
                                                  'readonly': {'see.settings': False}}})
ok('1 saved', c == 200 and x['roles']['tokenadmin']['tok.switch'] is False and x['roles']['readonly']['see.settings'] is False
   and x['by'] == 'adm-fulladmin', (c, x))
ev = last_event()
ok('1 written down, in words', 'changed what the roles may' in ev and 'token admin may no longer: the Events, switch tokens off and on' in ev
   and 'read only may no longer: the Settings' in ev, ev)
c, x = route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.switch': False}}})
ok('1 the same again: nothing changed, nothing written', x.get('message') == 'nothing changed' and last_event() == ev, x)
ok('1 the other switches kept (only what was sent changes)', m.rbac_read(st, fresh=True)['roles']['tokenadmin']['see.events'] is False)
c, x = route('GET', '/api/rbac', 'tokenadmin')
ok('1 read by anybody - changed only by a full administrator', c == 200 and x['may_change'] is False and len(x['perms']) == len(m.RBAC_PERMS)
   and x['presets']['tokenadmin'][0]['id'] == 'all', (c, x))

# ---- 2 refused ---------------------------------------------------------------------------------
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'disable', 'name': 'alice@fnol.loc'})
ok('2 switching off: refused, and why', c == 403 and 'may not switch tokens off and on' in x['error']
   and st.token('alice@fnol.loc')['state'] != 'disabled', (c, x))
ok('2 ...marked for the page', (x.get('extra') or {}).get('code') == 'role', x)
c, x = route('POST', '/api/token', 'fulladmin', {'action': 'disable', 'name': 'alice@fnol.loc'})
ok('2 a full administrator: still', c == 200, (c, x))
route('POST', '/api/token', 'fulladmin', {'action': 'enable', 'name': 'alice@fnol.loc'})
st.token_write('bob@fnol.loc', {'failures': 3})
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'unlock', 'name': 'bob@fnol.loc'})
ok('2 what is still on works', c == 200 and not st.token('bob@fnol.loc').get('failures'), (c, x))
c, x = route('GET', '/api/events', 'tokenadmin', args={})
ok('2 the Events: not answered', c == 403 and 'may not see the Events' in x['error'], (c, x))
c, x = route('GET', '/api/events', 'readonly', args={})
ok('2 ...to a reader still', c == 200, (c, x))
c, x = route('GET', '/api/settings', 'readonly')
ok('2 the Settings to a reader: not answered', c == 403, (c, x))
c, x = route('GET', '/api/suggest', 'tokenadmin', args={'list': 'events', 'field': ''})
ok('2 nor what its search box offers', c == 403, (c, x))
c, x = route('POST', '/api/tokens/bulk', 'tokenadmin', {'action': 'disable', 'names': ['alice@fnol.loc', 'bob@fnol.loc']})
ok('2 many at once: the switch of the thing itself too', c == 403, (c, x))

# ---- 3 many at once ---------------------------------------------------------------------------
route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.bulk': False}}})
c, x = route('POST', '/api/tokens/bulk', 'tokenadmin', {'action': 'note', 'how': 'set', 'note': 'one', 'names': ['alice@fnol.loc']})
ok('3 one token by the menu: not "many"', c == 200 and x['done'] == ['alice@fnol.loc'], (c, x))
c, x = route('POST', '/api/tokens/bulk', 'tokenadmin', {'action': 'note', 'how': 'set', 'note': 'two', 'names': ['alice@fnol.loc', 'bob@fnol.loc']})
ok('3 two: "many at once" switched off', c == 403 and 'do things to many tokens at once' in x['error'], (c, x))
route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.bulk': True}}})

# ---- 4 whose tokens -----------------------------------------------------------------------------
c, x = route('POST', '/api/rbac', body={'roles': {}, 'scope': {'tokenadmin': ['@FNOL.loc', 'fnol.loc']}})
ok('4 the domains: kept tidy', c == 200 and x['scope']['tokenadmin'] == ['fnol.loc'], (c, x))
ok('4 ...written down', 'token admin looks after @fnol.loc (was every domain)' in last_event(), last_event())
ok('4 a domain and its subdomains, nothing else', m.rbac_scope_ok(st, 'tokenadmin', 'a@fnol.loc') and m.rbac_scope_ok(st, 'tokenadmin', 'a@ad.fnol.loc')
   and not m.rbac_scope_ok(st, 'tokenadmin', 'a@xfnol.loc') and not m.rbac_scope_ok(st, 'tokenadmin', 'noat')
   and m.rbac_scope_ok(st, 'fulladmin', 'a@other.cz'))
st.token_write('eve@other.cz', {'failures': 3})
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'unlock', 'name': 'eve@other.cz'})
ok('4 another domain: refused', c == 403 and 'looks after the tokens of @fnol.loc only' in x['error'] and st.token('eve@other.cz').get('failures') == 3, (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'unlock', 'name': 'carol@ad.fnol.loc'})
ok('4 a subdomain: allowed', c == 200, (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'new@other.cz'})
ok('4 a new token in another domain: not made', c == 403 and not st.token('new@other.cz'), (c, x))
c, x = route('POST', '/api/tokens/bulk', 'tokenadmin', {'action': 'note', 'how': 'set', 'note': 'x', 'names': ['alice@fnol.loc', 'eve@other.cz']})
ok('4 many at once: the other domain left out, said why', c == 200 and x['done'] == ['alice@fnol.loc']
   and x['skipped'][0]['name'] == 'eve@other.cz' and 'domain your role' in x['skipped'][0]['why'], (c, x))
c, x = route('POST', '/api/token', 'fulladmin', {'action': 'unlock', 'name': 'eve@other.cz'})
ok('4 a full administrator: every domain', c == 200, (c, x))

# ---- 5 the trash ---------------------------------------------------------------------------------
route('POST', '/api/token', 'fulladmin', {'action': 'delete', 'name': 'dave@fnol.loc'})
keys = [r['key'] for r in m.token_trash_list(st) if r['name'] == 'dave@fnol.loc']
route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.trash': False}}})
c, x = route('POST', '/api/tokens/trash', 'tokenadmin', {'action': 'restore', 'keys': keys})
ok('5 putting back: switched off', c == 403 and not st.token('dave@fnol.loc'), (c, x))
route('POST', '/api/rbac', body={'roles': {'tokenadmin': {'tok.trash': True}}})
c, x = route('POST', '/api/tokens/trash', 'tokenadmin', {'action': 'restore', 'keys': keys})
ok('5 ...on again: put back', c == 200 and st.token('dave@fnol.loc'), (c, x))

# ---- 6 what the pages are told ------------------------------------------------------------------
may, scope = m.rbac_mine(st, 'tokenadmin')
ok('6 told: switched off, and the domains', may['tok.switch'] is False and may['see.events'] is False and may['tok.unlock'] is True
   and scope == ['fnol.loc'], (may, scope))
ok('6 whoami tells them', "'may': rbac_mine(h.store, acc['role'])[0]" in inspect.getsource(m.ROUTES[('GET', '/api/auth/whoami')]))
ok('6 the refusal names the place', 'Settings - Roles' in m.rbac_refusal('tok.switch'))

# ---- 7 everything as before ---------------------------------------------------------------------
c, x = route('POST', '/api/rbac', body={'action': 'reset'})
# As it comes (1.0.346): what was there before on, the keys of tokens a full administrator's.
DEF = getattr(m, 'RBAC_DEFAULT', {})
asb = lambda d: all(v == DEF.get(k, True) for k, v in d.items())     # noqa: E731
ok('7 as before: every switch as it comes, every domain', c == 200 and asb(x['roles']['tokenadmin'])
   and asb(x['roles']['readonly']) and x['scope']['tokenadmin'] == [], (c, x))
ok('7 ...written down', 'may now' in last_event() and 'every domain' in last_event(), last_event())
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'disable', 'name': 'alice@fnol.loc'})
ok('7 ...and in force at once', c == 200, (c, x))
c, x = route('POST', '/api/rbac', body={'action': 'format'})
ok('7 no such thing', c == 400, (c, x))

# ---- 8 a broken record --------------------------------------------------------------------------
st.set_meta(m.RBAC_META, '{"roles": {"tokenadmin": "nonsense", "readonly": {"see.events": false, "tok.switch": true}}, "scope": "x"}')
r = m.rbac_read(st, fresh=True)
ok('8 a record not as written: read as safely as it can', asb(r['roles']['tokenadmin']) and r['roles']['readonly']['see.events'] is False
   and 'tok.switch' not in r['roles']['readonly'] and r['scope']['tokenadmin'] == [], r)
st.set_meta(m.RBAC_META, 'not json')
ok('8 not JSON at all: as before', asb(m.rbac_read(st, fresh=True)['roles']['tokenadmin']))
st.drop_meta(m.RBAC_META)
m.RBAC_CACHE['got'] = None

# ---- 9 the pages' pieces ------------------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
php = open(V + '/web/admin/index.php').read()
css = open(V + '/web/assets/otp.css').read()
ok('9 the page', all(f in js for f in ('function MAY(', 'function rbacGate(', 'function rbacLoad(', 'function rbacDraw(',
                                        "if (name === 'roles') rbacLoad();", "{may: 'tok.switch'", "rbacGate($('tk-add'), 'tok.create'")))
ok('9 the pane and its road', 'id="pane-roles"' in php and 'data-pane="roles"' in php and php.count("'rbac' => '/api/rbac'") == 2)
ok('9 its look', '.rbac-role{' in css and '.btn.rbac-no' in css)
cs = json.load(open(V + '/web/lang/cs.json'))
src = {v['source'] for v in cs['strings'].values()}
miss = [w for w in ('Roles', 'Ready-made', 'Whose tokens', 'What they see', 'What they do with tokens', 'Token administrators',
                    'Help desk', 'Enrolment desk', 'As they will see the pages', 'Everything as before') if w not in src]
ok('9 in Czech', not miss, miss)
node = subprocess.run(['node', '--check', V + '/web/assets/admin.js'], capture_output=True, text=True)
ok('9 the script parses', node.returncode == 0, node.stderr[-400:])
import collections
_all = open(V + '/web/assets/core.js').read() + '\n' + open(V + '/web/assets/cols.js').read() + '\n' + js
_tops = re.findall(r'^(?:async )?function (\w+)|^(?:var|let|const) (\w+)', _all, re.M)
_dup = [k for k, v in collections.Counter(a or b for a, b in _tops).items() if v > 1]
ok('9 no name of the page given twice (the remote backup has its own RB)', not _dup, _dup)

if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    bad = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('10 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, bad or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r345')
    psql('DROP ROLE IF EXISTS r345')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
