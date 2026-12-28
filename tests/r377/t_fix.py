"""t_fix.py VERSION - 1.0.377, the database server tuned on every node (in-process, SQLite, the
cluster made up): the order (the VIP holder last, then this page's node), what a plan needs, why
not (each reason, in its order), a chained ask keeps the node of the first page, the root helper's
marks read from what `otp --pg-tune apply --yes` prints, the CLI, the PHP lists, the pages' source."""
import os, re, sys, json, time, tempfile, subprocess
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.377'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r377-')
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


store = m.Storage(m.open_db())
store.db.make_tables()
m.HA_STORE['store'] = store


def row(name, now, want, restart=False):
    return {'name': name, 'now': now, 'want': want, 'restart': restart, 'change': now != want}


PLANS = {
    'otp1': {'at': time.time(), 'rows': [row('work_mem', '4MB', '16MB'), row('shared_buffers', '128MB', '737MB', True)], 'pending': []},
    'otp2': {'at': time.time(), 'rows': [row('work_mem', '4MB', '16MB')], 'pending': []},
    'otp3': {'at': time.time(), 'rows': [row('work_mem', '16MB', '16MB')], 'pending': []},
}

# ---- what a plan needs --------------------------------------------------------------------------
ch, rs = m.tune_needs(PLANS['otp1'])
ok('a plan with a setting taken at a start: two changes, a restart', len(ch) == 2 and rs is True, (ch, rs))
ch, rs = m.tune_needs(PLANS['otp2'])
ok('only settings taken at once: no restart', len(ch) == 1 and rs is False, (ch, rs))
ch, rs = m.tune_needs({'rows': [], 'pending': ['shared_buffers']})
ok('nothing to change but a setting waiting for a start: a restart', ch == [] and rs is True)
ok('no plan: nothing', m.tune_needs(None) == ([], False))

# ---- the order ------------------------------------------------------------------------------------
saved = {k: getattr(m, k) for k in ('host_nodes', 'tune_plan_of', 'tune_vip_node', 'node_name')}
try:
    m.host_nodes = lambda s: ['otp1', 'otp2', 'otp3']
    m.tune_plan_of = lambda s, n: PLANS.get(n) or {}
    m.node_name = lambda: 'otp1'
    m.tune_vip_node = lambda s: 'otp2'
    ok('the order: the VIP holder last, nothing for a node with nothing to change', m.tune_order(store) == ['otp1', 'otp2'], m.tune_order(store))
    m.tune_vip_node = lambda s: 'otp1'
    ok('the page\'s node holding the VIP: it goes last', m.tune_order(store) == ['otp2', 'otp1'], m.tune_order(store))
    m.tune_vip_node = lambda s: ''
    ok('no VIP address: the page\'s node last', m.tune_order(store) == ['otp2', 'otp1'], m.tune_order(store))
    PLANS['otp3']['pending'] = ['shared_buffers']
    m.tune_vip_node = lambda s: 'otp3'
    ok('a node waiting for a start is in the order too', m.tune_order(store) == ['otp2', 'otp1', 'otp3'], m.tune_order(store))
finally:
    for k, v in saved.items():
        setattr(m, k, v)

# ---- why not --------------------------------------------------------------------------------------
ok('SQLite: why not said', 'PostgreSQL' in m.tune_why_not(store, 'otp1'), m.tune_why_not(store, 'otp1'))
store.db.engine = 'postgres'                            # the checks after the engine's, on the made-up cluster
saved = {k: getattr(m, k) for k in ('host_nodes', 'tune_plan_of', 'node_name', 'tune_busy', 'cluster_busy',
                                     'host_alive', 'maintenance_row', 'node_stepped_aside', 'ha_repl_state',
                                     'clock_skew_of')}
