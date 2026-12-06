"""stress.py - heavy load on the installed server, RADIUS and HTTP at once, for as long as asked.

    python3 stress.py SECONDS [RADIUS_THREADS] [HTTP_THREADS]

RADIUS (127.0.0.1:1812, the 127.0.0.1 client): right codes of tokens zload-N (made here, removed at the end),
wrong codes, unknown names, retransmits of the same packet. HTTP through nginx from addresses 10.250.0.1-60
(put on lo here, taken off at the end) so its per-address limits are each address's own: the enrolment page,
the admin page, wrong admin passwords of names that do not exist, and the admin's reads with a real session.
Counts every answer; at the end prints one line per kind and 'STRESS rad=N http=N bad=N' - bad are the
answers that must never come (a right code refused while not paused, a 5xx, a timeout of a page).
"""
import sys, os, json, time, threading, random, collections, ssl, base64, hmac, hashlib, struct, subprocess
import http.client
DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 600
RT = int(sys.argv[2]) if len(sys.argv) > 2 else 8
HT = int(sys.argv[3]) if len(sys.argv) > 3 else 8
sys.argv = ['otp']
sys.path.insert(0, '/usr/local/lib/otp')
os.environ.setdefault('OTP_CONFIG', '/etc/otp/config.json')
import otp  # noqa: E402
otp.load_config()
st = otp.Storage(otp.open_db(otp.CONFIG))
cl = [c for c in st.clients(with_secret=True) if c['address'].startswith('127.0.0.1')]
SECRET = cl[0]['secret']
tk = otp.Tokens(st)
TOK = {}
import urllib.request
PW = open('/home/claude/run/adminpw').read().strip()


import http.cookiejar
_ctx = ssl.create_default_context()
_ctx.check_hostname = False
_ctx.verify_mode = ssl.CERT_NONE


def admin_call(op, a, body=None):
    rq = urllib.request.Request('https://127.0.0.1/admin/?api=' + a, method='POST' if body is not None else 'GET',
                                data=json.dumps(body).encode() if body is not None else None,
                                headers={'Content-Type': 'application/json'})
    with op.open(rq, timeout=30) as r:
        return json.loads(r.read() or b'{}')


def admin():
    op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ctx),
                                     urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    admin_call(op, 'login', {'name': 'admin', 'password': PW})
    return op


_op = admin()
for _r in (admin_call(_op, 'realms').get('realms') or []):
    if _r.get('name') == 'zload':
        admin_call(_op, 'realms', {'action': 'delete', 'id': _r['id']})
REALM = admin_call(_op, 'realms', {'action': 'save', 'realm': {
    'name': 'zload', 'suffix': 'zload.test', 'lookup': 'none', 'auth_mode': 'otp', 'enabled': 1,
    'methods': ['totp']}})['id']
for i in range(24):
    n = 'zload-%d@zload.test' % i
    try:
        st.token_drop(n)
    except Exception:                                   # noqa: BLE001
        pass
    g = tk.enroll(n, 'stress')
    TOK[n] = g['secret']
del st
ADDRS = ['10.250.0.%d' % i for i in range(1, 61)]
subprocess.run(['ip', 'addr', 'add', '10.250.0.0/24', 'dev', 'lo'], capture_output=True)
res = collections.Counter()
lat = collections.defaultdict(list)
bad = []
lock = threading.Lock()
STOP = time.time() + DUR


