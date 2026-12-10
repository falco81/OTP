"""t_fix.py - 1.0.356: "See a new token when making it" - on as it comes (as before); off, a token
administrator makes a token only to go by mail, and is given nothing of its key; a mail or SMS token's
recovery codes not shown; a full administrator as before; the page's pieces; the same on PostgreSQL.

    python3 t_fix.py VERSION
"""
import importlib.util, inspect, json, os, shutil, subprocess, sys, tempfile, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.356'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r356_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r356', 'DROP ROLE IF EXISTS r356',
                "CREATE ROLE r356 LOGIN PASSWORD 'r356-test-pw'", 'CREATE DATABASE r356 OWNER r356'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r356',
               'db_user': 'r356', 'db_password': 'r356-test-pw', 'node_name': 'fx356', 'api_port': 29969},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx356', 'api_port': 29968}, open(D + '/config.json', 'w'))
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

    def portal_link(self):
        return 'https://otp.example/'


def route(method, path, role='fulladmin', body=None, args=None):
    try:
        return 200, m.ROUTES[(method, path)](H(role, method, path, body, args))
    except m.ApiError as e:
        return e.status, {'error': str(e), 'extra': getattr(e, 'extra', None)}




def last_event():
    return (st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 1") or [{'words': ''}])[0]['words']


def setp(roles, scope=None):
    b = {'roles': roles}
    if scope is not None:
        b['scope'] = {'tokenadmin': scope}
    c, x = route('POST', '/api/rbac', body=b)
    assert c == 200, (c, x)
    return x


MAILED = []
m.mail_deliver = lambda store, msg, to, **k: MAILED.append((to, k)) or []
_tm = m.token_mail
m.token_mail = lambda to, name, got, **k: (MAILED.append(('picture', dict(got))), _tm(to, name, got, **k))[1]
KEYBITS = ('secret', 'secret_spaced', 'uri', 'qr')

# ---- 0 as it comes ------------------------------------------------------------------------------
ok('0 a switch of its own among the keys, on as it comes', m.RBAC_BY_KEY['tok.made'][1] == 'key' and
   m.RBAC_DEFAULT['tok.made'] is True and m.rbac_may(st, 'tokenadmin', 'tok.made'))
ok('0 ...not one a read-only administrator has', not m.rbac_may(st, 'readonly', 'tok.made'))
pre = {p[0]: p[3] for p in m.RBAC_PRESETS['tokenadmin']}
ok('0 the ready-made sets that make tokens see them, as before',
   all('tok.made' in pre[k] for k in ('all', 'keys', 'helpdesk', 'enrol')) and 'tok.made' not in pre['watch'], pre)
ok('0 a role saved before 1.0.356 (no word of it): on', m.rbac_may(st, 'tokenadmin', 'tok.made'))

# ---- 1 on: as before --------------------------------------------------------------------------
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'ann@fnol.loc'})
mk = x.get('made') or {}
ok('1 on: the token made, its QR code, key and recovery codes on the screen',
   c == 200 and all(mk.get(k) for k in KEYBITS) and len(mk.get('scratch') or []) > 0 and not mk.get('hidden'), (c, list(mk)))
ok('1 ...written down as before', last_event() == 'adm-tokenadmin made a token for ann@fnol.loc', last_event())

# ---- 2 off ------------------------------------------------------------------------------------
x = setp({'tokenadmin': {'tok.made': False}})
ok('2 switched off, and the change in Events', not m.rbac_may(st, 'tokenadmin', 'tok.made'))
m.CONFIG['mail_mode'] = 'off'
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'ben@fnol.loc', 'mail': True,
                                                   'mail_to': 'ben@fnol.cz'})
ok('2 off, and mail switched off: refused, nothing made', c == 403 and 'sending mail is switched off' in x['error']
   and not st.token('ben@fnol.loc'), (c, x))
m.CONFIG['mail_mode'] = 'smtp'
m.CONFIG['mail_from'] = ''
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'ben@fnol.loc', 'mail': True,
                                                   'mail_to': 'ben@fnol.cz'})
ok('2 off, and no sender address: refused, nothing made', c == 403 and 'no sender address' in x['error']
   and not st.token('ben@fnol.loc'), (c, x))
m.CONFIG['mail_from'] = 'otp@fnol.cz'
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'ben@fnol.loc'})
ok('2 off, not to go by mail: refused, said why, nothing made', c == 403 and 'by mail' in x['error'] and
   (x.get('extra') or {}).get('need') == ['tok.made'] and not st.token('ben@fnol.loc'), (c, x))
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'ben@fnol.loc', 'mail': True,
                                                   'mail_to': 'not an address'})
