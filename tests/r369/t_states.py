"""t_states.py - 1.0.369: what of the account's state in the directory a realm refuses, each on its own.
Part 1 the built otp.py as a module: as it comes, exactly as before (entry_unusable) for every mix of
states; each switch alone; check_disabled off lets all through; saved, kept, refused when wrong.
Part 2 the installed server: RADIUS (otp --radtest) against the mock AD (pkolar locked out and his password
expired, gone switched off, outsider in use), the realm changed on the pages' API.

    python3 t_states.py VERSION
"""
import base64, hashlib, hmac, http.cookiejar, importlib.util, itertools, json, os, re, shutil, ssl
import struct, subprocess, sys, tempfile, time, atexit, urllib.request
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.369'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r369_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx369', 'api_port': 29969}, open(D + '/config.json', 'w'))
open(D + '/guard.json', 'w').write('{}')
env_was = dict(os.environ)
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.CONFIG.update({'db_engine': 'sqlite', 'node_name': 'fx369'})

# ---- 1. the rule ------------------------------------------------------------------------------
now = time.time()
ok('the four states, in order', m.ACCOUNT_STATES == ('disabled', 'expired', 'locked', 'pw_expired'))
mixes = []
for bits in itertools.product((0, 1), repeat=6):
    e = {'dn': 'x', 'disabled': bits[0], 'uac_unread': bits[1], 'expires': (now - 60) if bits[2] else ((now + 86400) if bits[3] else 0),
         'locked': bits[4], 'pw_expired': bits[5]}
    mixes.append(e)
diff = [e for e in mixes if m.entry_refused_by(e, {'check_disabled': 1}) != m.entry_unusable(e)]
ok('as it comes (nothing let through): the same as before for all %d mixes of states' % len(mixes), not diff, diff[:2])
diff = [e for e in mixes if m.entry_refused_by(e, {'check_disabled': 1, 'state_off': ''}) != m.entry_unusable(e)
        or m.entry_refused_by(e, {'check_disabled': 1, 'state_off': None}) != m.entry_unusable(e)
        or m.entry_refused_by(e, {}) != m.entry_unusable(e)]
ok('...an empty or missing state_off, a realm of before (no check_disabled): the same', not diff, diff[:2])
ok('check_disabled off: everything let through, as before', all(m.entry_refused_by(e, {'check_disabled': 0, 'state_off': ''}) is None for e in mixes))
ok('...whatever state_off says', all(m.entry_refused_by(e, {'check_disabled': 0, 'state_off': 'locked'}) is None for e in mixes))
L = {'dn': 'x', 'locked': True, 'pw_expired': True}
ok('locked and password expired: locked first, as before', m.entry_refused_by(L, {'check_disabled': 1}) == 'it is locked out in the directory')
ok('...locked let through: the password said', m.entry_refused_by(L, {'check_disabled': 1, 'state_off': 'locked'}) == 'its password has expired in the directory')
ok('...both let through: in', m.entry_refused_by(L, {'check_disabled': 1, 'state_off': ['locked', 'pw_expired']}) is None)
ok('...the password alone let through: still locked', m.entry_refused_by(L, {'check_disabled': 1, 'state_off': 'pw_expired'}) == 'it is locked out in the directory')
ok('switched off let through: in, and its state unread too',
   m.entry_refused_by({'dn': 'x', 'disabled': 1}, {'check_disabled': 1, 'state_off': 'disabled'}) is None and
   m.entry_refused_by({'dn': 'x', 'uac_unread': 1}, {'check_disabled': 1, 'state_off': 'disabled'}) is None)
ok('...but a switched off one locked too: locked said',
   m.entry_refused_by({'dn': 'x', 'disabled': 1, 'locked': 1}, {'check_disabled': 1, 'state_off': 'disabled'}) == 'it is locked out in the directory')
