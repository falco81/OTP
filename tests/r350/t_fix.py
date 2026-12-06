"""t_fix.py - 1.0.350: a new realm with a name taken is said (it was a 500); a right directory password
gives back its own count, not the newest one (two sign-ins at once: the other's wrong one was lost).
Then the protections under load (t_prot.py).

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, atexit, time
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.350'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r350_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx350', 'api_port': 29976}, open(D + '/config.json', 'w'))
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

# ---- 1. a realm's name taken ----
st.realm_save({'name': 'Corp', 'suffix': 'corp.cz', 'lookup': 'none', 'auth_mode': 'otp'})
try:
    st.realm_save({'name': 'corp', 'suffix': 'corp2.cz', 'lookup': 'none', 'auth_mode': 'otp'})
    said = ''
except ValueError as e:
    said = str(e)
except Exception as e:                                  # noqa: BLE001
    said = 'BROKE: %r' % e
ok('a new realm of a name taken (another case too): said, not broken', said == 'there is a realm called corp already', said)
one = st.realms()[0]
st.realm_save({'id': one['id'], 'name': 'Corp', 'suffix': 'corp.cz', 'lookup': 'none', 'auth_mode': 'otp',
               'note': 'changed'})
ok('the realm itself saved again under its own name', st.realms()[0]['note'] == 'changed')
st.realm_save({'name': 'Other', 'suffix': 'other.cz', 'lookup': 'none', 'auth_mode': 'otp'})
try:
    st.realm_save({'id': one['id'], 'name': 'other', 'suffix': 'corp.cz', 'lookup': 'none', 'auth_mode': 'otp'})
    said = ''
except ValueError as e:
    said = str(e)
ok('renamed to another realm\'s name: said', 'already' in said, said)
ok('nothing changed by the refusals', sorted(r['name'] for r in st.realms()) == ['Corp', 'Other'])

# ---- 2. a right directory password gives back its own count ----
m.CONFIG.update(radius_guard=1, dir_pw_tries=5, dir_pw_window_min=30)


class H(object):
    store = st

    def failed(self, *a):
        pass


h = H()
times = lambda: sorted(float(x) for r in m.node_key_rows(st, 'adpw', 'novak') for x in json.loads(r['v'] or '[]'))
a = m.dir_pw_take(h, 'novak')
time.sleep(0.05)
b = m.dir_pw_take(h, 'novak')
ok('a place held carries its own time', getattr(a, 'at', None) and getattr(b, 'at', None) and a.at < b.at, (a, b))
ok('held is still the name (the callers\' string)', a == 'novak' and isinstance(a, str))
m.dir_pw_done(h, a, False)          # the first was right; the second is still waiting (wrong)
left = times()
ok('the right one gave back its own count - the other\'s (newer) kept', left == [b.at], (left, a.at, b.at))
m.dir_pw_done(h, b, True)
ok('a wrong one keeps its count', times() == [b.at])
c = m.dir_pw_take(h, 'novak')
m.dir_pw_done(h, c, False)
ok('taken and given back alone: as before', times() == [b.at])
ok('no cap: nothing held (as before)', m.dir_pw_take(type('X', (), {'store': st, 'failed': lambda *a: None})(), '') == '')

# ---- 3. the protections under load ----
here = os.path.dirname(os.path.abspath(__file__))
r = subprocess.run([sys.executable, 't_prot.py', VER], cwd=here, capture_output=True, text=True, timeout=1500)
last = [x for x in r.stdout.splitlines() if x.startswith('ALL ')]
fails = [x for x in r.stdout.splitlines() if x.startswith('FAIL')]
ok('the protections under load (t_prot): %s' % (last[-1:] or ['nothing said']), last and last[-1].split()[1] == last[-1].split()[3],
   fails[:5] or r.stdout[-800:])
print('ALL %d / %d' % (sum(R), len(R)))
