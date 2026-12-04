"""t_fix.py - 1.0.343: a mail server offering signing in only by NTLM (Exchange on port 25) said as
such, and what to choose; never NTLM tried. A fake SMTP server on 127.0.0.1.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, socket, sys, tempfile, threading, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.343'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r343_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx343', 'api_port': 29963}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
m.sealing_key(make=True)
m.CONFIG.update(smtp_user='otp@fnol.loc', smtp_password=m.seal_secret('not-a-real-one'))


def fake(auths):
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    seen = []

    def run():
        c, _ = srv.accept()
        f = c.makefile('rwb')
        f.write(b'220 mbx ESMTP\r\n'); f.flush()
        for line in f:
            l = line.decode().strip()
            seen.append(l)
            u = l.upper()
            if u.startswith('EHLO'):
                f.write(b'250-mbx Hello\r\n250-SIZE 1000000\r\n250 AUTH ' + auths.encode() + b'\r\n')
            elif u.startswith('QUIT'):
                f.write(b'221 bye\r\n'); f.flush(); break
            elif u.startswith('AUTH'):
                f.write(b'504 no\r\n')
            else:
                f.write(b'250 ok\r\n')
            f.flush()
        c.close(); srv.close()
    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1], seen


port, seen = fake('NTLM')
steps = []
try:
    m.smtp_talk(None, '127.0.0.1', port, 'none', 'auto', None, [], steps)
    ok('1 only NTLM offered: refused', False)
except m.MailError as e:
    s = str(e)
    ok('1 only NTLM offered: said as such, with what to choose',
       'only by NTLM' in s and 'port 587 with STARTTLS' in s and 'Signing in none' in s, s)
ok('1 NTLM never tried', not any(x.upper().startswith('AUTH NTLM') for x in seen), seen)
port, seen = fake('NTLM GSSAPI')
try:
    m.smtp_talk(None, '127.0.0.1', port, 'none', 'auto', None, [], [])
except m.MailError as e:
    ok('1 NTLM and Kerberos offered: both named', 'NTLM GSSAPI' in str(e), e)

# ==== 2 SNMP: the clock guard holds codes back only while stepped aside
for mode, role, want in (('off', 'aside', 0), ('watch', 'serve', 0), ('guard', 'serve', 0), ('guard', 'aside', 1)):
    m.CONFIG['clock_mode'] = mode
    m.CLOCK['role'] = role
    got = [v for o, t, v in m.snmp_mib_clock(None, None, True) if o[-2:] == (1, 0)]
    ok('2 mode %s, %s: otpClockEngaged %d' % (mode, role, want), got == [want], got)

# ==== 3 otp --delete-tokens on the command line
import subprocess
env = dict(os.environ, OTP_STAY_ROOT='1')


def cli(*a):
    return subprocess.run([sys.executable, V + '/otp.py'] + list(a), capture_output=True, text=True, env=env,
                          stdin=subprocess.DEVNULL, timeout=120)


for n in ('alice@fnol.loc', 'bob@fnol.loc', 'carol@other.cz'):
    r = cli('--enroll', n, '--no-qr')
    ok('3 enrolled ' + n, r.returncode == 0, r.stderr[-300:])
r = cli('--delete-tokens', '--search', 'fnol.loc')
ok('3 no terminal, no --yes: refused, nothing gone', r.returncode != 0 and '--yes' in (r.stderr + r.stdout), r.stdout + r.stderr)
r = cli('--delete-tokens', '--search', 'fnol.loc', '--yes')
ok('3 --search: those holding it gone', r.returncode == 0 and '2 gone' in r.stdout, r.stdout + r.stderr)
r = cli('--tokens', '--json')
left = [x['name'] for x in json.loads(r.stdout)['rows']] if r.returncode == 0 else r.stderr
ok('3 the other left', left == ['carol@other.cz'], left)
r = cli('--delete-tokens', '--yes')
ok('3 every one gone', r.returncode == 0 and '1 gone' in r.stdout, r.stdout + r.stderr)
r = cli('--delete-tokens', '--yes')
ok('3 none left: said, not an error', r.returncode == 0 and 'no token' in r.stdout, r.stdout + r.stderr)

# ==== 4 the tokens whose owner the directory no longer finds; owner:"" in the search
for n in ('alice@fnol.loc', 'bob@fnol.loc', 'carol@other.cz'):
    cli('--enroll', n, '--no-qr')
r = cli('--delete-tokens', '--not-in-directory', '--yes')
ok('4 no directory to ask: none taken as gone, nothing taken away',
   r.returncode == 0 and '3 with no directory to ask' in r.stdout and 'no token whose owner' in r.stdout, r.stdout + r.stderr)
r = cli('--tokens', '--json')
ok('4 all three still there', r.returncode == 0 and json.loads(r.stdout)['total'] == 3, r.stdout[-300:])


class FakeAD(object):
    name = 'ad1'

    def __init__(self, broken=False):
        self.broken = broken

    def find_user(self, name, lookup):
        if self.broken:
            raise OSError('not reached')
        return {'alice@fnol.loc': {'display': 'Alice'}, 'bob@fnol.loc': {'display': ''}}.get(name)


st = m.Storage(m.open_db())
d = m.Daemon(st, serve=False)
st.realm_for = lambda n: {'directory': 'ad1', 'lookup': 'upn'} if n.endswith('@fnol.loc') else None
d.dirs = {'ad1': FakeAD()}
got = d.not_in_directory(['alice@fnol.loc', 'bob@fnol.loc', 'gone@fnol.loc', 'carol@other.cz'])
ok('4 found (one with no name of its own is found), gone, no directory',
   got['missing'] == ['gone@fnol.loc'] and got['found'] == 2 and got['no_directory'] == 1 and got['trouble'] == 0, got)
d.dirs = {'ad1': FakeAD(broken=True)}
got = d.not_in_directory(['alice@fnol.loc', 'gone@fnol.loc'])
ok('4 a directory not reached: nothing taken as gone', got['missing'] == [] and got['trouble'] == 2, got)
st.db.run("UPDATE tokens SET display = 'Alice' WHERE name = 'alice@fnol.loc'")
st.db.run("UPDATE tokens SET display = '' WHERE name = 'bob@fnol.loc'")
for q, want in (('owner:""', ['bob@fnol.loc', 'carol@other.cz']), ('!owner:""', ['alice@fnol.loc']),
                ('owner:"" realm:fnol.loc', ['bob@fnol.loc'])):
    rows, _ = st.tokens(extra=None, q='') if False else (None, None)
    lq = m.ListQuery('tokens', q)
    names = sorted(r['name'] for r in st.db.rows('SELECT name FROM tokens WHERE ' + lq.sql, lq.args))
    ok('4 search %s' % q, names == want, names)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