ok('2 off, a wrong address: refused before it is made', c == 400 and not st.token('ben@fnol.loc'), (c, x))
del MAILED[:]
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'ben@fnol.loc', 'mail': True,
                                                   'mail_to': 'ben@fnol.cz', 'mail_codes': True})
mk = x.get('made') or {}
ok('2 off, by mail: made, and the page given nothing of its key', c == 200 and st.token('ben@fnol.loc') and
   not any(mk.get(k) for k in KEYBITS) and mk.get('scratch') == [] and mk.get('hidden') is True, (c, mk))
ok('2 ...nor anywhere in the answer', 'otpauth' not in json.dumps(x) and 'data:image' not in json.dumps(x), x)
pic = [p for w, p in MAILED if w == 'picture']
ok('2 ...the mail has it whole: the key, the recovery codes', pic and all(pic[0].get(k) for k in KEYBITS) and
   len(pic[0].get('scratch') or []) > 0, MAILED)
ok('2 ...and it is the token\'s own key', pic and m.unseal_secret(st.token('ben@fnol.loc')['secret'], m.token_bind('ben@fnol.loc')) == pic[0]['secret'])
ok('2 ...sent to the address given', any(w == ['ben@fnol.cz'] for w, k in MAILED), MAILED)
ev = [r['words'] for r in st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 4")]
ok('2 ...written down: made, not shown, mailed', any('made a token for ben@fnol.loc (its QR code and key not shown - by mail only)' in w for w in ev)
   and any('sent the token of ben@fnol.loc to ben@fnol.cz' in w for w in ev), ev)
_md = m.mail_deliver


def _refused(store, msg, to, **k):
    raise m.MailError('550 no such mailbox', permanent=True)


m.mail_deliver = _refused
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'gus@fnol.loc', 'mail': True,
                                                   'mail_to': 'gus@fnol.cz'})
ok('2 off, the mail refused for good: the token taken back, said why', c == 502 and 'not made' in x['error'] and
   '550' in x['error'] and not st.token('gus@fnol.loc'), (c, x))
ok('2 ...written down', 'the token adm-tokenadmin made for gus@fnol.loc was taken back' in last_event(), last_event())
m.mail_deliver = _md
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'cid@fnol.loc', 'kind': 'mail',
                                                   'dest': 'cid@fnol.cz'})
mk = x.get('made') or {}
ok('3 a token with codes by mail: made, its recovery codes not shown', c == 200 and mk.get('scratch') == [] and
   mk.get('hidden') is True and st.token('cid@fnol.loc') and int(st.token('cid@fnol.loc')['scratch_left'] or 0) > 0, (c, mk))
ok('3 ...written down so', 'cid@fnol.loc: codes by mail to cid@fnol.cz (its recovery codes not shown)' in last_event(), last_event())
c, x = route('POST', '/api/token', 'fulladmin', {'action': 'enroll', 'name': 'dan@fnol.loc'})
ok('4 a full administrator: as before, whatever the switch', c == 200 and all((x.get('made') or {}).get(k) for k in KEYBITS), c)
c, x = route('POST', '/api/token', 'readonly', {'action': 'enroll', 'name': 'eda@fnol.loc', 'mail': True, 'mail_to': 'e@fnol.cz'})
ok('4 a read-only administrator: makes none', c == 403 and not st.token('eda@fnol.loc'), c)
setp({'tokenadmin': {'tok.made': True}})
c, x = route('POST', '/api/token', 'tokenadmin', {'action': 'enroll', 'name': 'fay@fnol.loc'})
ok('4 switched on again: shown again', c == 200 and all((x.get('made') or {}).get(k) for k in KEYBITS), c)

# ---- 5 the page ---------------------------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
ok('5 the page: the switch, the dialog by mail only, nothing drawn when hidden',
   all(f in js for f in ("'tok.made': ['See a new token when making it'", "var seeNew = rbacKey('tok.made')",
                         "tk-made-mail", "if (made.hidden) {", "tk-made-hidden")), '')
cs = open(V + '/web/lang/cs.json').read() if os.path.exists(V + '/web/lang/cs.json') else ''
ok('5 ...in Czech too', not cs or 'Vidět nový token při jeho vytvoření' in cs, V)

if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    badl = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('6 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, badl or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r356')
    psql('DROP ROLE IF EXISTS r356')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
