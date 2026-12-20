"""t_fix.py - 1.0.370 without a cluster: the other node's subscription tried from the right side
(the user's rebuild that stopped on "no pg_hba.conf entry for host <this node>"), the words that
make a slot broken, why an upgrade waits, pg_checksums found, the defaults."""
import os, sys, re, types
OTP_DIR = os.environ.get('OTP_DIR') or ('/home/claude/build/out/otp-' + (sys.argv[1] if len(sys.argv) > 1 and sys.argv[1][:2] == '1.' else '1.0.370'))
sys.path.insert(0, OTP_DIR)
sys.argv = ['x']
import otp  # noqa: E402
R = []


def ok(w, c, more=''):
    R.append(bool(c))
    print(('ok   ' if c else 'FAIL ') + w + (' (%s)' % (more,) if more and not c else ''), flush=True)


# ---- the subscription of the other node: tried as this node's own database -------------------
tried = []


class FakePg(types.ModuleType):
    err = None

    def connect(self, dsn):
        tried.append(dsn)
        if FakePg.err:
            raise Exception(FakePg.err)
        return types.SimpleNamespace(close=lambda: None)


fake = FakePg('psycopg2')
sys.modules['psycopg2'] = fake


class Db:
    def __init__(self):
        self.sql = []

    def run(self, s, a=()):
        self.sql.append(str(s))


peer_ci = otp.ha_conninfo('192.168.42.33', 5432, 'otp', 'otp', 'pw-not-real')
self_ci = otp.ha_conninfo_self(5432, 'otp', 'otp', 'pw-not-real')
ok('this node\'s own database is tried over 127.0.0.1', 'host=127.0.0.1' in self_ci and 'port=5432' in self_ci, self_ci)
HBA = ('FATAL: no pg_hba.conf entry for host "192.168.42.33", user "otp", database "otp", SSL encryption')
FakePg.err = HBA
db = Db(); tried.clear()
try:
    otp.ha_subscribe(db, 'otp_from_2', peer_ci, copy_data=False, probe=self_ci)
    made = True
except ValueError as e:
    made = str(e)
ok('the user\'s case: pg_hba refusing this machine to itself does not stop the rebuild', made is True, made)
ok('...the probe was this node\'s own database, not the other node\'s address', tried and 'host=127.0.0.1' in tried[0], tried)
ok('...the subscription is made with the real conninfo (the other node connects)',
   any('CREATE SUBSCRIPTION otp_from_2' in s and '192.168.42.33' in s for s in db.sql), db.sql)
FakePg.err = 'FATAL: password authentication failed for user "otp"'
db = Db()
try:
    otp.ha_subscribe(db, 'otp_from_2', peer_ci, copy_data=False, probe=self_ci)
    said = ''
except ValueError as e:
    said = str(e)
ok('a wrong password is still refused before anything is sent', 'password authentication failed' in said
   and not any('CREATE SUBSCRIPTION' in s for s in db.sql), said)
ok('...and the password is not in what is said', 'pw-not-real' not in said, said)
FakePg.err = 'FATAL: database "otp" does not exist'
try:
    otp.ha_subscribe(Db(), 'otp_from_2', peer_ci, copy_data=False, probe=self_ci)
    said = ''
except ValueError as e:
    said = str(e)
ok('a database that is not there is refused too', 'does not exist' in said, said)
FakePg.err = HBA
try:
    otp.ha_subscribe(Db(), 'otp_from_1', peer_ci, copy_data=False)
    said = ''
except ValueError as e:
    said = str(e)
ok('this node\'s own subscription (no probe) is tried from here as before', 'pg_hba.conf' in said, said)
FakePg.err = None
src = open(OTP_DIR + '/otp.py').read()
ok('the rebuild passes the probe for the subscription made on the other node',
   re.search(r'ha_subscribe\(remote, mine_on_peer, .*?probe=ha_conninfo_self\(', src, re.S) is not None)
del sys.modules['psycopg2']

# ---- broken: the words PostgreSQL says -------------------------------------------------------
user_pub = ('could not find record while sending logically-decoded data: invalid record length at '
            '2/338B54F8: expected at least 24, got 0')
