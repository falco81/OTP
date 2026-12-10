"""t_a.py - 1.0.357 part A: every action in the events, for a SIEM (90_api.py). Each gap closed writes its
event with who= and the right words, never a secret; refusals coalesced once a minute; the answers as
before. SQLite only, in-process, nothing reaches the network.

    T_OTP_DIR=.../out python3 t_a.py VERSION
"""
import importlib.util, io, json, os, shutil, sys, tempfile, atexit, time
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.357'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []
STATUSES = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r357a_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx357', 'api_port': 29967}, open(D + '/config.json', 'w'))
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
ROLE = {'readonly': 0, 'tokenadmin': 1, 'fulladmin': 2}

# Nothing leaves this machine.
MAILED = []
m.mail_deliver = lambda store, msg, to, **k: MAILED.append((to, k)) or []
m.code_send = lambda store, kind, dest, code, purpose, **k: MAILED.append(('code', dest)) or 'sent'


class H(object):
    """The request as the routes see it, without HTTP - and refused as ApiHandler.me refuses it."""
    def __init__(self, role, method, path, body=None, args=None, headers=None):
        self.role, self._body, self.args = role, body or {}, args or {}
        self.route_method, self.route_path = method, path
        self.store, self.d = st, d
        self.reader = st
        self._token_locks = []
        self.headers = headers or {}

    def me(self, role='readonly'):
        if ROLE[self.role] < ROLE[role]:
            raise m.ApiError(403, 'not yours')
        s = {'name': 'adm-' + self.role, 'role': self.role, 'account': st.account('adm-' + self.role) or {}}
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

    def failed(self, *a):
        return None

    def portal_link(self):
        return 'https://otp.example/'


def route(method, path, role='fulladmin', body=None, args=None, headers=None):
    try:
        got = 200, m.ROUTES[(method, path)](H(role, method, path, body, args, headers))
    except m.ApiError as e:
        got = e.status, {'error': str(e), 'extra': getattr(e, 'extra', None)}
    STATUSES.append([method, path, (body or {}).get('action'), got[0]])
    return got


# ---- the whole way, as the web server's request comes (refusals are written there) -------------
m.TOKEN_FILE.write_text('t357-api\n')


class Srv(object):
    daemon = d


class FH(m.ApiHandler):
    def __init__(self, method, path, body=None, session='', ip='10.9.8.7'):
        self.server = Srv
        self.client_address = (ip, 50000)
        raw = json.dumps(body).encode() if body is not None else b''
        self.headers = {'X-Otp-Token': 't357-api', 'X-Otp-Session': session, 'Content-Length': str(len(raw)),
                        'X-Otp-Client': ip}
        self.rfile = io.BytesIO(raw)
        self.path = path
        self.got = None

    def send_json(self, data, status=200):
        self.got = (status, data)


def call(method, path, body=None, session='', ip='10.9.8.7'):
    f = FH(method, path, body, session, ip)
    f.route(method)
    STATUSES.append([method, path.split('?')[0], (body or {}).get('action'), f.got[0]])
    return f.got


def events(n=30):
    return st.db.rows("SELECT kind, level, who, words FROM events ORDER BY id DESC LIMIT %d" % n)


def last_event():
    return (events(1) or [{'words': '', 'who': '', 'kind': '', 'level': ''}])[0]


def mark():
    return int(st.db.value('SELECT MAX(id) FROM events') or 0)


def since(at):
    return st.db.rows('SELECT kind, level, who, words FROM events WHERE id > ? ORDER BY id', (at,))


def has(rows, *bits, who=None, level=None):
    for r in rows:
        if all(b in r['words'] for b in bits) and (who is None or r['who'] == who) and \
                (level is None or r['level'] == level):
            return True
    return False


PW = 'Corr3ct-Horse-Battery-357'
for name, role in (('adm-fulladmin', 'fulladmin'), ('adm-tokenadmin', 'tokenadmin'), ('adm-readonly', 'readonly')):
    st.add_account(name, role, PW, must_change=0)


def session(name, role):
    return st.session_new('admin', name, role, '10.9.8.7', 12, data={'mfa_off': 1})


