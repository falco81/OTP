# t_fix.py VERSION - 1.0.351: the protections in the monitoring. A sandbox of its own (sqlite, SNMPv3 on):
# SNMP .18 (otpProtection) asked as a monitor asks it (pysnmp, authPriv) - the sign-in protection of RADIUS on,
# a place blocked by its names and one only counted, an administrator's name refused and the addresses counted,
# a token locked out - each counted where it belongs, of the type OTP-MIB says; Prometheus (the same counts);
# all cleared at once - back to 0. Then the template checked (t_zabbix) and the SNMP objects of 1.0.281 again
# (t_snmp281: every OID the template asks with get[] answered).
import os, sys, json, time, subprocess, urllib.request, tempfile, atexit, re

VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.351'
V = '/home/claude/build/out/otp-%s' % VER
HERE = os.path.dirname(os.path.abspath(__file__))
D = tempfile.mkdtemp(prefix='otp-r351-')
os.makedirs(D + '/run')
API, RAD, PORT = 30351, 36351, 16351
SECRET = 'r351-radius-secret'
json.dump({'db_engine': 'sqlite', 'radius_bind': '127.0.0.1', 'radius_auth_port': RAD, 'radius_acct_port': RAD + 1,
           'api_port': API, 'node_name': 'mon1'}, open(D + '/config.json', 'w'))
env = dict(os.environ, OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STAY_ROOT='1')
os.environ.update(env)
sys.path.insert(0, V)
sys.argv = ['x']
import otp  # noqa: E402
otp.load_config(saved=None)
st = otp.Storage(otp.open_db())
st.db.make_tables()
otp.sealing_key(make=True)
st.add_account('local', 'fulladmin', 'Local-Admin-Pass-351!', must_change=0)
st.realm_save({'name': 'mon', 'suffix': 'mon.test', 'lookup': 'none', 'auth_mode': 'otp', 'enabled': 1,
               'methods': ['totp']})
st.client_save({'name': 'vpn', 'address': '127.0.0.0/8', 'secret': SECRET})
tk = otp.Tokens(st)
for n in ('lk', 'ok1'):
    tk.enroll(n + '@mon.test', 'test')
d = subprocess.Popen([sys.executable, V + '/otp.py', '--daemon'], env=env, stdout=open(D + '/d.out', 'w'),
                     stderr=subprocess.STDOUT)
atexit.register(lambda: (d.terminate(), d.wait(10)))
for _ in range(60):
    if os.path.exists(D + '/run/api-token'):
        break
    time.sleep(0.5)
time.sleep(4)
TOK = open(D + '/run/api-token').read().strip()
R = []


def ok(w, c, more=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + w + ((' (%s)' % (str(more)[:400],)) if more and not c else ''), flush=True)


def call(path, body=None, sess=None, ip='127.0.0.1'):
    h = {'X-Otp-Token': TOK, 'Content-Type': 'application/json', 'X-Otp-Client': ip}
    if sess:
        h['X-Otp-Session'] = sess
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (API, path), data=json.dumps(body).encode() if body is not None else None,
                                 headers=h, method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b'{}')
        except ValueError:
            return e.code, {}


PY = '/tmp/claude-0/snmpvenv/bin/python'
ASK = HERE + '/../snmp/pysnmp_ask.py'
AP, PP = 'auth-passphrase-351!', 'priv-passphrase-351?'


def ask(do, oids):
    q = {'port': PORT, 'user': 'otpmon', 'auth': 'SHA-256', 'ap': AP, 'priv': 'AES-128', 'pp': PP, 'do': do, 'oids': oids}
    got = subprocess.run([PY, ASK, json.dumps(q)], capture_output=True, text=True, timeout=120)
    try:
        return json.loads(got.stdout.strip().split('\n')[-1])
    except (ValueError, IndexError):
        return {'error': (got.stdout + got.stderr)[-300:], 'vars': []}


B = '1.3.6.1.4.1.8072.9999.9999.7.18'