user_sub = 'could not receive data from WAL stream: ERROR:  ' + user_pub
peek = 'could not find record for logical decoding: invalid record length at 0/1BDD0F0: expected at least 24, got 0'
for w, t in (('the publisher\'s line of the user', user_pub), ('the subscriber\'s line of the user', user_sub),
             ('what a peek says', peek), ('a WAL segment removed', 'requested WAL segment 0000000100000002000000AB has already been removed'),
             ('a slot that can no longer be read', 'can no longer get changes from replication slot "otp_from_1"')):
    ok('broken: ' + w, otp.REPL_BROKEN_RE.search(t))
for w, t in (('a cut', 'could not receive data from WAL stream: server closed the connection unexpectedly'),
             ('the other node away', 'could not connect to the publisher: connection to server at "10.0.0.2", port 5432 failed: Connection refused'),
             ('a slot busy', 'replication slot "otp_from_1" is active for PID 4242'),
             ('a duplicate', 'duplicate key value violates unique constraint "meta_pkey"')):
    ok('not broken: ' + w, not otp.REPL_BROKEN_RE.search(t))

# ---- the defaults ------------------------------------------------------------------------------
ok('a slot is "not taken" after 3 min, not at once', otp.REPL_IDLE_GRACE_S == 180, otp.REPL_IDLE_GRACE_S)
ok('a stalled slot is read at most every 10 min', otp.REPL_PROBE_EVERY_S == 600, otp.REPL_PROBE_EVERY_S)
ok('errors coming in said at most every 30 min', otp.REPL_ERR_EVENT_EVERY_S == 1800, otp.REPL_ERR_EVENT_EVERY_S)
ok('an upgrade says why after 2 min', otp.UPGRADE_STUCK_S == 120, otp.UPGRADE_STUCK_S)
ok('a rebuild asked by the other node is taken within 3 min, or not at all', otp.REBUILD_ASK_S == 180)

# ---- why an upgrade waits --------------------------------------------------------------------
otp.CONFIG['ha_mode'] = 'replicated'
real_nodes, real_rep, real_name = otp.ha_nodes, otp.ha_repl_state, otp.node_name
otp.node_name = lambda: 'otp1'
otp.ha_nodes = lambda store: [{'name': 'otp1', 'me': True, 'alive': True}, {'name': 'otp2', 'alive': True}]
otp.ha_repl_state = lambda store: {'outgoing': [{'active': False, 'broken': {'why': 'x'}}]}
w = otp.upgrade_stuck_why(None, 'otp2')
ok('waiting on otp2, replication broken: said, and the way out', 'broken' in w and 'rebuild otp2' in w and 'stop the upgrade' in w, w)
otp.ha_repl_state = lambda store: {'outgoing': [{'active': False}]}
w = otp.upgrade_stuck_why(None, 'otp2')
ok('...not taken: said', 'does not take what otp1 writes' in w, w)
otp.ha_nodes = lambda store: [{'name': 'otp1', 'me': True, 'alive': True}, {'name': 'otp2', 'alive': False, 'age': 3700}]
w = otp.upgrade_stuck_why(None, 'otp2')
ok('...not heard from: said', 'has not been heard from' in w, w)
w = otp.upgrade_stuck_why(None, 'otp1')
ok('...this node itself: it waits for the others', 'waits for the other nodes' in w, w)
otp.ha_nodes, otp.ha_repl_state, otp.node_name = real_nodes, real_rep, real_name
otp.CONFIG['ha_mode'] = ''

# ---- pg_checksums ------------------------------------------------------------------------------
real_admin = otp.pg_admin
otp.pg_admin = lambda sql, port=5432, db='postgres', secret=False: '160000'
tool = otp.pg_checksums_tool(5432)
ok('pg_checksums of PostgreSQL 16 is found', tool.endswith('pg_checksums') and '16' in tool, tool)
otp.pg_admin = lambda sql, port=5432, db='postgres', secret=False: '990000'
ok('...and none of a version not installed', otp.pg_checksums_tool(5432) == '' or '99' in otp.pg_checksums_tool(5432))
otp.pg_admin = real_admin
ok('the command line knows --pg-checksums status|on', "'--pg-checksums'" in src and "choices=('status', 'on')" in src)
print('ALL %d / %d' % (sum(R), len(R)))
