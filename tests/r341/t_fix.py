"""t_fix.py - 1.0.341: a backup tried is judged by what is in it alone - no nightly copy on this
machine is no fault of it; a bad nightly copy said beside it, as a warning; a damaged backup
still NOT GOOD.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, sys, tempfile, atexit, gzip, subprocess
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.341'
V = '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:500]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r341_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx341', 'api_port': 29963}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
st = m.Storage(m.open_db()); st.db.make_tables(); m.sealing_key(make=True)
tk = m.Tokens(st)
for n in ('anna', 'bob', 'carl'):
    tk.enroll(n, 'test')
st.add_account('admin', 'fulladmin', 'Admin-Pass-341-long!', must_change=0)
st.client_save({'name': 'vpn', 'address': '10.0.0.0/8', 'secret': 'radius-secret-341', 'enabled': 1})
os.makedirs(TOP + '/dest')
m.rb_put_targets(st, [{'id': 't1', 'kind': 'folder', 'name': 'here', 'path': TOP + '/dest', 'enabled': 1}])
m.CONFIG['rbackup_password'] = m.seal_secret('Backup-Pass-341-long')
m.CONFIG['backup_daily'] = 1
shutil.rmtree(str(m.DUMP_DIR), True)

# ==== 1 no nightly copy here: the backup good all the same
run = m.rb_run(st, 'test')
ok('sent', run.get('ok'), run)
v = m.rb_verify(st, 'test', 't1', run.get('file'))
night = [c for c in v['checks'] if 'nightly' in c['what']]
ok('no nightly copy: the backup can be put back', v['ok'], v['checks'])
ok('... the nightly copy said, beside it', night and night[0]['ok'] and night[0].get('aside')
   and 'not needed' in night[0]['said'], night)
ev = st.db.rows("SELECT words, level FROM events WHERE words LIKE 'the backup % was tried:%' ORDER BY id DESC LIMIT 1")
ok('... the event says it can be put back, as info', ev and 'it can be put back' in ev[0]['words']
   and ev[0]['level'] == 'info', ev)

# ==== 2 a bad nightly copy here: a warning beside it, the backup still good
os.makedirs(str(m.DUMP_DIR), exist_ok=True)
bad = m.DUMP_DIR / ('otp-%s-daily.json.gz' % m.datetime.now().strftime('%Y%m%d-%H%M%S'))
open(str(bad), 'wb').write(b'not a gzip at all')
real = m.kept_dumps
m.kept_dumps = lambda eng: [{'name': bad.name, 'kind': 'copy', 'mine': True}]
v = m.rb_verify(st, 'test', 't1', run.get('file'))
m.kept_dumps = real
night = [c for c in v['checks'] if 'nightly' in c['what']]
ok('a bad nightly copy: the backup still can be put back', v['ok'], v['checks'])
ok('... the nightly copy not good, beside it', night and not night[0]['ok'] and night[0].get('aside'), night)
ev = st.db.rows("SELECT words, level FROM events WHERE words LIKE 'the backup % was tried:%' ORDER BY id DESC LIMIT 1")
ok('... the event warns, saying it is not part of the backup', ev and ev[0]['level'] == 'warn' and
   'beside it, not part of the backup' in ev[0]['words'], ev)
os.unlink(str(bad))

# ==== 3 a broken backup still NOT GOOD
f = os.path.join(TOP + '/dest', run['file'])
data = bytearray(open(f, 'rb').read())
data[len(data) // 2] ^= 0xFF
open(f, 'wb').write(bytes(data))
v = m.rb_verify(st, 'test', 't1', run.get('file'))
ok('a damaged backup: NOT GOOD, as before', not v['ok'], v['checks'])

# ==== 4 the pages
js = open(V + '/web/assets/admin.js').read()
ok('the pages: a check beside the backup shown as a warning', "(k.aside ? 'warn' : 'bad')" in js)
cs = json.dumps(json.load(open(V + '/web/lang/cs.json')), ensure_ascii=False)
ok('Czech: not part of the backup', 'není součástí zálohy' in cs)
print('ALL %d / %d' % (sum(R), len(R)))
