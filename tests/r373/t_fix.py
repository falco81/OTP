"""t_fix.py VERSION - 1.0.373, round 2 of the bug hunt (in-process, SQLite): the cap of wrong
directory passwords per person with a row of the other node; SNMP texts cut to 255 bytes and a
'right again' trap sent again; the SIEM keeps lines of a collector away a moment; a role does not
search what it does not see; the trash and a person in the directory behind their switches; an
SQLite file whose path has # ? %; --limit below 0; an import with files not taken; LIKE's _."""
import os, sys, json, time, tempfile, subprocess
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.373'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r373-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'r373'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


SRC = open(V + '/otp.py', encoding='utf-8').read()
store = m.Storage(m.open_db())
store.db.make_tables()
m.sealing_key(make=True)

# 1. node_key_add with the other node's row: its own time told to the caller
k = m.node_key('pwcap', 'novak@x.cz')
other = k.replace('r373', 'zz-other') if 'r373' in k else k + ':zz'
store.db.run('INSERT INTO meta (k, v) VALUES (?, ?)', (other, json.dumps([time.time() - 5])))
rows = m.node_key_rows(store, 'pwcap', 'novak@x.cz')
ok('1 the other node\'s row is one of the rows', any(r['k'] == other for r in rows), [r['k'] for r in rows])
mine = []
done = m.node_key_add(store, 'pwcap', 'novak@x.cz', 600, limit=5, got=mine)
ok('1 written, and its own time told to the caller (it was lost with another node\'s row)',
   done and len(mine) == 1, (done, mine))

# 2. SNMP
ok('2 snmp_cut: 255 bytes at most, letters whole', len(m.snmp_cut('ž' * 300).encode('utf-8')) <= 255 and
   m.snmp_cut('ž' * 300).encode('utf-8').decode('utf-8'))
ok('2 ...short text as it is', m.snmp_cut('disk full') == 'disk full' and m.snmp_cut(None) == '')
ok('2 a right-again trap not sent everywhere is sent again (kept, tries counted)',
   'clear_tries' in SRC and 'SNMP_CLEAR_TRIES = 60' in SRC)
ok('2 the traps in English always', "snmp_traps_tick(daemon, alert_problems(store, 'en'))" in SRC)

# 3. SIEM held lines
s = m.Siem.__new__(m.Siem)
s.held, s.dropped = {}, 0
for i in range(m.SIEM_HELD + 3):
    s._hold('k', b'line %d' % i)
ok('3 held per collector, at most SIEM_HELD, the newest kept, the rest counted as dropped',
   len(s.held['k']) == m.SIEM_HELD and s.held['k'][-1] == b'line %d' % (m.SIEM_HELD + 2) and s.dropped == 3,
   (len(s.held['k']), s.dropped))

# 4. RBAC: a role does not search what it does not see
m.store_set = None
rows_all = [('a@x.cz', 'tajna poznamka'), ('b@x.cz', '')]
for n, note in rows_all:
    store.db.run("INSERT INTO tokens (name, secret, state, note, created) VALUES (?, ?, 'active', ?, ?)",
                 (n, 'x', note, time.time()))
got, _ = store.tokens(q='tajna')
ok('4 the word search finds a note (no switch off)', [r['name'] for r in got] == ['a@x.cz'])
got, _ = store.tokens(q='tajna', blind=('note',))
ok('4 ...not for a role that does not see notes', got == [], [r['name'] for r in got])
got, _ = store.tokens(q='a@x', blind=('note', 'dest'))
ok('4 ...the name is searched all the same', [r['name'] for r in got] == ['a@x.cz'])
lq = m.ListQuery('tokens', 'note:tajna')
ok('4 a field the role does not see refused in a search', m.rbac_query_blind(lq, ('note',)) and
   not m.rbac_query_blind(lq, ()) and not m.rbac_query_blind(m.ListQuery('tokens', 'name:a*'), ('note',)))
ok('4 the Log of codes and the outgoing mail suggested only to who sees them',
   m.RBAC_LIST.get('otp') == 'see.requests' and m.RBAC_LIST.get('mailq') == 'see.mailq')
i = SRC.index('def _tokens_trash(h)')
body = SRC[i:SRC.index('\n@route', i)]
ok('4 the trash: view.open asked, its rows stripped as one token is',
   "rbac_need(h, s, 'view.open')" in body and 'rbac_strip(r, hide)' in body)
ok('4 a person looked up in the directory: the whois switch', SRC.count("'see.whois')      # a person in the directory (1.0.373)") == 1)
ok('4 "Try my certificate": the whois switch; a ticket\'s groups to a full administrator only',
   "what the\n        # directory says of its person is the whois switch's (1.0.373).\n        s = h.me()\n        rbac_need(h, s, 'see.whois')" in SRC and
   "if s.get('role') == 'fulladmin' else []" in SRC)