S_FULL, S_TOK, S_RO = session('adm-fulladmin', 'fulladmin'), session('adm-tokenadmin', 'tokenadmin'), \
    session('adm-readonly', 'readonly')

# ---- 1 signing out --------------------------------------------------------------------------------
at = mark()
c, x = route('POST', '/api/auth/logout', headers={'X-Otp-Session': S_RO})
ok('1 an administrator signs out: as before', c == 200 and x == {} and not st.session_get(S_RO, 'admin', 9999), (c, x))
ok('1 ...written down with who', has(since(at), 'adm-readonly signed out from', who='adm-readonly'), since(at))
at = mark()
c, x = route('POST', '/api/auth/logout', headers={'X-Otp-Session': 'no-such-session'})
ok('1 ...a sign-in already gone: as before, nothing to say', c == 200 and x == {} and not since(at), since(at))
S_RO = session('adm-readonly', 'readonly')

# ---- 2 failed sign-ins: who= the name tried ----------------------------------------------------------
at = mark()
c, x = call('POST', '/api/auth/login', {'name': 'mallory\nx', 'password': 'nope'})
ok('2 a wrong password: as before', c == 401 and 'not right' in x['error'], (c, x))
ok('2 ...who is the name tried, made safe', has(since(at), 'a wrong password for', who='mallory x'), since(at))
ok('2 ...the password never written', not any('nope' in r['words'] for r in since(at)))
m.CONFIG['login_tries'] = 1
at = mark()
codes = [call('POST', '/api/auth/login', {'name': 'eve', 'password': 'guess%d' % i})[0] for i in range(6)]
ok('2 too many: refused with 429, as before', codes[-1] == 429 and codes[0] == 401, codes)
ref = [r for r in since(at) if 'was refused' in r['words']]
ok('2 ...the refusal written down: who, what, from where, at most once a minute',
   len(ref) == 1 and ref[0]['who'] == 'eve' and ref[0]['level'] == 'warn' and ref[0]['kind'] == 'sign-ins' and
   'POST /api/auth/login' in ref[0]['words'] and '10.9.8.7' in ref[0]['words'] and 'too many' in ref[0]['words'], ref)
ok('2 ...never the passwords', not any('guess' in r['words'] for r in since(at)))
m.CONFIG['login_tries'] = 5

# ---- 3 refused by role: written once a minute, said how many more ------------------------------------
tok_made = route('POST', '/api/token', 'fulladmin', {'action': 'enroll', 'name': 'ann@fnol.loc'})
ok('3 a token to work with', tok_made[0] == 200, tok_made)
at = mark()
got = [call('POST', '/api/token', {'action': 'show', 'name': 'ann@fnol.loc'}, S_TOK) for _ in range(3)]
ok('3 a key the role may not see: refused as before', all(g[0] == 403 and 'your role may not' in g[1]['error'] for g in got), got)
ref = [r for r in since(at) if 'was refused' in r['words']]
ok('3 ...written down once, with who, what and whose', len(ref) == 1 and ref[0]['who'] == 'adm-tokenadmin' and
   'POST /api/token show of ann@fnol.loc' in ref[0]['words'] and ref[0]['kind'] == 'security' and
   ref[0]['level'] == 'warn', ref)
for k, v in list(getattr(m, 'EVENT_SPARING', {}).items()):        # a minute on
    if k[0] == 'refused' and k[1] == 'adm-tokenadmin':
        m.EVENT_SPARING[k] = (v[0] - 61, v[1])
call('POST', '/api/token', {'action': 'show', 'name': 'ann@fnol.loc'}, S_TOK)
ok('3 ...a minute on: again, with how many were left out', '(and 2 more times in the last minute)' in last_event()['words'],
   last_event())