try:
    m.host_nodes = lambda s: ['otp1', 'otp2']
    m.node_name = lambda: 'otp1'
    m.clock_skew_of = lambda s, n: 0.0
    P = {}
    m.tune_plan_of = lambda s, n: P.get(n) or {}
    m.tune_busy = lambda s: ''
    m.cluster_busy = lambda s, skip=(): ''
    m.host_alive = lambda s: {'otp1': True, 'otp2': True}
    m.maintenance_row = lambda s, n: {}
    m.node_stepped_aside = lambda s, n: False
    m.ha_repl_state = lambda s: {'healthy': True}
    m.CONFIG['ha_mode'] = 'replicated'
    ok('an unknown node', 'no node called' in m.tune_why_not(store, 'otp9'))
    ok('no plan from it: not said yet, 1.0.377 named', '1.0.377' in m.tune_why_not(store, 'otp2'), m.tune_why_not(store, 'otp2'))
    P['otp2'] = dict(PLANS['otp1'], at=time.time() - 1000)
    ok('a plan too old: is it running?', 'for a while' in m.tune_why_not(store, 'otp2'), m.tune_why_not(store, 'otp2'))
    P['otp2'] = dict(PLANS['otp1'], at=time.time(), why_not_here='PostgreSQL of otp2 runs on another machine (db1)')
    ok('PostgreSQL elsewhere: its own words', 'another machine' in m.tune_why_not(store, 'otp2'))
    P['otp2'] = dict(PLANS['otp1'], at=time.time(), need_facts=True)
    ok('the machine not read: said', 'could not be read' in m.tune_why_not(store, 'otp2'))
    P['otp2'] = dict(PLANS['otp3'], at=time.time(), pending=[])
    ok('nothing to change: said', m.tune_why_not(store, 'otp2') == 'nothing to change on otp2', m.tune_why_not(store, 'otp2'))
    P['otp2'] = dict(PLANS['otp1'], at=time.time())
    ok('a plan with changes, everything ready: nothing against it', m.tune_why_not(store, 'otp2') == '', m.tune_why_not(store, 'otp2'))
    m.tune_busy = lambda s: 'otp1'
    ok('another node being tuned: one node at a time', 'one node at a time' in m.tune_why_not(store, 'otp2'))
    m.tune_busy = lambda s: ''
    m.cluster_busy = lambda s, skip=(): 'an upgrade is going on'
    ok('an upgrade going on: wait for it', 'an upgrade is going on - wait' in m.tune_why_not(store, 'otp2'))
    m.cluster_busy = lambda s, skip=(): ''
    m.host_alive = lambda s: {'otp1': True, 'otp2': False}
    ok('the node not heard from', 'not heard from' in m.tune_why_not(store, 'otp2'))
    m.host_alive = lambda s: {'otp1': True, 'otp2': True}
    m.maintenance_row = lambda s, n: {'on': True} if n == 'otp1' else {}
    ok('a restart with the other node in maintenance: refused (RADIUS)', 'RADIUS' in m.tune_why_not(store, 'otp2'))
    P['otp2'] = dict(PLANS['otp2'], at=time.time())
    ok('...but settings taken at once: let through', m.tune_why_not(store, 'otp2') == '', m.tune_why_not(store, 'otp2'))
    m.maintenance_row = lambda s, n: {}
    P['otp2'] = dict(PLANS['otp1'], at=time.time())
    m.ha_repl_state = lambda s: {'broken': True}
    ok('the replication broken: rebuild first', 'rebuild first' in m.tune_why_not(store, 'otp2'))
    m.ha_repl_state = lambda s: {'healthy': False}
    ok('the replication not both ways: said', 'both ways' in m.tune_why_not(store, 'otp2'))
finally:
    for k, v in saved.items():
        setattr(m, k, v)
    store.db.engine = 'sqlite'

# ---- the source: a chained ask keeps the node of the first page; the busy check is in cluster_busy --
src = open(V + '/otp.py').read()
ok('a chained ask passes on the node of the first page', "origin=row.get('from') or ''" in src and
   "'from': str(origin or node_name())[:100]" in src)
ok('a tuning stops other cluster work (cluster_busy)', "is being tuned' % n" in src or 'being tuned' in src[src.index('def cluster_busy'):src.index('def cluster_busy') + 4000])

# ---- the root helper's marks, read from what the command prints ----------------------------------
web = open(V + '/deploy/otp_web.py').read()
marks = re.search(r"PGTUNE_MARKS = \((.*?\))\)\n", web, re.S)
ok('the helper has its marks', bool(marks))
MK = eval('(' + marks.group(1) + ')') if marks else ()
LINES = {
    'set': '[ ok ] the settings put in on otp2: shared_buffers, work_mem',
    'maint': '[ ok ] otp2: in maintenance',
    'vip': '  the VIP address 192.168.42.30 moved to the other node (3 s)',
    'restarted': '  PostgreSQL restarted (2 s)',
    'repl': '  the replication goes both ways again',
    'back': '[ ok ] otp2: back in service',
}
for k, line in LINES.items():
    got = [n for n, rx in MK if re.search(rx, line)]
    ok('helper mark %s from %r' % (k, line.strip()[:50]), k in got, got)
ok('the helper refuses while the checksums work runs', 'pgtune_running' in web and 'pgsums_running' in web)
ok('otp-web.path wakes for a tuning ask', 'pgtune.ask' in open(V + '/deploy/otp-web.path').read())

# ---- the command line -----------------------------------------------------------------------------
h = subprocess.run([sys.executable, '-I', V + '/otp.py', '--help'], capture_output=True, text=True).stdout
ok('otp --help names --pg-tune', '--pg-tune' in h)
r = subprocess.run([sys.executable, '-I', V + '/otp.py', '--pg-tune'], capture_output=True, text=True,
                   env=dict(os.environ))
ok('otp --pg-tune on SQLite: says it is PostgreSQL\'s, not a traceback', 'Traceback' not in r.stderr + r.stdout and
   'PostgreSQL' in r.stderr + r.stdout, (r.stdout + r.stderr)[-300:])

# ---- the PHP lists and the pages -----------------------------------------------------------------
php = open(V + '/web/admin/index.php').read()
ok('PHP: dbtune is a read and a write', php.count("'dbtune' => '/api/dbtune'") == 2)
js = open(V + '/web/assets/admin.js').read()
ot = js[js.index('function openTune'):js.index('function openTune') + 1200]
ok('the popup: a cluster with more than one node gets every node, anything else as before',
   "d.cluster && (d.nodes || []).length > 1" in ot and 'tnOpen(d)' in ot and 'else tuneLook()' in ot)
ok('...an error asking: the popup of before', '.catch(function () { if (modalStill(ticket)) tuneLook(); })' in ot)
ok('the popup looks again only while something goes on, one ask at a time', 'if (going) tnAgain(2000)' in js and 'TN.inflight' in js)
css = open(V + '/web/assets/otp.css').read()
sp = open(V + '/web/assets/looks/spectro/otp.css').read()
ok('its styles in both looks', '.tn-node{' in css and '.tn-node{' in sp)
print('ALL %d / %d' % (sum(R), len(R)))
