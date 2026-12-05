"""t_fix.py - 1.0.349: Status-Server answered again (1.0.348's database check asked self.store, which the
RADIUS server does not have). Checked as the server is really built, then end to end with the FTD/UAG test:
its daemons are waited for with Status-Server.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, atexit, time
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.349'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r349_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx349', 'api_port': 29977}, open(D + '/config.json', 'w'))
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


class Dm(object):
    pass


dm = Dm()
dm.store = st
srv = m.RadiusServer(dm)
ok('the RADIUS server has no store of its own (it is reached through the daemon)', not hasattr(srv, 'store'))
ok('Status-Server: alive with the database answering', srv.status_db_ok() is True)
m.DB_TROUBLE_SEEN.update(at=time.time())
ok('Status-Server: not alive with the database in trouble a moment ago', srv.status_db_ok() is False)
m.DB_TROUBLE_SEEN.update(at=0)
srv._status_db = None


class Gone(object):
    def value(self, *a):
        raise RuntimeError('the database is gone')


real = st.db
st.db = Gone()
ok('Status-Server: not alive with the database gone', srv.status_db_ok() is False)
st.db = real
srv._status_db = None
ok('Status-Server: alive again with the database back', srv.status_db_ok() is True)
ok('nothing in the RADIUS server asks self.store', 'self.store.' not in __import__('inspect').getsource(m.RadiusServer))

# End to end: the FTD/UAG test starts two daemons and waits for them with Status-Server on the auth port,
# then asks it on both ports of both nodes.
here = os.path.dirname(os.path.abspath(__file__))
r = subprocess.run([sys.executable, 't_ftd_uag.py', VER], cwd=os.path.join(here, '..', 'r264'),
                   capture_output=True, text=True, timeout=1100)
last = [x for x in r.stdout.splitlines() if x.startswith('ALL ')]
ok('FTD/UAG end to end (Status-Server waited for and asked): all passed', last and last[-1].split()[1] == last[-1].split()[3],
   (last[-1:] or r.stdout[-600:]))
print('ALL %d / %d' % (sum(R), len(R)))