at = mark()
call('POST', '/api/token', {'action': 'codes', 'name': 'ann@fnol.loc'}, S_TOK)
ok('3 ...another thing refused: its own event', has(since(at), 'POST /api/token codes of ann@fnol.loc', who='adm-tokenadmin'), since(at))
c, x = route('POST', '/api/rbac', body={'roles': {'readonly': {'see.overview': False, 'view.open': False}}})
ok('3 the read-only role narrowed', c == 200, (c, x))
at = mark()
c, x = call('GET', '/api/dashboard', None, S_RO)
ok('3 a list the page asks on its own, refused: as before', c == 403, (c, x))
ok('3 ...and not written down (the page would every few seconds)', not [r for r in since(at) if 'was refused' in r['words']], since(at))
c, x = call('GET', '/api/token?name=ann@fnol.loc', None, S_RO)
ok('3 a token opened, refused: as before', c == 403, (c, x))
ok('3 ...written down - a person asked', has(since(at), 'adm-readonly was refused GET /api/token of ann@fnol.loc', who='adm-readonly'),
   since(at))
c, x = call('POST', '/api/users', {'action': 'add', 'name': 'zed', 'role': 'fulladmin', 'password': 'Xx-1234567890-yy'}, S_RO)
ok('3 a full administrator\'s thing by a read-only one: as before, written down', c == 403 and
   has(since(at), 'adm-readonly was refused POST /api/users add of zed', 'only a full administrator'), (c, since(at)))
ok('3 ...the password asked for never in it', not any('1234567890' in r['words'] for r in since(at)))
m.CONFIG['admin_show_key'] = 0
at = mark()
c, x = call('POST', '/api/token', {'action': 'show', 'name': 'ann@fnol.loc'}, S_FULL)
ok('3 showing keys switched off: refused as before, written down', c == 403 and 'switched off' in x['error'] and
   has(since(at), 'adm-fulladmin was refused POST /api/token show of ann@fnol.loc', 'switched off'), (c, since(at)))
m.CONFIG['admin_show_key'] = 1


def _hisec(h):
    raise ValueError('not while high security is on (Settings - High security): plain FTP')


m.ROUTES[('POST', '/api/t357-hisec')] = _hisec
at = mark()
c, x = call('POST', '/api/t357-hisec', {'action': 'save'}, S_FULL)
ok('3 high security said no: as before (400), written down', c == 400 and has(since(at), 'adm-fulladmin was refused',
                                                                             'high security is on'), (c, since(at)))
at = mark()
c, x = call('POST', '/api/auth/password', {'old': 'not-it', 'new': 'Another-Pw-357-x'}, S_TOK)
ok('3 a wrong current password: as before', c == 400 and 'not right' in x['error'], (c, x))
ok('3 ...written down, never the passwords', has(since(at), 'adm-tokenadmin typed a wrong current password', who='adm-tokenadmin')
   and not any('not-it' in r['words'] or 'Another' in r['words'] for r in since(at)), since(at))

# ---- 4 personal settings --------------------------------------------------------------------------
H_TOK = {'X-Otp-Session': S_TOK}
m.HA_STORE['store'] = st
at = mark()
c, x = route('POST', '/api/auth/columns', 'tokenadmin', {'edit': True}, headers=H_TOK)
ok('4 editing the columns switched on: as before, written down', c == 200 and x == {'edit': True} and
   has(since(at), 'adm-tokenadmin switched editing the columns on', who='adm-tokenadmin'), (c, x, since(at)))
at = mark()
for w in (100, 120, 140):
    c, x = route('POST', '/api/auth/columns', 'tokenadmin', {'cols': {'tokens': {'w': {'name': w}}, 'events': {'o': ['a', 'b']}}},
                 headers=H_TOK)
ok('4 columns dragged three times: kept as before', c == 200 and x.get('tables') == 2, (c, x))
cl = [r for r in since(at) if 'changed the columns of the table' in r['words']]
ok('4 ...one event per table in a minute', len(cl) == 2 and has(cl, 'table tokens: widths') and has(cl, 'table events: order'), cl)
at = mark()
c, x = route('POST', '/api/auth/prefs', 'tokenadmin', {'lang': 'en'})
c, x = route('POST', '/api/auth/prefs', 'tokenadmin', {'lang': 'en'})
ok('4 the language chosen: as before', c == 200 and x['prefs'].get('lang') == 'en', (c, x))
ok('4 ...written down once (the second changed nothing)', len([r for r in since(at) if 'language of the pages' in r['words']]) == 1
   and has(since(at), 'adm-tokenadmin changed their own language of the pages: (as it comes) -> en'), since(at))