def prot():
    time.sleep(11)                                      # the agent answers from what it counted up to 10 s ago
    r = ask('walk', [B])
    return {a[len(B) + 1:]: (t, v) for a, t, v in r.get('vars') or []}, r.get('error')


def rad(user, pw, place):
    try:
        code, words, _ = otp.radius_ask('127.0.0.1', RAD, SECRET, user, pw, timeout=8, tries=2,
                                        extra=[('Calling-Station-Id', place)])
    except Exception as e:                              # noqa: BLE001
        return str(e)
    return {2: 'accept', 3: 'reject'}.get(code, str(code))


S = call('/api/auth/login', {'name': 'local', 'password': 'Local-Admin-Pass-351!'})[1]['token']
c, x = call('/api/settings', {'settings': {
    'snmp': 1, 'snmp_port': PORT, 'snmp_bind': '127.0.0.1', 'snmp_user': 'otpmon', 'snmp_auth': 'SHA-256',
    'snmp_priv': 'AES-128', 'snmp_auth_pass': AP, 'snmp_priv_pass': PP, 'metrics': 1,
    'radius_guard': 1, 'radius_guard_tries': 8, 'radius_guard_names': 4, 'radius_guard_window_min': 5,
    'radius_guard_block_min': 5, 'login_tries': 3, 'login_wait_min': 5, 'lockout_after': 6, 'lockout_min': 5}}, S)
ok('SNMPv3, the metrics and the protections switched on (%s)' % c, c == 200, x)
time.sleep(7)

# ---- nothing held yet ----
p, err = prot()
ok('.18 walked: six objects (%s)' % err, not err and sorted(p) == ['%d.0' % i for i in range(1, 7)], sorted(p))
ok('... the protection on: otpProtGuardOn 1, an Integer', p.get('1.0') == ('Integer32', '1') or
   (p.get('1.0', ('',))[0].startswith('Integer') and p['1.0'][1] == '1'), p.get('1.0'))
ok('... the five counts Gauge32, each 0', all(p.get('%d.0' % i) == ('Gauge32', '0') for i in range(2, 7)),
   [p.get('%d.0' % i) for i in range(2, 7)])

# ---- a place blocked by its names, another only counted ----
for i in range(4):
    rad('ghost%d@mon.test' % i, '123456', '10.7.7.7')
rad('ok1@mon.test', '000000', '10.7.7.8')        # a wrong code of a real token: the place counted, not blocked
# ---- the administrators' sign-in: one name refused (3 x 4 from 12 addresses), each address counted ----
codes = [call('/api/auth/login', {'name': 'local', 'password': 'wrong'}, ip='10.31.0.%d' % i)[0] for i in range(1, 13)]
c, _ = call('/api/auth/login', {'name': 'local', 'password': 'Local-Admin-Pass-351!'}, ip='10.31.0.50')
ok('the name refused at the 13th - the right password too (%s)' % c, codes == [401] * 12 and c == 429, codes)
# ---- a token locked out by its wrong codes ----
st.db.run('UPDATE tokens SET locked_until = ?, failures = 6 WHERE name = ?', (time.time() + 600, 'lk@mon.test'))
p, err = prot()
rows = call('/api/lockouts', sess=S)[1]
mine = [r for n in rows.get('nodes') or [] for r in n.get('rows') or []]
v = {k: int(t[1]) for k, t in p.items() if t[1].lstrip('-').isdigit()}
ok('a place blocked by its names: otpProtPlacesBlocked 1', v.get('2.0') == 1, (v, mine))
ok('the other place only counted: otpProtPlacesCounted 1', v.get('3.0') == 1, v)
ok('the administrator\'s name refused: otpProtSignInBlocked 1', v.get('4.0') == 1, v)
ok('the twelve addresses counted, not refused: otpProtSignInCounted 12', v.get('5.0') == 12, v)
ok('the token locked out: otpProtTokensLocked 1', v.get('6.0') == 1, v)
ok('... as Lockouts lists them (places 2, names and addresses 13, the token 1)',
   len([r for r in mine if r.get('by') == 'place']) == 2 and
   len([r for r in mine if r.get('by') in ('name', 'address')]) == 13 and
   [r.get('who') for r in mine if r.get('by') == 'token'] == ['lk@mon.test'],
   [(r.get('by'), r.get('who'), r.get('locked')) for r in mine if r.get('by') != 'address'] +
   [len([r for r in mine if r.get('by') == 'address'])])

