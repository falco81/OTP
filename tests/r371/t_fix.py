"""t_fix.py VERSION - 1.0.371 by itself: why a node's checksums cannot be switched on from the pages
(every refusal, in a cluster and on one server), the steps the root helper reads off the command's
lines, who the command says did it, and the one-at-a-time hold on the other work of a cluster."""
import os, re, sys, types, importlib.util, tempfile, pathlib
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.371'
D = '/home/claude/build/out/otp-' + VER
sys.path.insert(0, D); sys.argv = ['x']
os.environ.setdefault('OTP_STATE', tempfile.mkdtemp())
import otp  # noqa: E402
R = []
def ok(c, m): R.append(bool(c)); print(('PASS ' if c else 'FAIL ') + m)


class DB:
    engine = 'postgres'


class Store:
    db = DB()


S = Store()
F = {'nodes': ['n1', 'n2'], 'alive': {'n1': True, 'n2': True}, 'maint': {}, 'aside': set(),
     'busy': '', 'cbusy': '', 'rep': {'healthy': True}, 'mode': 'replicated', 'me': 'n1'}
otp.host_nodes = lambda st: list(F['nodes'])
otp.host_alive = lambda st: dict(F['alive'])
otp.maintenance_row = lambda st, n: {'on': True} if F['maint'].get(n) else {}
otp.node_stepped_aside = lambda st, n: n in F['aside']
otp.sums_busy = lambda st: F['busy']
otp.cluster_busy = lambda st, skip=(): F['cbusy']
otp.ha_repl_state = lambda st: dict(F['rep'])
otp.node_name = lambda: F['me']


def why(name, view, **kw):
    old = {k: F[k] for k in kw}
    F.update(kw)
    otp.CONFIG['ha_mode'] = F['mode']
    try:
        return otp.sums_why_not(S, name, view)
    finally:
        F.update(old)


OFF = [{'name': 'n1', 'on': False, 'here': True}, {'name': 'n2', 'on': False, 'here': True}]
ok(why('n2', OFF) == '', 'a cluster, all well: the other node can be switched on')
ok(why('n1', OFF) == '', 'and this one')
ok('no node called' in why('n9', OFF), 'an unknown node')
ok(why('n2', [OFF[0], dict(OFF[1], on=True)]) == 'they are on already', 'already on')
ok('has not said yet' in why('n2', [OFF[0], {'name': 'n2', 'unknown': True}]), 'a node on an older version')
ok('database server' in why('n2', [OFF[0], dict(OFF[1], here=False)]), 'PostgreSQL on a server of its own')
ok('being switched on - one node at a time' in why('n1', OFF, busy='n2'), 'one at a time')
ok(why('n1', OFF, cbusy='an upgrade is going on').startswith('an upgrade is going on - wait'), 'other cluster work')
ok('not heard from' in why('n2', OFF, alive={'n1': True, 'n2': False}), 'the node itself away')
ok('no other node is in service' in why('n2', OFF, maint={'n1': True}), 'the other in maintenance')
ok('no other node is in service' in why('n2', OFF, alive={'n1': False, 'n2': True}), 'the other away')
ok('broken - rebuild first' in why('n2', OFF, rep={'broken': True}), 'the replication broken')
ok('does not go both ways' in why('n2', OFF, rep={'healthy': False}), 'the replication waiting')
ok(why('n2', OFF, mode='shared') == '', 'a shared database: no replication asked about')
# one server
one = [{'name': 'n1', 'on': False, 'here': True}]
web = pathlib.Path(tempfile.mkdtemp())
otp.WEB_DIR = web
ok(why('n1', one, nodes=['n1'], mode='') == '', 'one server with its root helper')
otp.WEB_DIR = web / 'missing'
ok('root helper' in why('n1', one, nodes=['n1'], mode=''), 'one server without it')
otp.WEB_DIR = web

class Lite:
    engine = 'sqlite'
S2 = Store(); S2.db = Lite()
ok('data checksums are PostgreSQL' in otp.sums_why_not(S2, 'n1', []), 'not PostgreSQL')

# the steps the root helper reads off the lines of `otp --pg-checksums on --yes`
spec = importlib.util.spec_from_file_location('otpweb', D + '/deploy/otp_web.py')
web_mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(web_mod)
LINES = ['✔ otp2: in maintenance', '  otp is stopped on this node', '  PostgreSQL stopped (postgresql.service)',
         '  every page written with its checksum (1 s)', '  PostgreSQL started again',
         '  otp is started again on this node', '  the replication goes both ways again',
         '✔ otp2: back in service', '✔ the data checksums of otp2 are on']
def marks(lines):
    out = []
    for k, rx in web_mod.PGSUMS_MARKS:
        if any(re.search(rx, l) for l in lines):
            out.append(k)
    return out
ok(marks(LINES) == ['maint', 'stopped', 'written', 'started', 'repl', 'back'], 'every step from a run in a cluster')
ok(marks(LINES[:3]) == ['maint', 'stopped'], 'the first two only while they are')
one_lines = ['  otp is stopped on this node', '  PostgreSQL stopped (cluster 16/main)',
             '  every page written with its checksum (1 s)', '  PostgreSQL started again', '  otp is started again on this node']
ok(marks(one_lines) == ['stopped', 'written', 'started'], 'one server: no maintenance, no replication')
ok('back' not in marks(['[fail] the data checksums are not on: x', '  otp2 stays in maintenance - put right, then: otp --maintenance off']),
   'a failure is not "back in service"')
ok(marks(['✔ the data checksums of otp2 are on already']) [-1] == 'back', 'already on: all done')

# who the command says did it
os.environ['OTP_ASKED_BY'] = 'admin (pages, on otp1)'
root = os.geteuid() == 0
ok((otp.cli_who() == 'admin (pages, on otp1)') == root, 'asked through the root helper: the admin, from the pages')
os.environ['OTP_ASKED_BY'] = 'x; rm -rf /'
ok(otp.cli_who() != 'x; rm -rf /', 'a strange name is not taken')
del os.environ['OTP_ASKED_BY']
ok(otp.cli_who().startswith('command line'), 'without it: the command line')

# the pages' API names go through the PHP front (dbsums too) - t_phpmap.py does it whole
php = open(D + '/web/admin/index.php').read()
ok(php.count("'dbsums' => '/api/dbsums'") == 2, 'dbsums is a read and a write of the PHP front')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