# ---- 5 token views: each its own event -------------------------------------------------------------
at = mark()
for _ in range(2):
    c, x = route('GET', '/api/token', 'tokenadmin', args={'name': 'ann@fnol.loc'})
ok('5 a token opened twice: as before', c == 200 and x['token']['name'] == 'ann@fnol.loc', c)
ok('5 ...two events', len([r for r in since(at) if r['words'] == 'adm-tokenadmin opened the token of ann@fnol.loc']) == 2, since(at))
at = mark()
c1, x1 = route('POST', '/api/token', 'fulladmin', {'action': 'code_now', 'name': 'ann@fnol.loc', 'first': True})
c2, x2 = route('POST', '/api/token', 'fulladmin', {'action': 'code_now', 'name': 'ann@fnol.loc'})
ok('5 the code now, twice: as before', c1 == c2 == 200 and len(str(x1['code'])) == 6 and x2['code'] == x1['code'], (x1, x2))
cn = [r for r in since(at) if 'looked at the code the token of ann@fnol.loc shows now' in r['words']]
ok('5 ...each written down, the next one said so', len(cn) == 2 and cn[1]['words'].endswith('(the next one, its window still open)')
   and all(r['level'] == 'warn' and r['who'] == 'adm-fulladmin' for r in cn), cn)
ok('5 ...the code never in them', not any(str(x1['code']) in r['words'] for r in since(at)))
at = mark()
for _ in range(2):
    c, x = route('POST', '/api/token', 'fulladmin', {'action': 'show', 'name': 'ann@fnol.loc'})
    c3, x3 = route('POST', '/api/token', 'fulladmin', {'action': 'codes', 'name': 'ann@fnol.loc'})
ok('5 the key and the recovery codes, twice each: as before', c == c3 == 200 and x['made'].get('secret') and x3['scratch'], c)
ok('5 ...each written down', len([r for r in since(at) if 'looked at the key of the token of ann@fnol.loc' in r['words']]) == 2 and
   len([r for r in since(at) if 'looked at the recovery codes of ann@fnol.loc' in r['words']]) == 2, since(at))
ok('5 ...no key or code in them', not any(x['made']['secret'] in r['words'] or
                                          any(str((cc or {}).get('c', cc)) in r['words'] for cc in x3['scratch'])
                                          for r in since(at)))
at = mark()
for code in ('000000', '111111', '000000'):
    c, x = route('POST', '/api/token', 'fulladmin', {'action': 'test', 'name': 'ann@fnol.loc', 'code': code})
ok('5 a code tried three times: as before', c == 200 and x['good'] is False, (c, x))
tr = [r for r in since(at) if 'tried a code of the token of ann@fnol.loc: wrong' in r['words']]
ok('5 ...each written down, never the code', len(tr) == 3 and not any('000000' in r['words'] or '111111' in r['words'] for r in since(at)), tr)

# ---- 6 a note, many notes, an import ---------------------------------------------------------------
c, x = route('POST', '/api/token', 'fulladmin', {'action': 'note', 'name': 'ann@fnol.loc', 'note': 'laptop  of\nAnn ' + 'x' * 300})
ok('6 a note: as before', c == 200 and x == {'message': 'the note is saved'}, (c, x))
ok('6 ...its words written down, cut', last_event()['words'].startswith('adm-fulladmin changed the note of ann@fnol.loc: laptop of Ann xx')
   and len(last_event()['words']) < 200 and last_event()['words'].endswith('…'), last_event())
route('POST', '/api/token', 'fulladmin', {'action': 'enroll', 'name': 'bob@fnol.loc'})
at = mark()
c, x = route('POST', '/api/tokens/bulk', 'fulladmin', {'action': 'note', 'names': ['ann@fnol.loc', 'bob@fnol.loc'], 'note': 'moved'})
ok('6 a note for many: as before', c == 200 and sorted(x['done']) == ['ann@fnol.loc', 'bob@fnol.loc'], (c, x))
ok('6 ...each and the whole with the words', has(since(at), 'changed the note of 2 token(s) at once (set to: moved)') and
   has(since(at), 'changed the note of bob@fnol.loc: moved'), since(at))
