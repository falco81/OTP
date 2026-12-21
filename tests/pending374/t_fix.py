"""t_fix.py VERSION - 1.0.374, round 3 of the bug hunt (in-process): the console's keys read one
sequence at a time through a pty (three PgDn held, a Latin-2 byte that waited for ever); an authority
that no longer reads can be taken away; ACME's lease and Accept; the clock guard's row dated when
written and dead time servers asked every 30 s."""
import os, sys, json, time, tempfile, pty, threading
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.374'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r374-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'r374'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


SRC = open(V + '/otp.py', encoding='utf-8').read()

# 1. the console's keys, through a pty
master, slave = pty.openpty()
import tty
tty.setraw(slave)
saved = os.dup(0)
os.dup2(slave, 0)
try:
    con = m.Console.__new__(m.Console)
    con._raw = lambda: None
    con._restore = lambda was: None

    def keys(data, n, wait=0.3):
        os.write(master, data)
        time.sleep(0.15)
        out = []
        for _ in range(n):
            out.append(con.key(wait))
        return out

    got = keys(b'\x1b[6~\x1b[6~\x1b[6~', 4)
    ok('1 three PgDn at once: three pgdn, nothing typed', got == ['pgdn', 'pgdn', 'pgdn', None], got)
    got = keys(b'\x1b[B\x1b[B\x1b[B', 3)
    ok('1 three Down at once: three down', got == ['down'] * 3, got)
    got = keys(b'\x1b[5~x', 2)
    ok('1 PgUp then a letter: both', got == ['pgup', 'x'], got)
    got = keys('č'.encode('utf-8'), 1)
    ok('1 a letter of UTF-8: itself', got == ['č'], got)
    t0 = time.time()
    got = keys(b'\xe8\rab', 4)
    ok('1 a byte of Latin-2: no wait for ever, the Enter after it not eaten',
       time.time() - t0 < 3 and 'enter' in got and 'a' in got and 'b' in got, (got, time.time() - t0))
    got = keys(b'\x1b', 1)
    ok('1 Esc alone: esc', got == ['esc'], got)
finally:
    os.dup2(saved, 0)
    os.close(saved)

ok('1 the Settings screen keeps its rows when the reload comes back empty',
   'rows = self._settings_rows() or rows' in SRC)

# 2. an authority that no longer reads
k = m.cert_ca_key('-----BEGIN CERTIFICATE-----\nnot one\n-----END CERTIFICATE-----')
ok('2 an authority that does not read has a key of its own', k.startswith('pem-') and len(k) == 68, k)
i = SRC.index('def cert_ca_drop(store, sha, by):')
ok('2 ...taken away by it, put in beside it', 'cert_ca_key(p) != str(sha' in SRC[i:i + 400] and
   'seen = {cert_ca_key(p) for p in have}' in SRC and "'sha256': cert_ca_key(p)," in SRC)

# 3. ACME
ok('3 an order\'s lease outlives the manual DNS wait', m.acme_lease_s() >= m.ACME_MANUAL_WAIT + 600 and
   m.acme_lease_s() >= 1800)
ok('3 PEM asked for by the certificate\'s download alone, not by "cert" in the address',
   "accept='application/pem-certificate-chain' if pem else 'application/json')" in SRC and
   "self.post(o['certificate'], None, pem=True)" in SRC and "if 'cert' not in url" not in SRC)
ok('3 the command line\'s lease the same', "'until': time.time() + acme_lease_s()," in SRC)

# 4. the clock guard
ok('4 this node\'s row dated when written', 'clock_state_here(now if given else time.time())' in SRC)
ok('4 dead time servers asked again in 30 s, not every step', m.CLOCK_REF_RETRY_S == 30.0)

# 5. a revoked issuing authority with OCSP off (t_cert.py has the real chain)
ok('5 with OCSP off each authority naming a CRL is held to it on its own',
   'for c, more, d in held:' in SRC)

print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