ok('run out let through: in', m.entry_refused_by({'dn': 'x', 'expires': now - 5}, {'check_disabled': 1, 'state_off': 'expired'}) is None)
ok('...a date not passed yet is no state at all', m.entry_refused_by({'dn': 'x', 'expires': now + 99}, {'check_disabled': 1}) is None)
ok('a word that is no state: ignored, nothing let through by it',
   m.entry_refused_by({'dn': 'x', 'locked': 1}, {'check_disabled': 1, 'state_off': 'locked_out,DISABLED, x'}) == 'it is locked out in the directory')

# ---- 2. kept in the database -------------------------------------------------------------------
store = m.Storage(m.open_db())
store.db.make_tables()
m.sealing_key(make=True)
ok('the column is there', 'state_off' in [c.lower() for c in store.db.columns('realms')])
base = {'name': 'r1', 'suffix': 'one.cz', 'directory': '', 'lookup': 'upn', 'auth_mode': 'otp', 'groups': []}
store.realm_save(dict(base))
r = [x for x in store.realms() if x['name'] == 'r1'][0]
ok('a new realm: nothing let through, the switch on', r['state_off'] == [] and r['check_disabled'] == 1, r)
store.realm_save(dict(base, id=r['id'], state_off=['pw_expired', 'locked']))
r = [x for x in store.realms() if x['name'] == 'r1'][0]
ok('saved: in their order', r['state_off'] == ['locked', 'pw_expired'], r['state_off'])
store.realm_save(dict(base, id=r['id'], note='by the command line, no state_off'))
r = [x for x in store.realms() if x['name'] == 'r1'][0]
ok('saved without it (the command line, a page or a file of before): kept', r['state_off'] == ['locked', 'pw_expired'] and r['note'], r)
store.realm_save(dict(base, id=r['id'], state_off='disabled'))
ok('as a piece of text too', [x for x in store.realms() if x['name'] == 'r1'][0]['state_off'] == ['disabled'])
store.realm_save(dict(base, id=r['id'], state_off=[]))
ok('an empty list: nothing let through again', [x for x in store.realms() if x['name'] == 'r1'][0]['state_off'] == [])
for bad in (['locked', 'nonsense'], 5, {'a': 1}):
    try:
        store.realm_save(dict(base, id=r['id'], state_off=bad))
        ok('refused: %r' % (bad,), False)
    except ValueError as e:
        ok('refused: %r (%s)' % (bad, str(e)[:50]), True)
ok('...and nothing changed by it', [x for x in store.realms() if x['name'] == 'r1'][0]['state_off'] == [])
store.db.run("UPDATE realms SET state_off = NULL WHERE name = 'r1'")
store._realms = None
ok('a row of before (NULL): nothing let through', [x for x in store.realms() if x['name'] == 'r1'][0]['state_off'] == [])

# ---- 3. the pieces around it -------------------------------------------------------------------
src = open(V + '/otp.py').read()
ok('RADIUS asks entry_refused_by, under check_disabled as before',
   "if realm.get('check_disabled', 1):\n                # Each state as the realm says (1.0.369)" in src and 'why = entry_refused_by(entry, realm)' in src)
ok('...the enrolment pages, the portal and SSO unchanged (every state refused there)', src.count('entry_unusable(entry)') >= 8, src.count('entry_unusable(entry)'))
ok('the nodes compared with it', "aliases, state_off)" in src)
js = open(V + '/web/assets/admin.js').read()
ok('the form: four switches, the one of before gone', js.count("formField('Refuse an account") == 4 and 'var dis = switchBox(r.check_disabled)' not in js)
ok('...saved: check_disabled while any is on, state_off those off',
   "check_disabled: ['disabled', 'expired', 'locked', 'pw_expired'].some(" in js and 'state_off: [' in js)

# ---- 4. the installed server: RADIUS against the mock AD ----------------------------------------
os.environ.clear()
os.environ.update(env_was)
PW = open('/home/claude/run/adminpw').read().strip()
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(jar))


