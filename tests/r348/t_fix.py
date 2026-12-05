"""t_fix.py - 1.0.348: a copy put back over a database in use leaves who is signed in as it is at that moment and
adds to the codes used up (never empties them); a copy without its key whose tokens the cluster's key cannot
open is refused in a cluster before anything is replaced; the command line's restores said to both nodes; the
job's word said on a connection of its own while a copy loads; a machine with old events is not taken for one
installed anew; the command line's copies read in one transaction; RADIUS: a node busy at the directory steps
aside to a well other node, Status-Server alive only with the database, an empty password no guess.

    python3 t_fix.py VERSION          (T_DB=postgres for the same on PostgreSQL)
"""
import importlib.util, inspect, json, os, shutil, subprocess, sys, tempfile, atexit, time, gzip
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.348'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r348_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r348', 'DROP ROLE IF EXISTS r348',
                "CREATE ROLE r348 LOGIN PASSWORD 'r348-test-pw'", 'CREATE DATABASE r348 OWNER r348'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r348',
               'db_user': 'r348', 'db_password': 'r348-test-pw', 'node_name': 'fx348', 'api_port': 29979},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx348', 'api_port': 29978}, open(D + '/config.json', 'w'))
ENV = dict(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
os.environ.update(ENV)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
m.sealing_key(make=True)
st = m.Storage(m.open_db())
st.db.make_tables()
tk = m.Tokens(st)
src = open(V + '/otp.py').read()

# ---- 1. load_tables over a database in use -------------------------------------------------------------------------
tk.enroll('anna', 'test')
for k in ('code-a', 'code-b'):
    st.db.run('INSERT INTO token_once (k, node, ts) VALUES (?, ?, ?)', (k, 1, time.time()))
s1 = st.session_new('admin', 'one', 'fulladmin', '127.0.0.1', 1)
s2 = st.session_new('admin', 'two', 'fulladmin', '127.0.0.1', 1)
COPY = TOP + '/copy.json.gz'
m.dump_tables(st.db, COPY)
# after the copy: a code used (the other node's, come by replication), a sign-out, a sign-in, a token made
st.db.run('INSERT INTO token_once (k, node, ts) VALUES (?, ?, ?)', ('code-c', 2, time.time()))
hashes = lambda: sorted(r['name'] for r in st.db.rows('SELECT name FROM sessions'))
st.db.run("DELETE FROM sessions WHERE name = 'two'")
st.session_new('admin', 'three', 'fulladmin', '127.0.0.1', 1)
tk.enroll('bob', 'test')
before_sessions = hashes()
m.load_tables(st.db, COPY, live=True)
once = sorted(r['k'] for r in st.db.rows('SELECT k FROM token_once'))
ok('live: the codes used up added to, never emptied (the one used after the copy kept)', once == ['code-a', 'code-b', 'code-c'], once)
ok('live: who is signed in left as it was at that moment (a sign-out not undone)', hashes() == before_sessions == ['one', 'three'], (hashes(), before_sessions))
ok('live: the tokens as the copy had them', sorted(r['name'] for r in st.db.rows('SELECT name FROM tokens')) == ['anna'])
st.db.run('INSERT INTO token_once (k, node, ts) VALUES (?, ?, ?)', ('code-d', 1, time.time()))
ok('live: a code used after the load written (the numbering not in the way)', 'code-d' in [r['k'] for r in st.db.rows('SELECT k FROM token_once')])
# not live (a move into another database): as before - the copy's tables whole
m.load_tables(st.db, COPY)
once = sorted(r['k'] for r in st.db.rows('SELECT k FROM token_once'))
ok('not live (a move): the copy\'s used codes, as before', once == ['code-a', 'code-b'], once)
ok('not live (a move): the copy\'s sign-ins, as before', hashes() == ['one', 'two'], hashes())

# ---- 2. a copy whose tokens the key cannot open, refused in a cluster ---------------------------------------------
sample = m.copy_token_sample(COPY, 'copy')
ok('a copy\'s tokens read for a try', [x[0] for x in sample] == ['anna'] and sample[0][1], sample)
ok('...they open with this key', any(m.unseal_secret(s, m.token_bind(n)) for n, s in sample))
# another key's copy: the same tokens, sealed with a key not this one
other = TOP + '/other.json.gz'
with gzip.open(COPY, 'rt', encoding='utf-8') as f, gzip.open(other, 'wt', encoding='utf-8') as g:
    inside = False
    for line in f:
        got = json.loads(line)
        if set(got) == {'table'}:
            inside = got['table'] == 'tokens'
        elif inside and got.get('secret'):
            # sealed with another key: the same shape, other bytes - nothing opens it here
            import base64
            got['secret'] = 'sealed:2:' + base64.urlsafe_b64encode(os.urandom(64)).decode()
        g.write(json.dumps(got) + '\n')
real_in = m.in_cluster
m.in_cluster = lambda store: True
try:
    try:
        m.db_file_restore(st, other, 'test', from_name='other.json.gz', need_admin=False)
        refused = ''
    except ValueError as e:
        refused = str(e)
    ok('in a cluster: a copy without its key whose tokens do not open refused', 'do not open with the key both nodes use' in refused, refused)
    ok('...before anything was replaced (the tokens of now still there)', sorted(r['name'] for r in st.db.rows('SELECT name FROM tokens')) == ['anna'])
    try:
        m.db_file_restore(st, COPY, 'test', from_name='copy.json.gz', need_admin=False)
        good = ''
    except ValueError as e:
        good = str(e)
    ok('in a cluster: a copy whose tokens open goes on as before', 'do not open' not in good, good)
finally:
    m.in_cluster = real_in

# ---- 3..6: the pieces in place -------------------------------------------------------------------------------------
cli = inspect.getsource(m.main) if hasattr(m, 'main') else src
ok('the command line\'s restores: the store said to the jobs (both)', src.count("HA_STORE['store'] = HA_STORE.get('store') or store") == 2)
ok('the beats say the job on a connection of their own while a copy loads', src.count('job_publish_apart(') >= 3 and 'def job_apart_close' in src)
apart = {}
real_store = m.HA_STORE.get('store')
m.HA_STORE['store'] = st
st.db.restoring = True
try:
    m.job_publish_apart({'running': True, 'what': 'test', 'began': time.time()}, apart)
finally:
    st.db.restoring = False
    m.job_apart_close(apart)
    m.HA_STORE['store'] = real_store
row = json.loads(st.get_meta('db_job:fx348') or '{}')
if PG:
    ok('PostgreSQL: the job\'s word written on its own connection during a load', row.get('what') == 'test' and row.get('node') == 'fx348', row)
else:
    ok('SQLite: the job\'s word written as before (one connection anyway)', row.get('what') == 'test', row)
ok('a machine with events older than a day: not one installed anew', "time.time() - float(oldest) > 86400" in inspect.getsource(m.rb_restore))
ok('the command line\'s copies read in one transaction', 'DAEMON_DB[0] is None and not getattr(db, \'in_tx\', False)' in inspect.getsource(m.dump_tables))
# a copy made outside the daemon: one transaction begun and ended
seen = []
real_b, real_e = m._dump_snapshot_begin, m._dump_snapshot_end
m._dump_snapshot_begin = lambda db: seen.append('begin') or real_b(db)
m._dump_snapshot_end = lambda db, ok: seen.append('end') or real_e(db, ok)
try:
    m.dump_tables(st.db, TOP + '/c2.json.gz')
finally:
    m._dump_snapshot_begin, m._dump_snapshot_end = real_b, real_e
ok('...made here: one transaction begun and ended', seen == ['begin', 'end'], seen)
ok('...and the copy whole', m.copy_token_sample(TOP + '/c2.json.gz', 'copy')[0][0] == 'anna')

# ---- RADIUS ----------------------------------------------------------------------------------------------------------
ok('a node busy at the directory: left to a well other node', "this node is busy at the directory - the other node answers" in src)


class E(Exception):
    pass


class Dd(object):
    silent = ''
    def refuse(self, w):
        self.said = w
        return self


srv = object.__new__(m.RadiusServer)
au = object.__new__(m.Authenticator)
au.store = st
srv.d = type('Dm', (), {'store': st})()   # as the daemon gives it (1.0.349)
if True:
    real_f = m.clock_dir_failover
    try:
        m.clock_dir_failover = lambda store: 'the directory cannot be reached from this node - the other node answers'
        e = E('busy'); e.held = True; e.busy_said = 'this node is busy: 9 requests wait'
        d = au.ldap_gone(Dd(), e)
        ok('busy, the other node well: no answer (it asks the other node)', d.silent.startswith('this node is busy at the directory'), d.silent)
        e = E('refused'); e.refused = True
        d = au.ldap_gone(Dd(), e)
        ok('the reading account refused: refused as before (the same there)', not d.silent)
        m.clock_dir_failover = lambda store: ''
        e = E('busy'); e.held = True
        d = au.ldap_gone(Dd(), e)
        ok('busy, no step aside (the setting off, or the other node not well): refused as before', not d.silent and 'busy' in d.said, d.said)
    finally:
        m.clock_dir_failover = real_f
    m.DB_TROUBLE_SEEN.update(at=time.time())
    ok('Status-Server: not alive with the database in trouble a moment ago', srv.status_db_ok() is False)
    m.DB_TROUBLE_SEEN.update(at=0)
    srv._status_db = None
    ok('Status-Server: alive with the database answering', srv.status_db_ok() is True)
ok('an empty password counted as no guess', 'the password is empty' in m.GUARD_NOT_GUESSES)
print('ALL %d / %d' % (sum(R), len(R)))
