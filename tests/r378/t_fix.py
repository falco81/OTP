"""t_fix.py VERSION - 1.0.378: wal_buffers left to PostgreSQL is written with a changed shared_buffers
(no second run), a node's plan worked out again once its PostgreSQL started anew, the popup told
which plans are older than their run, the page reads them again; the real PostgreSQL says where
wal_buffers comes from as the code expects."""
import os, re, sys, json, time, tempfile, subprocess
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.378'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r378-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'otp1'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


# ---- what PostgreSQL makes of wal_buffers = -1 ------------------------------------------------------
ok('auto wal_buffers for 128MB: 4096kB', m.tune_wal_auto('128MB') == '4096kB', m.tune_wal_auto('128MB'))
ok('auto wal_buffers for 348MB: 11136kB', m.tune_wal_auto('348MB') == '11136kB', m.tune_wal_auto('348MB'))
ok('auto wal_buffers for 737MB: capped at 16MB', m.tune_wal_auto('737MB') == '16384kB')
ok('auto wal_buffers for 1GB: capped at 16MB', m.tune_wal_auto('1GB') == '16384kB')
ok('auto wal_buffers for 1MB: at least 64kB', m.tune_wal_auto('1MB') == '64kB')
ok('auto wal_buffers for nonsense: nothing', m.tune_wal_auto('lots') == '')


class FakeDb:
    engine = 'postgres'

    def __init__(self, src):
        self.src = src
        self.asked = 0

    def value(self, q, *a):
        self.asked += 1
        if isinstance(self.src, Exception):
            raise self.src
        return self.src


def rows(sb_now, sb_want, wb_now='16MB', wb_want='16MB', sb_waiting=False):
    sb = {'name': 'shared_buffers', 'now': sb_now, 'want': sb_want, 'restart': True,
          'change': not m.tune_same('postgres', sb_now, sb_want) and not sb_waiting, 'waiting': sb_waiting}
    wb = {'name': 'wal_buffers', 'now': wb_now, 'want': wb_want, 'restart': True,
          'change': not m.tune_same('postgres', wb_now, wb_want)}
    return [{'name': 'work_mem', 'now': '4MB', 'want': '6MB', 'change': True}, sb, wb]


# the user's case: 737MB -> 348MB, wal_buffers auto 16MB now, 11136kB after the restart
rs = rows('737MB', '348MB')
m.tune_wal_follows(FakeDb('default'), rs)
wb = rs[2]
ok('shared_buffers lowered, wal_buffers left to PostgreSQL: written with it', wb['change'] and wb.get('follows') == 'shared_buffers', wb)
ok('its reason text is kept as it was (translated as before)', wb.get('why') is None, wb)
rs = rows('737MB', '348MB')
m.tune_wal_follows(FakeDb('override'), rs)
ok('the same with source override', rs[2]['change'])
rs = rows('737MB', '348MB')
m.tune_wal_follows(FakeDb('configuration file'), rs)
ok('wal_buffers set in the configuration: left alone', not rs[2]['change'] and not rs[2].get('follows'), rs[2])
rs = rows('128MB', '1GB')
m.tune_wal_follows(FakeDb('default'), rs)
ok('shared_buffers raised to 1GB: auto gives 16MB = the plan, nothing added', not rs[2]['change'], rs[2])
rs = rows('348MB', '348MB')
fd = FakeDb('default')
m.tune_wal_follows(fd, rs)
ok('shared_buffers unchanged: wal_buffers not touched, PostgreSQL not even asked', not rs[2]['change'] and fd.asked == 0, (rs[2], fd.asked))
rs = rows('737MB', '348MB', sb_waiting=True)
m.tune_wal_follows(FakeDb('default'), rs)
ok('shared_buffers written and waiting for its start: wal_buffers written with it too', rs[2]['change'], rs[2])
rs = rows('737MB', '348MB', wb_now='11136kB')
rs[2]['change'] = True
m.tune_wal_follows(FakeDb('default'), rs)
ok('wal_buffers already a change: left as it is (no follows mark)', rs[2]['change'] and not rs[2].get('follows'), rs[2])
rs = rows('737MB', '348MB')
m.tune_wal_follows(FakeDb(RuntimeError('gone')), rs)
ok('PostgreSQL not answering: nothing added, nothing raised', not rs[2]['change'])
rs = rows('737MB', '348MB')[:2]
m.tune_wal_follows(FakeDb('default'), rs)
ok('no wal_buffers row (MariaDB plan shape): nothing done', len(rs) == 2)