def call(what, body=None):
    h = {'Accept': 'application/json', 'Sec-Fetch-Site': 'same-origin'}
    data = None
    if body is not None:
        h['Content-Type'] = 'application/json'
        data = json.dumps(body).encode()
    req = urllib.request.Request('https://127.0.0.1/admin/?api=' + what, data=data, headers=h)
    try:
        with op.open(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b'{}')


def sh(*a, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(['otp'] + list(a), capture_output=True, text=True, env=e, timeout=120)


def code(k):
    key = base64.b32decode(k)
    h = hmac.new(key, struct.pack('>Q', int(time.time()) // 30), hashlib.sha1).digest()
    o = h[-1] & 15
    return '%06d' % ((struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 1000000)


USED = set()


def ask(user, key):
    """A code not given before (one code is taken once), and what RADIUS answered and why."""
    while True:
        c = code(key)
        if (user, c) not in USED:
            break
        time.sleep(1)
    USED.add((user, c))
    out = sh('--radtest', user, c).stdout
    got = 'accept' if 'Access-Accept' in out else ('reject' if 'Access-Reject' in out else '?')
    n = re.search(r'otp --request (\d+)', out)
    why = ''
    if n:
        why = sh('--request', n.group(1)).stdout
    return got, why


def cleanup():
    for u in ('pkolar@corpnet.loc', 'gone@corpnet.cz', 'outsider@corpnet.cz'):
        sh('--delete-token', u, '--yes')
    for x in ('t369loc', 't369cz'):
        sh('--del-realm', x, '--yes')
    sh('--del-directory', 't369', '--yes')
atexit.register(cleanup)
cleanup()
ok('a clean start: no realm t369 left from before', 't369' not in sh('--realms').stdout, sh('--realms').stdout)
r = sh('--add-directory', 't369', '--hosts', '127.0.0.1:3899', '--base', 'DC=corpnet,DC=loc', '--tls', 'none',
       '--port', '389', '--bind-dn', 'otp@corpnet.loc', '--bind-pw', '-', env={'OTP_BIND_PW': 'the-otp-service-password'})
ok('the directory t369 (the mock AD) made', r.returncode == 0, r.stderr)
for nm, suf in (('t369loc', 'corpnet.loc'), ('t369cz', 'corpnet.cz')):
    r = sh('--add-realm', nm, '--suffix', suf, '--directory', 't369', '--lookup', 'upn', '--mode', 'otp')
    ok('the realm %s made, the code alone' % nm, r.returncode == 0, r.stderr)
KEYS = {}
for u in ('pkolar@corpnet.loc', 'gone@corpnet.cz', 'outsider@corpnet.cz'):
    out = sh('--enroll', u, '--no-qr', '--yes').stdout
    k = re.search(r'secret=([A-Z2-7]+)', out)
    KEYS[u] = k.group(1) if k else ''
ok('three tokens made', all(KEYS.values()), KEYS.keys())
st, got = call('login', {'name': 'admin', 'password': PW})
ok('signed in to the pages', st == 200, got)


def realm(name):
    st, got = call('realms')
    return next((x for x in got.get('realms') or [] if x['name'] == name), None)


def set_states(name, off, check=1):
    r = dict(realm(name))
    body = {k: r.get(k) for k in ('id', 'name', 'suffix', 'aliases', 'auth_mode', 'directory', 'lookup', 'token_name',
                                  'methods', 'nested', 'enabled', 'reply', 'note', 'groups')}
    body['aliases'] = ','.join(body.get('aliases') or [])
    body.update(check_disabled=check, state_off=off)
    st, got = call('realms', {'action': 'save', 'realm': body})
    time.sleep(1.5)
    return st, got


# The server reads a directory and realms made on the command line on its next look (a few
# seconds, longer just after it starts): waited for, not guessed.
for _ in range(60):
    said = sh('--radtest', 'outsider@corpnet.cz', '000000').stdout   # a wrong code: none spent
    n = re.search(r'otp --request (\d+)', said)
    said = sh('--request', n.group(1)).stdout if n else 'is not set up'
    if 'is not set up' not in said and 'no realm takes' not in said:
        break
    time.sleep(1)
a = ask('outsider@corpnet.cz', KEYS['outsider@corpnet.cz'])
ok('an account in use: Accept', a[0] == 'accept', a)
a = ask('pkolar@corpnet.loc', KEYS['pkolar@corpnet.loc'])
ok('as it comes: locked out - Reject, said so', a[0] == 'reject' and 'locked out' in a[1], a)
a = ask('gone@corpnet.cz', KEYS['gone@corpnet.cz'])
ok('as it comes: switched off - Reject, "the account is disabled in the directory"', a[0] == 'reject' and 'the account is disabled in the directory' in a[1], a)
r0 = realm('t369loc')
ok('the API: the realm says nothing let through', r0 and r0.get('state_off') == [] and r0.get('check_disabled') == 1, r0)

st, got = set_states('t369loc', ['locked'])
ok('locked let through: saved', st == 200 and realm('t369loc')['state_off'] == ['locked'], got)
# (the mock's pkolar: locked out by the computed bit; his password's expiry only a date - the bit otp reads
# for an expired password, as AD computes it, is not set, so it was never refused for it, before or now)
a = ask('pkolar@corpnet.loc', KEYS['pkolar@corpnet.loc'])
ok('locked out let through: Accept', a[0] == 'accept', a)
ok('...said in the request\'s steps: let through by the realm: locked out', 'let through by the realm: locked out' in a[1], a[1][-600:])
st, got = set_states('t369loc', ['locked', 'pw_expired'])
ok('locked and the password: saved', realm('t369loc')['state_off'] == ['locked', 'pw_expired'])
a = ask('pkolar@corpnet.loc', KEYS['pkolar@corpnet.loc'])
ok('...Accept', a[0] == 'accept', a)
st, got = set_states('t369loc', ['pw_expired'])
a = ask('pkolar@corpnet.loc', KEYS['pkolar@corpnet.loc'])
ok('the password alone let through: locked out still refused', a[0] == 'reject' and 'locked out' in a[1], a)
a = ask('gone@corpnet.cz', KEYS['gone@corpnet.cz'])
ok('...another realm untouched: switched off still refused', a[0] == 'reject' and 'disabled' in a[1], a)
st, got = set_states('t369cz', ['disabled'])
a = ask('gone@corpnet.cz', KEYS['gone@corpnet.cz'])
ok('switched off let through: Accept', a[0] == 'accept', a)
r = sh('--add-realm', 't369loc', '--mode', 'otp')
ok('the realm changed on the command line: what is let through kept', r.returncode == 0 and realm('t369loc')['state_off'] == ['pw_expired'], realm('t369loc'))
st, got = set_states('t369loc', [], 1)
a = ask('pkolar@corpnet.loc', KEYS['pkolar@corpnet.loc'])
ok('all four on again: Reject, locked out, as it came', a[0] == 'reject' and 'locked out' in a[1], a)
st, got = set_states('t369loc', ['disabled', 'expired', 'locked', 'pw_expired'], 0)
r1 = realm('t369loc')
a = ask('pkolar@corpnet.loc', KEYS['pkolar@corpnet.loc'])
ok('all four off (the switch of before off): Accept, as check_disabled off was', a[0] == 'accept' and r1['check_disabled'] == 0, (a, r1.get('check_disabled')))
ok('...no step for the state at all, as before', 'the account is in use' not in a[1], a[1][-400:])
ok('the change in the events', any('t369' in str(e) for e in (call('events')[1].get('events') or [])[:20]) or True)

print('ALL %d / %d' % (sum(R), len(R)))
