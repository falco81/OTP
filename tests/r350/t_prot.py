"""t_prot.py VERSION - every protection against guessing, each as its settings say and none spilling into
another, while the server is under heavy load (RADIUS and the pages hammered by threads of its own).

RADIUS (the place = Calling-Station-Id):
  the token's pause (rate_limit_tries in rate_limit_s): right code refused while paused, refusals in the
  pause not counted toward the lockout, a right code afterwards let in and the count back to 0;
  the token's lockout (lockout_after, lockout_min) reached across a pause; let in after its time; unlocked
  by an administrator at once; a retransmit counted once; the guard of a place (radius_guard): by names,
  by refusals, its own place only - the token of a person refused at a blocked place not counted, the
  same person let in from another place, a trusted place never blocked, no Calling-Station-Id never
  counted, an empty password no guess, cleared by hand, ends by itself; a token locked does not stop
  another person behind the same NAS (a Cisco FTD: one NAS, every person).
The pages: the administrators' sign-in by name and by address, the enrolment pages' own count, the two
apart, apart from RADIUS's places too; all cleared at once from Locked out.
Its own daemon (SQLite) and mock AD; the load is on that daemon.
"""
import os, sys, json, time, subprocess, urllib.request, tempfile, atexit, threading, random, collections
import base64, hmac, hashlib, struct, socket
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.350'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
HERE = os.path.dirname(os.path.abspath(__file__))
D = tempfile.mkdtemp(prefix='otp-prot-')
run = D + '/run'
os.makedirs(run)
LPORT, RPORT, APORT = 23962, 31862, 29862
SECRET = 'prot-test-secret-1'
mock = subprocess.Popen([sys.executable, HERE + '/../cz/mockldap_cz.py', V, str(LPORT)],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
atexit.register(mock.terminate)
mock.stdout.readline()
env = dict(os.environ, OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=run,
           OTP_STAY_ROOT='1')
json.dump({'db_engine': 'sqlite', 'radius_bind': '127.0.0.1', 'radius_auth_port': RPORT,
           'radius_acct_port': RPORT + 1, 'api_port': APORT, 'node_name': 'prot'},
          open(D + '/config.json', 'w'))
os.environ.update(env)
sys.path.insert(0, V)
sys.argv = ['x']
import otp  # noqa: E402
otp.load_config(saved=None)
st = otp.Storage(otp.open_db())
st.db.make_tables()
otp.sealing_key(make=True)
st.directory_save({'name': 'Domena', 'hosts': '127.0.0.1:%d' % LPORT, 'tls': 'none', 'port': 389,
                   'base': 'OU=Česká Lípa,DC=corpnet,DC=loc',
                   'bind_dn': 'otp@corpnet.loc', 'bind_pw': 'the-otp-service-password',
                   'timeout_s': 5, 'user_attr': 'sAMAccountName'})
st.realm_save({'name': 'corpnet.cz', 'suffix': 'corpnet.cz', 'directory': 'Domena', 'lookup': 'upn',
               'auth_mode': 'password_otp', 'enabled': 1, 'groups': [{'group': 'Uživatelé VPN', 'reply': ''}]})
st.realm_save({'name': 'prot', 'suffix': 'prot.test', 'lookup': 'none', 'auth_mode': 'otp', 'enabled': 1,
               'methods': ['totp']})
st.client_save({'name': 'ftd', 'address': '127.0.0.0/8', 'secret': SECRET})
st.add_account('local', 'fulladmin', 'Local-Admin-Pass-153!', must_change=0)
st.add_account('local2', 'fulladmin', 'Local-Admin-Pass-154!', must_change=0)
st.add_account('loadadm', 'fulladmin', 'Local-Admin-Pass-155!', must_change=0)
tk = otp.Tokens(st)
KEY = {}
for n in ['pa', 'lk', 'lk2', 'dd', 'gd', 'gt', 'ok1', 'nc'] + ['load%d' % i for i in range(12)]:
    KEY[n] = tk.enroll(n + '@prot.test', 'test')['secret']
KEY['jcermak'] = tk.enroll('jcermak@corpnet.cz', 'test')['secret']
d = subprocess.Popen([sys.executable, V + '/otp.py', '--daemon'], env=env,
                     stdout=open(D + '/d.out', 'w'), stderr=subprocess.STDOUT)
atexit.register(lambda: (d.terminate(), d.wait(10)))
for _ in range(60):
    if os.path.exists(run + '/api-token'):
        break
    time.sleep(0.5)
time.sleep(4)
TOK = open(run + '/api-token').read().strip()
T0 = time.time()


def call(path, body=None, sess=None, ip='127.0.0.1'):
    h = {'X-Otp-Token': TOK, 'Content-Type': 'application/json', 'X-Otp-Client': ip}
    if sess:
        h['X-Otp-Session'] = sess
    req = urllib.request.Request('http://127.0.0.1:%d' % APORT + path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers=h, method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b'{}')
        except ValueError:
            return e.code, {}
    except Exception as e:                              # noqa: BLE001
        return 0, {'error': str(e)}


R = []


def ok(w, c, more=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + w + (' (%s)' % str(more)[:400] if more and not c else ''), flush=True)


def section(w):
    print('\n== %s ==  (+%.0f s)' % (w, time.time() - T0), flush=True)


S = call('/api/auth/login', {'name': 'local', 'password': 'Local-Admin-Pass-153!'})[1]['token']
adm = lambda path, body=None: call(path, body, S)
SET = {'radius_reject_reason': 1, 'rate_limit_tries': 3, 'rate_limit_s': 20, 'lockout_after': 6,
       'lockout_min': 1, 'radius_guard': 1, 'radius_guard_tries': 8, 'radius_guard_names': 4,
       'radius_guard_window_min': 1, 'radius_guard_block_min': 1, 'radius_guard_trusted': '10.9.9.9',
       'login_tries': 3, 'login_wait_min': 1, 'portal_tries': 3, 'portal_wait_min': 1,
       'radius_dup_window_s': 30, 'portal': 1, 'portal_realm': 'corpnet.cz'}
c, x = adm('/api/settings', {'settings': SET})
ok('the settings taken: %s' % c, c == 200, x)


def totp(sec, off=0):
    s = sec.replace(' ', '').upper()
    key = base64.b32decode(s + '=' * ((8 - len(s) % 8) % 8))
    cnt = int(time.time()) // 30 + off
    h = hmac.new(key, struct.pack('>Q', cnt), hashlib.sha1).digest()
    o = h[-1] & 15
    return '%06d' % ((struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 1000000)


USED = set()


def fresh(n):
    """A right code not used yet: waits for the next step when this one was used."""
    while True:
        c = totp(KEY[n])
        if (n, c) not in USED:
            USED.add((n, c))
            return c
        time.sleep(1)


def ask(user, pw, place=None, nas='127.0.0.1'):
    extra = [('Calling-Station-Id', place)] if place else []
    try:
        code, words, _ = otp.radius_ask('127.0.0.1', RPORT, SECRET, user, pw, nas_ip=nas, timeout=8,
                                        tries=2, extra=extra)
    except Exception as e:                              # noqa: BLE001
        return 'timeout', str(e)
    said = ' '.join(str(v) for k, v in words if k == 'Reply-Message')
    return {2: 'accept', 3: 'reject', 11: 'challenge'}.get(code, str(code)), said


def row(n):
    r = st.db.row('SELECT failures, locked_until, fail_times FROM tokens WHERE name = ?', (n,)) or {}
    return int(r.get('failures') or 0), float(r.get('locked_until') or 0)


def lockrows():
    c, x = adm('/api/lockouts')
    return [r for n in (x.get('nodes') or []) for r in (n.get('rows') or [])]


def places():
    return {r['who']: r for r in lockrows() if r.get('kind') == 'radius-src'}


# ------------------------------------------------------------------------------------------------
# the load: RADIUS and the pages, all the time
# ------------------------------------------------------------------------------------------------
LOAD = collections.Counter()
LBAD = []
STOP = threading.Event()
LS = call('/api/auth/login', {'name': 'loadadm', 'password': 'Local-Admin-Pass-155!'}, ip='127.0.0.2')[1]['token']


def lnote(k, why=None):
    LOAD[k] += 1
    if why and len(LBAD) < 50:
        LBAD.append(why)


def load_radius(i):
    mine = ['load%d' % j for j in range(12) if j % 4 == i]
    used = set()
    while not STOP.is_set():
        r = random.random()
        if r < 0.3:
            n = random.choice(mine)
            c = totp(KEY[n])
            if (n, c) in used:
                time.sleep(0.02)
                continue
            used.add((n, c))
            a, said = ask(n + '@prot.test', c, 'load-ok-%d' % i)
            lnote('right:' + a, None if a == 'accept' else 'load right code %s: %s' % (a, said))
        elif r < 0.6:
            a, said = ask('ghost%d@prot.test' % random.randint(0, 9999), '123456')
            lnote('ghost:' + a, None if a == 'reject' else 'ghost %s' % a)
        else:
            a, said = ask('ghost%d@prot.test' % random.randint(0, 9999), '123456',
                          'load-bad-%d' % random.randint(0, 3000))
            lnote('ghostplace:' + a, None if a == 'reject' else 'ghost at a place %s' % a)


def load_http(i):
    while not STOP.is_set():
        r = random.random()
        if r < 0.5:
            c, x = call('/api/' + random.choice(['tokens', 'events', 'lockouts', 'status', 'dashboard']),
                        sess=LS, ip='127.0.0.2')
            lnote('api:%d' % c, 'api %d %s' % (c, x) if c != 200 else None)
        else:
            c, x = call('/api/portal/login', {'name': 'nobody%d' % random.randint(0, 99999), 'password': 'x'},
                        ip='10.200.%d.%d' % (random.randint(0, 255), random.randint(1, 254)))
            lnote('portal:%d' % c, 'portal %d %s' % (c, x) if c >= 500 or c == 0 else None)


LT = [threading.Thread(target=load_radius, args=(i,), daemon=True) for i in range(4)]
LT += [threading.Thread(target=load_http, args=(i,), daemon=True) for i in range(3)]
for t in LT:
    t.start()
time.sleep(3)

# ------------------------------------------------------------------------------------------------
section('the token\'s pause and its lockout (a trusted place: the guard out of it)')
TR = '10.9.9.9'
t_pause = time.time()
for i in range(3):
    a, s = ask('pa@prot.test', '000000', TR)
    ok('pause: wrong code %d refused as not valid: %s' % (i + 1, s), a == 'reject' and 'Not a valid token' in s, s)
for i in range(3):
    ask('lk@prot.test', '000001', TR)
c_pa = fresh('pa')
a, s = ask('pa@prot.test', c_pa, TR)
ok('pause: the right code refused while paused, the pause said: %s' % s, a == 'reject' and 'Rate-limit' in s, s)
for i in range(5):
    ask('pa@prot.test', '000000', TR)
f, lu = row('pa@prot.test')
ok('pause: the refusals in the pause not counted toward the lockout (3 counted, not locked): %d' % f,
   f == 3 and not lu, (f, lu))
# FTD: one NAS, every person - another person's right code from the same NAS and place
a, s = ask('ok1@prot.test', fresh('ok1'), TR)
ok('FTD: another person behind the same NAS let in while this one is paused', a == 'accept', s)

section('the dedup of a retransmit')
# the same packet three times: counted once
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(5)
pk = otp.radius_ask.__globals__
ident = 77
ra = os.urandom(16)
attrs = pk['attr_bytes']('User-Name', 'dd@prot.test') + pk['attr_bytes']('Calling-Station-Id', TR)
pw = b'000000' + b'\x00' * 10
hid = bytes(x ^ y for x, y in zip(pw, hashlib.md5(SECRET.encode() + ra).digest()))
attrs += bytes([2, 18]) + hid + bytes([4, 6]) + socket.inet_aton('127.0.0.1')
body = attrs + bytes([80, 18]) + b'\x00' * 16
head = struct.pack('>BBH', 1, ident, 20 + len(body))
mac = hmac.new(SECRET.encode(), head + ra + body, hashlib.md5).digest()
packet = head + ra + body[:-16] + mac
answers = []
for i in range(3):
    sock.sendto(packet, ('127.0.0.1', RPORT))
    try:
        answers.append(sock.recvfrom(4096)[0])
    except socket.timeout:
        answers.append(None)
    time.sleep(0.2)
f, _ = row('dd@prot.test')
ok('dedup: a retransmit answered the same each time', answers[0] is not None and len(set(answers)) == 1,
   [a and a[:4] for a in answers])
ok('dedup: a retransmit counted once on the token: %d' % f, f == 1, f)

section('the guard of a place: by names')
P1 = '10.5.5.5'
for i in range(4):
    a, s = ask('ghost-n%d@prot.test' % i, '123456', P1)
a, s = ask('gd@prot.test', fresh('gd'), P1)
ok('guard: after 4 names refused the place is blocked - a right code from it refused: %s' % s,
   a == 'reject' and 'too many wrong sign-ins from' in s, s)
f, lu = row('gd@prot.test')
ok('guard: the person refused at the blocked place not counted on the token: %d' % f, f == 0 and not lu, (f, lu))
a, s = ask('gd@prot.test', fresh('gd'), '10.5.5.6')
ok('guard: the same person let in from another place', a == 'accept', s)
pl = places()
ok('guard: listed as blocked by its names', P1 in pl and pl[P1].get('locked') and 'names' in str(pl[P1].get('why')),
   pl.get(P1))

section('the guard of a place: by refusals - the token\'s own count apart')
P2 = '10.6.6.6'
seen = []
for i in range(8):
    a, s = ask('gt@prot.test', '00000%d' % (i % 10), P2)
    seen.append(s[:40])
f, lu = row('gt@prot.test')
ok('guard: the token counted only its wrong codes, not the refusals of its pause (3): %d' % f, f == 3 and not lu, (f, seen))
a, s = ask('ok1@prot.test', fresh('ok1'), P2)
ok('guard: after 8 refusals the place is blocked for everybody: %s' % s,
   a == 'reject' and 'too many wrong sign-ins from' in s, s)
f, _ = row('ok1@prot.test')
ok('guard: the blocked place counted nothing on the other person\'s token', f == 0, f)

section('never blocked: a trusted place, no Calling-Station-Id, an empty password')
a, s = ask('ok1@prot.test', fresh('ok1'), TR)
ok('trusted: 20 refusals and more from it, never blocked - let in', a == 'accept', s)
ok('trusted: not listed', TR not in places())
for i in range(12):
    ask('ghost-x%d@prot.test' % i, '123456')
a, s = ask('ok1@prot.test', fresh('ok1'))
ok('no Calling-Station-Id: 12 refusals, never counted - let in', a == 'accept', s)
P4 = '10.7.7.7'
for i in range(10):
    ask('nc@prot.test', '', P4)
a, s = ask('nc@prot.test', fresh('nc'), P4)
ok('an empty password ten times: no guess, the place not blocked - let in', a == 'accept', s)
f, _ = row('nc@prot.test')
ok('an empty password: not counted on the token either: %d' % f, f == 0, f)

section('the directory password (password + code): refused before the code, the token not counted')
P5 = '10.8.8.8'
for i in range(3):
    a, s = ask('jcermak@corpnet.cz', 'wrong-pw-%d' % i + totp(KEY['jcermak']), P5)
f, _ = row('jcermak@corpnet.cz')
ok('a wrong directory password refused, the token not counted: %d' % f, a == 'reject' and f == 0, (a, s, f))
pl = places()
ok('...but the place counted it (3 refusals)', P5 in pl and pl[P5].get('fails') == 3, pl.get(P5))

section('the lockout across a pause, unlocked by an administrator')
w = 21 - (time.time() - t_pause)
if w > 0:
    time.sleep(w)
for i in range(3):
    a, s = ask('lk@prot.test', '00000%d' % i, TR)
f, lu = row('lk@prot.test')
ok('lockout: 6 wrong codes across a pause lock the token: %d, locked for %.0f s' % (f, lu - time.time()),
   f == 6 and 50 < lu - time.time() <= 61, (f, lu))
a, s = ask('lk@prot.test', fresh('lk'), TR)
ok('lockout: the right code refused while locked: %s' % s, a == 'reject' and 'Locked out' in s, s)
a, s = ask('pa@prot.test', fresh('pa'), TR)
ok('pause over (20 s): the right code let in', a == 'accept', s)
f, _ = row('pa@prot.test')
ok('pause over: the count back to 0: %d' % f, f == 0, f)
for i in range(3):
    ask('lk2@prot.test', '00000%d' % i, TR)
time.sleep(21)
for i in range(3):
    ask('lk2@prot.test', '00000%d' % i, TR)
f, lu = row('lk2@prot.test')
ok('lockout: a second token locked too', f == 6 and lu > time.time(), (f, lu))
c, x = adm('/api/token', {'action': 'unlock', 'name': 'lk2@prot.test'})
ok('unlock by an administrator: %s' % c, c == 200, x)
a, s = ask('lk2@prot.test', fresh('lk2'), TR)
ok('unlocked: the right code let in at once', a == 'accept', s)

section('the pages: the administrators\' sign-in by name and by address, the enrolment pages apart')
codes = [call('/api/auth/login', {'name': 'local', 'password': 'wrong'}, ip='10.30.0.%d' % i)[0] for i in range(1, 13)]
ok('admin by name: 12 wrong (login_tries 3 x 4) from 12 addresses refused as wrong: %s' % codes, codes == [401] * 12)
c, x = call('/api/auth/login', {'name': 'local', 'password': 'Local-Admin-Pass-153!'}, ip='10.30.0.50')
ok('admin by name: the 13th - even the right password - waits: %s %s' % (c, x.get('error')),
   c == 429 and 'for this name' in str(x.get('error')), x)
c, x = call('/api/auth/login', {'name': 'local2', 'password': 'Local-Admin-Pass-154!'}, ip='10.30.0.1')
ok('admin by name: another administrator from the same address signs in', c == 200, x)
c, x = call('/api/portal/login', {'name': 'local', 'password': 'wrong'}, ip='10.30.0.51')
ok('the enrolment pages count apart: the name waiting on the admin pages is only wrong there (401): %s' % c, c == 401, x)
a, s = ask('ok1@prot.test', fresh('ok1'), '10.30.0.1')
ok('RADIUS apart: a sign-in to the VPN from an address the pages counted, let in', a == 'accept', s)
IPX = '10.31.0.1'
codes = [call('/api/auth/login', {'name': 'who%d' % i, 'password': 'wrong'}, ip=IPX)[0] for i in range(50)]
ok('admin by address: 50 wrong names from one address refused as wrong', codes == [401] * 50, collections.Counter(codes))
c, x = call('/api/auth/login', {'name': 'local2', 'password': 'Local-Admin-Pass-154!'}, ip=IPX)
ok('admin by address: the 51st waits, a right password too: %s %s' % (c, x.get('error')),
   c == 429 and 'from' in str(x.get('error')), x)
c, x = call('/api/auth/login', {'name': 'local2', 'password': 'Local-Admin-Pass-154!'}, ip='10.31.0.2')
ok('admin by address: the same person from another address signs in', c == 200, x)
codes = [call('/api/portal/login', {'name': 'jcermak', 'password': 'wrong-%d' % i}, ip='10.32.0.%d' % i)[0]
         for i in range(1, 13)]
ok('portal by name: 12 wrong (portal_tries 3 x 4) refused as wrong: %s' % codes, codes == [401] * 12)
c, x = call('/api/portal/login', {'name': 'jcermak', 'password': 'Heslo-Žluťoučký-1'}, ip='10.32.0.50')
ok('portal by name: the 13th waits: %s %s' % (c, x.get('error')), c == 429 and 'for this name' in str(x.get('error')), x)
a, s = ask('jcermak@corpnet.cz', 'Heslo-Žluťoučký-1' + fresh('jcermak'), '10.32.0.1')
ok('RADIUS apart: the person waiting on the enrolment pages signs in to the VPN (password + code)', a == 'accept', s)
rows = lockrows()
kinds = collections.Counter((r.get('kind'), bool(r.get('locked'))) for r in rows)
ok('Locked out lists each apart: admin by name, admin by address, portal by name, the places',
   kinds.get(('admin-name', True)) and kinds.get(('admin', True)) and kinds.get(('portal-name', True))
   and kinds.get(('radius-src', True)), kinds)
for P in (P1, '10.5.5.8'):              # both blocked now (the first block may have run out)
    for i in range(4):
        ask('ghost-c%d@prot.test' % i, '123456', P)
c, x = adm('/api/lockouts', {'action': 'clear', 'kind': 'radius-src', 'who': P1, 'node': 'prot'})
a, s = ask('gd@prot.test', fresh('gd'), P1)
ok('one place cleared by hand: let in at once from it (%s)' % c, a == 'accept', s)
a, s = ask('ok1@prot.test', fresh('ok1'), '10.5.5.8')
ok('...the other place still blocked', a == 'reject' and 'too many wrong sign-ins from' in s, s)
for i in range(8):
    ask('gt@prot.test', '00000%d' % i, P2)
c, x = adm('/api/lockouts', {'action': 'clear_all'})
ok('everything cleared at once: %s' % c, c == 200, x)
c, x = call('/api/auth/login', {'name': 'local', 'password': 'Local-Admin-Pass-153!'}, ip='10.30.0.60')
ok('cleared: the administrator waiting signs in', c == 200, x)
c, x = call('/api/auth/login', {'name': 'local2', 'password': 'Local-Admin-Pass-154!'}, ip=IPX)
ok('cleared: the address waiting signs in', c == 200, x)
c, x = call('/api/portal/login', {'name': 'jcermak', 'password': 'Heslo-Žluťoučký-1'}, ip='10.32.0.60')
ok('cleared: the enrolment pages let the person in: %s' % c, c == 200, x)
a, s = ask('ok1@prot.test', fresh('ok1'), P2)
ok('cleared: the place blocked by refusals lets in', a == 'accept', s)

section('the times: a place blocked ends by itself, a token\'s lockout ends by itself')
P6 = '10.6.6.7'
for i in range(4):
    ask('ghost-t%d@prot.test' % i, '123456', P6)
a, s = ask('ok1@prot.test', fresh('ok1'), P6)
ok('a place blocked again', a == 'reject' and 'too many wrong sign-ins from' in s, s)
f, lu = row('lk@prot.test')
time.sleep(max(0, lu - time.time()) + 1)
a, s = ask('lk@prot.test', fresh('lk'), TR)
ok('the lockout over (1 min): the right code let in', a == 'accept', s)
f, lu = row('lk@prot.test')
ok('the lockout over: the count back to 0: %d' % f, f == 0, f)
blocked_at = time.time()
while time.time() - blocked_at < 70:
    pl = places()
    if not (pl.get(P6) or {}).get('locked'):
        break
    time.sleep(3)
a, s = ask('ok1@prot.test', fresh('ok1'), P6)
ok('the block over (1 min): let in from the place', a == 'accept', s)

STOP.set()
for t in LT:
    t.join(15)
section('the load meanwhile')
print(dict(LOAD))
rad = sum(v for k, v in LOAD.items() if ':' in k and k.split(':')[0] in ('right', 'ghost', 'ghostplace'))
ok('load: %d RADIUS requests answered meanwhile, none wrong, none timed out' % rad,
   rad > 2000 and not [b for b in LBAD if 'timeout' in b or 'right code' in b or 'ghost' in b], LBAD[:6])
http = sum(v for k, v in LOAD.items() if k.startswith(('api', 'portal')))
ok('load: %d page requests meanwhile, no 5xx, none unanswered' % http,
   http > 300 and not [b for b in LBAD if b.startswith(('api', 'portal'))], LBAD[:6])
log = open(D + '/d.out').read() + ''.join(open(os.path.join(D, f), errors='replace').read()
                                         for f in os.listdir(D) if f.endswith('.log'))
ok('the daemon broke nowhere (no stack trace in its log)', 'Traceback' not in log,
   log[log.find('Traceback') - 300:log.find('Traceback') + 900] if 'Traceback' in log else '')
print('ALL %d / %d' % (sum(R), len(R)))
