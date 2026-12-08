"""t_fix.py - 1.0.355: a realm saved under the name of one it takes into itself - let, all of it at once;
a name taken by one not taken in still refused.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, atexit, threading
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.355'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:500]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r355_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r355', 'DROP ROLE IF EXISTS r355',
                "CREATE ROLE r355 LOGIN PASSWORD 'r355-test-pw'", 'CREATE DATABASE r355 OWNER r355'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r355',
               'db_user': 'r355', 'db_password': 'r355-test-pw', 'node_name': 'fx355', 'api_port': 29971},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx355', 'api_port': 29970}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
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
d.reader = lambda: st
tk = d.tokens
C = m.CONFIG


def realms():
    st._realms = None
    return sorted((r['name'], r['suffix'], tuple(r.get('aliases') or [])) for r in st.realms())


def reset():
    st.db.run('DELETE FROM realms')
    st._realms = None
    st.realm_save({'name': 'corp', 'suffix': 'corp.cz', 'lookup': 'none'}, by='t')
    st.realm_save({'name': 'other', 'suffix': 'other.cz', 'lookup': 'none'}, by='t')


reset()
st.client_save({'name': 'vpn', 'address': '10.1.1.1', 'secret': 'a-secret-of-the-test-355', 'realms': 'corp',
                'enabled': 1}, by='t')
def client():
    for c in st.clients():
        st.db.run('DELETE FROM clients WHERE id = ?', (int(c['id']),))
    st.client_save({'name': 'vpn', 'address': '10.1.1.1', 'secret': 'a-secret-of-the-test-355', 'realms': 'corp',
                    'enabled': 1}, by='t')


for nm in ('corp', 'Corp'):
    reset()
    client()
    try:
        st.realm_save({'name': nm, 'suffix': 'corp.example', 'aliases': 'corp.cz', 'lookup': 'none'}, by='t',
                      absorb=['corp'])
        got = realms()
        ok('1 saved as %s, taking in the realm of that name: one realm, the old suffix its second' % nm,
           got == [(nm, 'corp.example', ('corp.cz',)), ('other', 'other.cz', ())], got)
    except Exception as e:                              # noqa: BLE001
        ok('1 saved as %s, taking in the realm of that name' % nm, False, '%s: %s' % (type(e).__name__, e))
cl = [c for c in st.clients() if c['name'] == 'vpn'][0]
ok('1 the client allowed the old one allowed this one', str(cl.get('realms') or '').lower() == 'corp', cl.get('realms'))
reset()
try:
    st.realm_save({'name': 'other', 'suffix': 'x.cz', 'lookup': 'none'}, by='t')
    ok('2 the name of a realm not taken in: refused', False, realms())
except ValueError as e:
    ok('2 the name of a realm not taken in: refused, said why', 'there is a realm called other already' in str(e), e)
ok('2 ...nothing changed', realms() == [('corp', 'corp.cz', ()), ('other', 'other.cz', ())], realms())
# a fault half way: nothing of it done
real = st._client_realms_rename


def boom(*a, **k):
    raise RuntimeError('the database went away')


st._client_realms_rename = boom
try:
    st.realm_save({'name': 'corp', 'suffix': 'corp.example', 'aliases': 'corp.cz', 'lookup': 'none'}, by='t',
                  absorb=['corp'])
    ok('3 a fault half way', False)
except RuntimeError:
    ok('3 a fault half way: nothing of it done - the realm taken in still there', realms() ==
       [('corp', 'corp.cz', ()), ('other', 'other.cz', ())], realms())
st._client_realms_rename = real
st.realm_save({'name': 'joined', 'suffix': 'corp.example', 'aliases': 'corp.cz', 'lookup': 'none'}, by='t',
              absorb=['corp'])
ok('4 taken in under another name, as before', realms() == [('joined', 'corp.example', ('corp.cz',)), ('other', 'other.cz', ())],
   realms())

# RADIUS (1.0.355): the answer is kept for a repeat before it is sent, not after.
import inspect
src = inspect.getsource(m.RadiusServer)
i_keep = src.find("remember(bytes(reply))\n")
i_send = src.find("sock.sendto(bytes(reply), peer)", src.find("reply.late_until)"))
ok('6 RADIUS: an answer sent at once is kept for a repeat before it goes', 0 < i_keep < i_send, (i_keep, i_send))
j_keep = src.find("seen[key] = (arrived, bytes(reply) if reply else None")
j_send = src.find("sock.sendto(reply, peer)")
ok('6 RADIUS: so is one the handler sends (challenge, accounting, Status-Server)', 0 < j_keep < j_send, (j_keep, j_send))

if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    badl = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('5 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, badl or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r355')
    psql('DROP ROLE IF EXISTS r355')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