# ---- Prometheus: the same ----
c, x = call('/api/metrics', {'action': 'preview'}, S)
t = x.get('text') or ''


def metric(name, labels=''):
    m = re.search(r'^%s%s (\S+)$' % (re.escape(name), re.escape(labels)), t, re.M)
    return float(m.group(1)) if m else None


ok('Prometheus: otp_guard_on 1', metric('otp_guard_on') == 1, t[-600:])
ok('Prometheus: otp_lockouts by place - blocked 1, counted 1',
   metric('otp_lockouts', '{by="place",state="blocked"}') == 1 and metric('otp_lockouts', '{by="place",state="counted"}') == 1,
   re.findall(r'^otp_lockouts.*$', t, re.M))
ok('Prometheus: otp_lockouts by sign-in - blocked 1, counted 12',
   metric('otp_lockouts', '{by="signin",state="blocked"}') == 1 and metric('otp_lockouts', '{by="signin",state="counted"}') == 12,
   re.findall(r'^otp_lockouts.*$', t, re.M))
ok('Prometheus: otp_tokens_locked 1', metric('otp_tokens_locked') == 1, re.findall(r'^otp_tokens_locked.*$', t, re.M))
ok('Prometheus: each new one with its HELP and TYPE',
   all('# TYPE %s gauge' % n in t and '# HELP %s ' % n in t for n in ('otp_guard_on', 'otp_lockouts', 'otp_tokens_locked')))

# ---- all cleared, the token unlocked: back to 0 ----
c, x = call('/api/lockouts', {'action': 'clear_all'}, S)
c2, x2 = call('/api/token', {'action': 'unlock', 'name': 'lk@mon.test'}, S)
ok('cleared all, the token unlocked (%s %s)' % (c, c2), c == 200 and c2 == 200, (x, x2))
time.sleep(1)
p, err = prot()
ok('... every count back to 0', all(p.get('%d.0' % i, ('', ''))[1] == '0' for i in range(2, 7)), p)
c, x = call('/api/settings', {'settings': {'radius_guard': 0}}, S)
time.sleep(2)
p, err = prot()
ok('the protection off: otpProtGuardOn 0', p.get('1.0', ('', ''))[1] == '0', p.get('1.0'))
ok('the daemon broke nowhere (no stack trace in its log)', 'Traceback' not in open(D + '/d.out').read())

# ---- without login_fails (a process with no daemon): nothing, no error ----
ok('protect_counts of a process with no daemon state: zeros',
   otp.protect_counts(object()) == {'places_blocked': 0, 'places_counted': 0, 'signin_blocked': 0, 'signin_counted': 0})


def sub(d, f):
    got = subprocess.run([sys.executable, f, VER], cwd=os.path.join(HERE, '..', d), capture_output=True, text=True,
                         timeout=1800)
    last = [l for l in got.stdout.splitlines() if l.startswith('ALL ')]
    fails = [l for l in got.stdout.splitlines() if l.startswith('FAIL')]
    ok('%s/%s: %s' % (d, f, last[-1] if last else '(nothing said)'),
       last and not fails and 'Traceback' not in got.stdout + got.stderr, fails[:5] or (got.stdout + got.stderr)[-400:])


d.terminate()
d.wait(10)
sub('r281', 't_zabbix.py')
sub('r281', 't_snmp281.py')
print('ALL %d / %d' % (sum(R), len(R)))