files = [{'name': 'imp%02d@fnol.loc' % i, 'text': 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP\n" TOTP_AUTH\n'} for i in range(23)]
at = mark()
c, x = route('POST', '/api/token/import', 'fulladmin', {'files': files})
ok('6 23 token files imported: as before', c == 200 and len(x['done']) == 23 and all(str(o['said']).startswith('imported') for o in x['done']), (c, x))
ev = [r['words'] for r in since(at) if 'imported 23 token file(s)' in r['words']]
ok('6 ...the names written down, the first 20 and how many more', ev and 'imp00@fnol.loc' in ev[0] and 'imp19@fnol.loc' in ev[0]
   and 'imp20@fnol.loc' not in ev[0] and ev[0].endswith('and 3 more') and 'JBSWY' not in ev[0], ev)

# ---- 7 clients, realms, directories, accounts: what changed --------------------------------------------
c, x = route('POST', '/api/clients', body={'action': 'save', 'client': {'name': 'vpn1', 'address': '10.0.0.1', 'secret': 'S3cret-one-1234567', 'note': 'old'}})
ok('7 a client made: as before', c == 200 and x['id'], (c, x))
cid = x['id']
ok('7 ...written down as made', 'adm-fulladmin made the RADIUS client vpn1 (10.0.0.1)' in last_event()['words'], last_event())
c, x = route('POST', '/api/clients', body={'action': 'save', 'client': {'id': cid, 'name': 'vpn1', 'address': '10.0.0.2', 'secret': 'S3cret-two-7654321', 'note': 'new'}})
w = last_event()['words']
ok('7 a client changed: as before', c == 200 and x['id'] == cid, (c, x))
ok('7 ...what changed, old -> new; of the secret only that it did', 'address 10.0.0.1 -> 10.0.0.2' in w and 'note old -> new' in w
   and 'the shared secret was changed' in w and 'S3cret' not in w, w)
c, x = route('POST', '/api/clients', body={'action': 'save', 'client': {'id': cid, 'name': 'vpn1', 'address': '10.0.0.2', 'note': 'new'}})
ok('7 ...saved again as it is: said so', c == 200 and last_event()['words'].endswith(': nothing changed'), last_event())
c, x = route('POST', '/api/directories', body={'action': 'save', 'directory': {'name': 'corp', 'hosts': 'dc1.corp.loc', 'tls': 'none', 'port': 389, 'base': 'DC=corp,DC=loc', 'bind_dn': 'CN=svc,DC=corp,DC=loc', 'bind_pw': 'Bind-pw-1'}})
ok('7 a directory made: as before', c == 200 and x['id'], (c, x))
did = x['id']
c, x = route('POST', '/api/directories', body={'action': 'save', 'directory': {'id': did, 'name': 'corp', 'hosts': 'dc2.corp.loc', 'tls': 'none', 'port': 389, 'base': 'DC=corp,DC=loc', 'bind_dn': 'CN=svc,DC=corp,DC=loc', 'bind_pw': 'Bind-pw-2'}})
w = last_event()['words']
ok('7 a directory changed: the server old -> new, the bind password only said', c == 200 and 'hosts dc1.corp.loc -> dc2.corp.loc' in w
   and 'the bind password was changed' in w and 'Bind-pw' not in w, (c, w))
c, x = route('POST', '/api/realms', body={'action': 'save', 'realm': {'name': 'fnol', 'suffix': 'fnol.loc', 'directory': 'corp', 'lookup': 'upn', 'auth_mode': 'otp', 'note': 'a'}})
ok('7 a realm made: as before', c == 200 and x['id'], (c, x))
rid = x['id']
c, x = route('POST', '/api/realms', body={'action': 'save', 'realm': {'id': rid, 'name': 'fnol', 'suffix': 'fnol.loc', 'directory': 'corp', 'lookup': 'sam', 'auth_mode': 'otp', 'note': 'a'}})
ok('7 a realm changed: what changed', c == 200 and 'adm-fulladmin saved the realm fnol: lookup upn -> sam' in last_event()['words'], last_event())
st.add_account('carl', 'readonly', PW, must_change=0)
c, x = route('POST', '/api/users', body={'action': 'role', 'name': 'carl', 'role': 'tokenadmin'})
ok('7 a role changed: as before, old -> new', c == 200 and x == {'message': 'saved'} and '(was ' in last_event()['words']
   and last_event()['who'] == 'adm-fulladmin', (c, last_event()))
route('POST', '/api/firewall', body={'action': 'rule_add', 'rule': {'action': 'accept', 'proto': 'tcp', 'port': '8443', 'source': '10.1.0.0/16', 'scope': 'all'}})
fw = json.loads(st.get_meta('fw:conf') or '{}').get('rules') or []
if fw:
    c, x = route('POST', '/api/firewall', body={'action': 'rule_drop', 'id': fw[0]['id']})
    ok('7 a firewall rule taken away: as before, which one said', c == 200 and x == {'message': 'gone'} and
       'took a firewall rule away: accept tcp 8443 from 10.1.0.0/16' in last_event()['words'], (c, last_event()))
else:
    ok('7 a firewall rule to take away', False, st.get_meta('fw:conf'))

# ---- 8 RADIUS tests -------------------------------------------------------------------------------
_rd, _re = m.radtest_do, m.radtest_elsewhere
m.radtest_do = lambda store, daemon, by, src, b: {'result': 'reject', 'reason': 'wrong code', 'how': 'udp', 'node': 'fx357'}
at = mark()
c, x = route('POST', '/api/radtest', 'tokenadmin', {'user': 'ann@fnol.loc', 'password': 'pw-and-123456'})
ok('8 a RADIUS test here: the answer as it came', c == 200 and x['result'] == 'reject', (c, x))
ok('8 ...written down: who, which name, which node, how, what came of it', has(
    since(at), 'adm-tokenadmin tested a sign-in of ann@fnol.loc on fx357, over RADIUS to 127.0.0.1: reject - wrong code',
    who='adm-tokenadmin') and not any('123456' in r['words'] or 'pw-and' in r['words'] for r in since(at)), since(at))


def _far(store, node, by, src, b):
    raise m.ApiError(504, '%s did not answer the test within 25 s' % node)


m.radtest_elsewhere = _far
at = mark()
c, x = route('POST', '/api/radtest', 'tokenadmin', {'user': 'ann@fnol.loc', 'password': 'pw', 'node': 'other', 'how': 'direct'})
ok('8 a test on the other node that did not answer: as before', c == 504, (c, x))
ok('8 ...written down too', has(since(at), 'tested a sign-in of ann@fnol.loc on other, straight to the checks: it could not be made',
                                level='warn'), since(at))
m.radtest_do, m.radtest_elsewhere = _rd, _re

# ---- 9 tests and probes asked of every node; the directory ---------------------------------------------
_na, _nr = m.node_ask, m.node_ask_results
m.node_ask = lambda daemon, kind, args, by: {'id': 'x%s' % kind, 'nodes': ['fx357']}
m.node_ask_results = lambda store, kind, ident: {'fx357': {'id': ident, 'ok': kind != 'dircheck', 'error': 'no server answered'}, 'fx358': None}
m.CONFIG['isemon'] = 1
at = mark()
c, x = route('POST', '/api/isemon', body={'action': 'test', 'as_user': 'tester'})
ok('9 a test line to isemon: as before', c == 200 and x['id'] == 'xisemon', (c, x))
for _ in range(3):
    c, x = route('POST', '/api/isemon', body={'action': 'result', 'id': 'xisemon'})
ok('9 ...its result asked three times: as before', c == 200 and x['nodes']['fx357']['ok'] is True, (c, x))
ok('9 ...the ask and each node\'s answer written down once', has(since(at), 'adm-fulladmin sent a test line to isemon from every node as a right sign-in of tester')
   and len([r for r in since(at) if 'tested a line to isemon on fx357: it works' in r['words']]) == 1, since(at))


class AD(object):
    name = 'corp'

    def check(self):
        return {'name': 'corp', 'servers': [{'host': 'dc1', 'ok': True}, {'host': 'dc2', 'ok': False}], 'ok': False}

    def find_groups(self, like, limit=5000):
        return ['VPN users', 'VPN admins']

    def find_user(self, who, how='upn'):
        return {'dn': 'CN=Ann,DC=corp,DC=loc', 'mail': 'ann@fnol.cz', 'display': 'Ann', 'mobile': '+420777'} if 'ann' in who else None

    def find_users(self, like, limit=20):
        return [{'upn': 'ann@fnol.loc', 'sam': 'ann', 'display': 'Ann', 'mail': 'ann@fnol.cz', 'disabled': False}]

    def groups_of(self, entry, nested=True):
        return []


d.dirs['corp'] = AD()
m.CONFIG['admin_directory'] = 'corp'
at = mark()
c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'check', 'name': 'corp'})
ok('9 a directory checked: as before', c == 200 and x['check']['ok'] is False, (c, x))
ok('9 ...written down with the result', has(since(at), 'adm-tokenadmin tested the directory corp from fx357: 1 of 2 server(s) answer', level='warn'), since(at))
for like in ('V', 'VP', 'VPN'):
    c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'groups', 'name': 'corp', 'like': like})
