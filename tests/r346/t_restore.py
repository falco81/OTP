"""t_restore.py - 1.0.346: the roles kept through a backup and put back - on this machine after they were changed
since, and on a new machine (an empty database): the switches, the domains, who changed them; in force after.

    python3 t_restore.py VERSION
"""
import importlib.util, json, os, shutil, sys, tempfile, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.346'
V = '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r346r_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'rr346', 'api_port': 29970}, open(D + '/config.json', 'w'))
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

want = {'roles': {'tokenadmin': {'tok.qr': True, 'tok.switch': False, 'view.note': False},
                  'readonly': {'view.history': False, 'see.settings': False}},
        'scope': {'tokenadmin': ['fnol.loc']}, 'at': 1764800000, 'by': 'admin'}
st.set_meta(m.RBAC_META, json.dumps(want))
m.RBAC_CACHE['got'] = None
before = m.rbac_read(st, fresh=True)
dump = TOP + '/db.json.gz'
m.dump_tables(st.db, dump)
ok('0 backed up', os.path.getsize(dump) > 100)

# changed since, then put back
st.drop_meta(m.RBAC_META)
m.RBAC_CACHE['got'] = None
ok('1 changed since: as it comes', m.rbac_read(st, fresh=True)['roles']['tokenadmin']['tok.qr'] is False)
m.load_tables(st.db, dump)
m.RBAC_CACHE['got'] = None
after = m.rbac_read(st, fresh=True)
ok('1 put back: every switch, the domains, who', after['roles'] == before['roles'] and after['scope'] == before['scope']
   and after['by'] == 'admin' and after['at'] == 1764800000, after)
ok('1 ...and in force', m.rbac_may(st, 'tokenadmin', 'tok.qr') and not m.rbac_may(st, 'tokenadmin', 'tok.switch')
   and not m.rbac_may(st, 'readonly', 'view.history') and not m.rbac_scope_ok(st, 'tokenadmin', 'eve@other.cz'))

# a new machine: an empty database
D2 = TOP + '/new.sqlite'
import pathlib
m.DB_FILE = pathlib.Path(D2)
db2 = m.open_db()
db2.make_tables()
st2 = m.Storage(db2)
m.RBAC_CACHE['got'] = None
ok('2 a new machine: as it comes', m.rbac_read(st2, fresh=True)['roles']['tokenadmin']['tok.qr'] is False)
m.load_tables(db2, dump)
m.RBAC_CACHE['got'] = None
got = m.rbac_read(st2, fresh=True)
ok('2 put back on a new machine: the same', got['roles'] == before['roles'] and got['scope'] == before['scope'], got)
ok('2 ...a full administrator never narrowed', m.rbac_may(st2, 'fulladmin', 'tok.switch') and m.rbac_scope_ok(st2, 'fulladmin', 'eve@other.cz'))
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