# 5. SQLite file with # ? % in its path
dd = os.path.join(D, 'old#1 %3F?x')
os.makedirs(dd, exist_ok=True)
import sqlite3
p = os.path.join(dd, 'otp.db')
c = sqlite3.connect(p)
c.execute('CREATE TABLE t (a)')
c.commit()
c.close()
c = sqlite3.connect(m.sqlite_ro_uri(p), uri=True)
ok('5 an SQLite file opened by its own name though it has # ? and %', c.execute(
    "SELECT name FROM sqlite_master").fetchall() == [('t',)])
c.close()
try:
    sqlite3.connect(m.sqlite_ro_uri(p), uri=True).execute('INSERT INTO t VALUES (1)')
    ro = False
except sqlite3.OperationalError:
    ro = True
ok('5 ...read-only still', ro)
ok('5 both places use it', SRC.count('sqlite3.connect(sqlite_ro_uri(path), uri=True)') == 2 and
   "'file:%s?mode=ro' % path" not in SRC)

# 6. --limit below 0
import argparse
try:
    m.cli_count('-1')
    neg = False
except argparse.ArgumentTypeError:
    neg = True
ok('6 --limit -1 refused (everything on SQLite, a traceback elsewhere)', neg and m.cli_count('0') == 0 and
   m.cli_count('25') == 25)
env = dict(os.environ)
r = subprocess.run([sys.executable, V + '/otp.py', '--events', '--limit', '-1'], capture_output=True,
                   text=True, env=env, timeout=120)
ok('6 ...said by the command, no traceback', r.returncode == 2 and 'below 0' in r.stderr and
   'Traceback' not in r.stderr, r.stderr[-300:])

# 7. import with files not taken: exit 1
# The command line runs as the service's account: the state is its.
subprocess.run(['chown', '-R', 'otp:otp', D])
imp = os.path.join(D, 'imp')
os.makedirs(imp)
open(os.path.join(imp, 'bad.totp'), 'w').write('JBSWY3DPEHPK3PXP\n" OTP_DIGITS x\n')
r = subprocess.run([sys.executable, V + '/otp.py', '--import-totpcgi', imp], capture_output=True,
                   text=True, env=env, timeout=120)
ok('7 an import where a file was not taken ends with 1', r.returncode == 1 and 'not taken' in r.stdout and 'not imported' in r.stdout,
   (r.returncode, r.stdout[-300:], r.stderr[-300:]))

# 8. LIKE's _ in the prefixes of this node's own rows
store.db.run("INSERT INTO meta (k, v) VALUES ('dbXjob:1', 'x')")
store.db.run("INSERT INTO meta (k, v) VALUES ('db_job:1', 'x')")
q = "SELECT k FROM meta WHERE k IN ('dbXjob:1', 'db_job:1') AND " + ' AND '.join(
    "k NOT LIKE '%s%%' ESCAPE '!'" % m.like_pattern(p) for p in m.META_TRANSIENT)
ok('8 db_job: is this node\'s, dbXjob: is not (an _ was any letter)',
   [r['k'] for r in store.db.rows(q)] == ['dbXjob:1'])
ok('8 both places escape it', SRC.count("ESCAPE '!'\" % like_pattern(p") >= 1 and
   "k NOT LIKE '%s%%'\" % p for p in META_TRANSIENT" not in SRC)

# 9. replication's last errors said once the 30 min are over
i = SRC.index("HA_SEEN['errnew:' + name] = HA_SEEN.get('errnew:' + name, 0) + errs - was")
ok('9 the errors that came last said too, not only on a new one',
   "if HA_SEEN.get('errnew:' + name):" in SRC[i:i + 600])

# 10. the root helper
W = open(V + '/deploy/otp_web.py', encoding='utf-8').read()
ok('10 sshd changed by one hand at a time', 'with sshd_one_hand():\n        return _sshd_put_back(why)' in W and
   'with sshd_one_hand():\n        return _sshd_do(r)' in W)
ok('10 a reload that failed when put back said', "'reload_failed': reloaded" in W)
ok('10 dnf needs-restarting missing or hung: not a failed update',
   'except (OSError, subprocess.TimeoutExpired) as e:' in W)
import importlib.util
spec = importlib.util.spec_from_file_location('ow', V + '/deploy/otp_web.py')
ow = importlib.util.module_from_spec(spec)
os.environ['OTP_SSHD_LOCK'] = os.path.join(D, 'sshd.lock')
try:
    spec.loader.exec_module(ow)
    ow.SSHD_LOCK = os.path.join(D, 'sshd.lock')
    with ow.sshd_one_hand():
        with ow.sshd_one_hand():
            inner = ow._SSHD_HELD[0]
    ok('10 ...taken again inside by the same hand (no deadlock), let go after',
       inner == 2 and ow._SSHD_HELD == [0, None])
except SystemExit:
    ok('10 the helper loads', False)

print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