ok('9 groups looked up as typed: as before, written down once a minute', c == 200 and x['groups'] == ['VPN users', 'VPN admins'] and
   len([r for r in since(at) if 'looked up groups in the directory corp' in r['words']]) == 1, since(at))
c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'lookup', 'name': 'corp', 'user': 'ann@fnol.loc'})
ok('9 a person looked up: as before, written down', c == 200 and x['entry']['mail'] == 'ann@fnol.cz' and
   has(since(at), 'adm-tokenadmin looked up ann@fnol.loc in the directory corp', who='adm-tokenadmin'), (c, since(at)))
c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'whois', 'user': 'ann@fnol.loc', 'kind': 'account'})
ok('9 whois: as before, written down', c == 200 and x['entry']['dn'] and has(since(at), 'adm-tokenadmin looked at ann@fnol.loc in the directory corp'), (c, since(at)))
for like in ('a', 'an', 'ann'):
    c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'people', 'like': like, 'directory': 'corp'})
ok('9 people as a name is typed: as before, written down once a minute', c == 200 and x['people'][0]['name'] == 'ann@fnol.loc' and
   len([r for r in since(at) if 'looked up people in the directory corp' in r['words']]) == 1, since(at))
c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'check_all', 'name': 'corp'})
c, x = route('POST', '/api/directories', 'tokenadmin', {'action': 'result', 'id': 'xdircheck'})
ok('9 a directory checked from every node: as before, the ask and the answer written down', c == 200 and 'fx357' in x['nodes'] and
   has(since(at), 'tested the directory corp from every node') and has(since(at), 'tested the directory on fx357: it failed - no server answered'), since(at))