# ---- a plan older than its run --------------------------------------------------------------------
t = time.time()
ok('plan from before a finished run: stale', m.tune_stale({'at': t - 30}, {'state': 'done', 'ended': t - 10}, t))
ok('plan from before a failed run: stale', m.tune_stale({'at': t - 30}, {'state': 'failed', 'ended': t - 10}, t))
ok('plan worked out after the run: not stale', not m.tune_stale({'at': t - 5}, {'state': 'done', 'ended': t - 10}, t))
ok('a run still going: not stale (the run is shown)', not m.tune_stale({'at': t - 30}, {'state': 'running', 'ended': 0}, t))
ok('no run: not stale', not m.tune_stale({'at': t - 30}, {}, t))
ok('more than ten minutes after the run: no longer waited for', not m.tune_stale({'at': t - 900}, {'state': 'done', 'ended': t - 700}, t))
ok('no plan at all: not stale (said as not known)', not m.tune_stale({}, {'state': 'done', 'ended': t - 10}, t))

# ---- the plan worked out again on a new start -------------------------------------------------------
store = m.Storage(m.open_db())
store.db.make_tables()
calls = []
orig_plan, orig_stamp, orig_eng = m.tune_plan_for, m.tune_stamp, store.db.engine
STAMP = {'v': 'a'}
m.tune_plan_for = lambda s, typed, probe=True: calls.append(1) or {'machine': {'ram': 1, 'cpus': 2}, 'rows': [], 'version': '16'}
m.tune_stamp = lambda s: STAMP['v']
store.db.engine = 'postgres'
m.TUNE_PUB.update(at=-1e12, v=None)
try:
    m.tune_publish(store)
    m.tune_publish(store)
    ok('the same start: worked out once (kept two minutes)', len(calls) == 1, calls)
    STAMP['v'] = 'b'
    m.tune_publish(store)
    ok('PostgreSQL started anew or tuned: worked out again at once', len(calls) == 2, calls)
    m.tune_publish(store)
    ok('then kept again', len(calls) == 2, calls)
finally:
    m.tune_plan_for, m.tune_stamp, store.db.engine = orig_plan, orig_stamp, orig_eng
st = m.tune_stamp(store)
ok('the stamp of a server without PostgreSQL: made, no error', isinstance(st, str) and '|' in st, st)
store.set_meta('tune_last:' + m.node_name(), json.dumps({'at': 1}))
ok('a tuning written down changes the stamp', m.tune_stamp(store) != st)

# ---- the real PostgreSQL ----------------------------------------------------------------------------
try:
    out = subprocess.run(['sudo', '-u', 'postgres', 'psql', '-p', '5432', '-tAc',
                          "SELECT source FROM pg_settings WHERE name = 'wal_buffers'"],
                         capture_output=True, text=True, timeout=20)
    src = out.stdout.strip()
    ok('PostgreSQL 16: wal_buffers left to it says source "default" (what the code looks for)', src in ('default', 'override'), (src, out.stderr))
    sb = subprocess.run(['sudo', '-u', 'postgres', 'psql', '-p', '5432', '-tAc', 'SHOW shared_buffers'],
                        capture_output=True, text=True, timeout=20).stdout.strip()
    wb = subprocess.run(['sudo', '-u', 'postgres', 'psql', '-p', '5432', '-tAc', 'SHOW wal_buffers'],
                        capture_output=True, text=True, timeout=20).stdout.strip()
    ok('its auto value matches the code: %s -> %s' % (sb, wb), m.tune_same('postgres', m.tune_wal_auto(sb), wb), (sb, wb, m.tune_wal_auto(sb)))
except Exception as e:                                  # noqa: BLE001
    ok('the real PostgreSQL answered', False, e)

# ---- the page ---------------------------------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
ok('the popup keeps reading while a plan is older than its run', "else if (settling) tnAgain(3000);" in js)
ok('nothing is offered while it reads again', "if (settling) {" in js and "} else if (ADMIN && !going) {" in js)
ok('a stale card offers no button', re.search(r"!n\.stale && (!rd && )?\(n\.changes", js))
ok('wal_buffers marked as written with shared_buffers', "it.follows === 'shared_buffers'" in js)
css = open(V + '/web/assets/otp.css').read()
sp = open(V + '/web/assets/looks/spectro/otp.css').read()
ok('the spinning icon in both looks, still for reduced motion', '.tn-spin{' in css and '.tn-spin{' in sp and 'prefers-reduced-motion:reduce){.tn-spin' in css)
cs = json.load(open(V + '/web/lang/cs.json'))
blob = json.dumps(cs, ensure_ascii=False)
for s in ('Reading every node again after the run', 'Reading again', 'with shared_buffers'):
    ok('Czech for "%s"' % s, s in blob)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