def totp(sec, off=0):
    s = sec.replace(' ', '').upper()
    key = base64.b32decode(s + '=' * ((8 - len(s) % 8) % 8))
    c = int(time.time()) // 30 + off
    h = hmac.new(key, struct.pack('>Q', c), hashlib.sha1).digest()
    o = h[-1] & 15
    return '%06d' % ((struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 1000000)


def note(k, ms, why=None):
    with lock:
        res[k] += 1
        lat[k.split(':')[0]].append(ms)
        if why and len(bad) < 200:
            bad.append(why)


def radius(i):
    # each thread its own tokens: a right code is used once (a second use is refused, rightly)
    mine = [n for j, n in enumerate(sorted(TOK)) if j % RT == i]
    used = set()
    while time.time() < STOP:
        r = random.random()
        t0 = time.time()
        try:
            if r < 0.35 and mine:
                n = random.choice(mine)
                code = totp(TOK[n])
                if (n, code) in used:
                    time.sleep(0.05)
                    continue
                used.add((n, code))
                c, words, _ = otp.radius_ask('127.0.0.1', 1812, SECRET, n, code, timeout=5.0, tries=1)
                k = 'rad-right:' + {2: 'accept', 3: 'reject'}.get(c, str(c))
                why = None
                if c != 2:
                    why = 'right code refused %s: %s' % (n, words)
            elif r < 0.55:
                c, words, _ = otp.radius_ask('127.0.0.1', 1812, SECRET, 'nobody-%d' % random.randint(0, 9999),
                                             '%06d' % random.randint(0, 999999), timeout=5.0, tries=1)
                k = 'rad-unknown:' + {2: 'accept', 3: 'reject'}.get(c, str(c))
                why = 'unknown name let in' if c == 2 else None
            elif r < 0.65 and mine:
                # a wrong code for a token of its own, now and then (pauses its token for a while)
                n = random.choice(mine)
                c, words, _ = otp.radius_ask('127.0.0.1', 1812, SECRET, n, '000000', timeout=5.0, tries=1)
                k = 'rad-wrong:' + {2: 'accept', 3: 'reject'}.get(c, str(c))
                why = 'a wrong code let in' if c == 2 else None
                mine.remove(n)                              # this one rests: paused tokens refuse right codes
                threading.Timer(70, lambda n=n: mine.append(n)).start()
            else:
                c, words, _ = otp.radius_ask('127.0.0.1', 1812, SECRET, 'nobody', 'x' * random.randint(0, 40),
                                             timeout=5.0, tries=3)
                k = 'rad-junk:' + {2: 'accept', 3: 'reject'}.get(c, str(c))
                why = 'junk let in' if c == 2 else None
        except Exception as e:                          # noqa: BLE001
            k = 'rad-timeout' if 'no answer' in str(e) else 'rad-err'
            why = 'RADIUS %s: %s' % (k, str(e)[:80])
        note(k, (time.time() - t0) * 1000, why)


CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def req(src, method, path, body=None, headers=None):
    h = http.client.HTTPSConnection('127.0.0.1', 443, timeout=30, context=CTX, source_address=(src, 0))
    try:
        h.request(method, path, body=body, headers=headers or {})
        r = h.getresponse()
        data = r.read()
        return r.status, data, r.getheader('Set-Cookie') or ''
    finally:
        h.close()



def http_worker(i):
    src = ADDRS[i % len(ADDRS)]
    cookie = ''
    while time.time() < STOP:
        r = random.random()
        t0 = time.time()
        src = random.choice(ADDRS)
        try:
            if r < 0.3:
                s, d, _ = req(src, 'GET', '/')
                k = 'http-portal:%d' % s
            elif r < 0.5:
                s, d, _ = req(src, 'GET', '/admin/')
                k = 'http-admin:%d' % s
            elif r < 0.65:
                body = json.dumps({'name': 'ghost%d' % random.randint(0, 999), 'password': 'wrong'})
                s, d, _ = req(src, 'POST', '/admin/?api=login', body, {'Content-Type': 'application/json'})
                k = 'http-badlogin:%d' % s
            else:
                if not cookie:
                    s, d, c = req('10.250.0.200', 'POST', '/admin/?api=login',
                                  json.dumps({'name': 'admin', 'password': PW}),
                                  {'Content-Type': 'application/json'})
                    cookie = c.split(';')[0] if s == 200 else ''
                    k = 'http-login:%d' % s
                else:
                    s, d, _ = req('10.250.0.200', 'GET', '/admin/?api=' + random.choice(
                        ['status', 'tokens', 'events', 'settings']), headers={'Cookie': cookie})
                    if s in (401, 403):
                        cookie = ''
                    k = 'http-api:%d' % s
            why = 'HTTP %s %s' % (k, d[:120]) if s >= 500 else None
        except Exception as e:                          # noqa: BLE001
            k = 'http-err'
            why = 'HTTP error %s' % str(e)[:100]
        note(k, (time.time() - t0) * 1000, why)


th = [threading.Thread(target=radius, args=(i,), daemon=True) for i in range(RT)]
th += [threading.Thread(target=http_worker, args=(i,), daemon=True) for i in range(HT)]
for t in th:
    t.start()
last = time.time()
while time.time() < STOP:
    time.sleep(5)
    if time.time() - last >= 60:
        last = time.time()
        with lock:
            print(time.strftime('%T'), dict(res), flush=True)
for t in th:
    t.join(10)
time.sleep(1)
st = otp.Storage(otp.open_db(otp.CONFIG))
tk = otp.Tokens(st)
for n in TOK:
    try:
        st.token_drop(n)
    except Exception:                                   # noqa: BLE001
        pass
try:
    admin_call(admin(), 'realms', {'action': 'delete', 'id': REALM})
except Exception as e:                                  # noqa: BLE001
    print('realm not removed:', e)
subprocess.run(['ip', 'addr', 'del', '10.250.0.0/24', 'dev', 'lo'], capture_output=True)
for k in sorted(res):
    print('%-26s %7d' % (k, res[k]))
for k, v in sorted(lat.items()):
    v.sort()
    print('%-14s p50 %6.0f ms  p99 %6.0f ms  max %6.0f ms' % (k, v[len(v) // 2], v[int(len(v) * .99)], v[-1]))
for b in bad[:40]:
    print('BAD', b)
rad = sum(v for k, v in res.items() if k.startswith('rad'))
htt = sum(v for k, v in res.items() if k.startswith('http'))
print('STRESS rad=%d http=%d bad=%d' % (rad, htt, len(bad)))