at = mark()
for _ in range(2):
    c, x = route('POST', '/api/mail', 'tokenadmin', {'action': 'mail_of', 'user': 'ann@fnol.loc'})
ok('9 a person\'s mail address from the directory: as before', c == 200 and x == {'mail': 'ann@fnol.cz', 'display': 'Ann', 'mobile': '+420777'}, (c, x))
ok('9 ...written down once a minute', len([r for r in since(at) if 'looked up the mail address and mobile number of ann@fnol.loc' in r['words']]) == 1, since(at))
m.node_ask, m.node_ask_results = _na, _nr

# ---- 10 the service's log, the configuration, the database, upgrades, the web --------------------------
at = mark()
c, x = route('GET', '/api/log', args={'lines': 50})
ok('10 the log of the service read: as before, written down', c == 200 and 'lines' in x and
   has(since(at), 'adm-fulladmin read the last 50 lines of the log of the service', who='adm-fulladmin'), (c, since(at)))
c, x = route('GET', '/api/export')
ok('10 the configuration exported without secrets: as before, written down', c == 200 and 'config' in x and
   has(since(at), 'adm-fulladmin exported the configuration (without the secrets)'), since(at))
st.db.run('INSERT INTO events (ts, kind, level, who, words, node) VALUES (?, ?, ?, ?, ?, ?)', (1.0, 'x', 'info', '', 'ancient', 'fx357'))
m.CONFIG['retain_events_days'] = 30
c, x = route('POST', '/api/db', body={'action': 'tidy'})
ok('10 the database tidied: as before', c == 200 and x['message'].startswith('tidied: '), (c, x))
ok('10 ...what went written down', '1 row(s) of events' in last_event()['words'] and last_event()['level'] == 'warn'
   and last_event()['who'] == 'adm-fulladmin', last_event())
c, x = route('POST', '/api/db', body={'action': 'try', 'settings': {'db_engine': 'sqlite'}})
ok('10 a database tried: as before, written down', c == 200 and x.get('reached') is True and 'adm-fulladmin tried' in last_event()['words']
   and 'it answers' in last_event()['words'], (c, last_event()))
c, x = route('POST', '/api/upgrade', body={'action': 'forget'})
ok('10 an upgrade package forgotten: as before, written down', c == 200 and x.get('message') == 'the package is forgotten' and
   'adm-fulladmin threw away the package fetched for an upgrade' in last_event()['words'], (c, last_event()))
c, x = route('POST', '/api/web', body={'action': 'retry', 'node': 'fx357'})
ok('10 the web server asked again: as before, written down', c == 200 and x['message'] == 'fx357 tries again within a few seconds'
   and 'adm-fulladmin asked fx357 to put in the settings of its web server again' in last_event()['words'], (c, last_event()))
c, x = route('POST', '/api/web', body={'action': 'tls_csr_drop', 'target': 'fx357'})
ok('10 a certificate request thrown away: as before, written down', c == 200 and
   'threw away the certificate request (there was none) of fx357' in last_event()['words'], (c, last_event()))

# ---- 11 the enrolment pages ---------------------------------------------------------------------
m.CONFIG.update(portal=1, portal_reissue=1)
route('POST', '/api/token', 'fulladmin', {'action': 'enroll', 'name': 'cid@fnol.loc', 'kind': 'mail', 'dest': 'cid.home@fnol.cz'})
P = st.session_new('portal', 'cid@fnol.loc', '', '10.9.8.7', 1, data={'gate_ok': 1})
at = mark()
c, x = call('POST', '/api/portal/sendold', {}, P)
ok('11 a code sent to replace the token: as before', c == 200 and x.get('sent_to') and 'cid.home@fnol.cz' != x['sent_to'], (c, x))
ok('11 ...written down, where masked, never the code', has(since(at), 'cid@fnol.loc had a code sent by mail to %s' % x['sent_to'], who='cid@fnol.loc')
   and not any('cid.home@fnol.cz' in r['words'] for r in since(at)), since(at))
s_ = st.session_get(P, 'portal', 9999)
st.session_merge(s_['id'], {'verify': {'code': m.code_hash('cid@fnol.loc', '123456'), 'exp': time.time() + 300, 'kind': 'mail', 'dest': 'x@fnol.cz'}})
at = mark()
c, x = call('POST', '/api/portal/verify', {'code': '654321'}, P)
ok('11 a wrong address-check code: as before', c == 403 and 'not the code' in x['error'], (c, x))
ok('11 ...written down as a refusal, with who', has(since(at), 'cid@fnol.loc was refused POST /api/portal/verify', who='cid@fnol.loc', level='warn')
   and not any('654321' in r['words'] for r in since(at)), since(at))
at = mark()
c, x = call('POST', '/api/portal/confirm', {'code': '999999'}, P)
ok('11 a confirm that failed: as before', c == 200 and x['good'] is False, (c, x))
ok('11 ...written down', has(since(at), 'cid@fnol.loc could not confirm their token', who='cid@fnol.loc') and
   not any('999999' in r['words'] for r in since(at)), since(at))
at = mark()
c, x = call('POST', '/api/portal/logout', {}, P)
ok('11 signed out of the enrolment pages: as before, written down', c == 200 and x.get('ok') is True and
   has(since(at), 'cid@fnol.loc signed out of the enrolment pages', who='cid@fnol.loc') and not st.session_get(P, 'portal', 9999), (c, since(at)))

# ---- 12 every event of this file with its who ----------------------------------------------------
src = open(V + '/otp.py').read()
ok('12 the helpers are in', '# ---- every action in the events, for a SIEM (1.0.357)' in src and
   'def event_sparing(' in src and 'def refusal_note(' in src)
print('STATUSES ' + json.dumps(STATUSES))
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
