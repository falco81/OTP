"""t_broken.py VER - 1.0.370 in the HA sandbox: a replication slot made unreadable the way the
storage of a user's node made it (one WAL record zeroed after a clean shutdown), found by both
nodes, said once, and put right by "Rebuild nodea from nodeb" asked on nodeb's pages."""
import os, sys, json, time, subprocess, struct, re
sys.path.insert(0, '/home/claude/work/hasb/full')
import halib as H  # noqa: E402
from halib import ok, done, call, dbq, psql  # noqa: E402

FAST = {'OTP_REPL_IDLE_GRACE_S': '15', 'OTP_REPL_PROBE_EVERY_S': '10', 'OTP_REPL_ERR_EVENT_EVERY_S': '600',
        'OTP_UPGRADE_STUCK_S': '10'}
PGBIN = '/usr/lib/postgresql/16/bin'


def start(n):
    subprocess.run(['bash', H.H + '/start.sh', n, H.VER], env=dict(os.environ, **FAST))
    return H.up(n)


def api(n, path, body=None):
    st, got = call(n, path, body)
    if st == 401:
        H.login(n)
        st, got = call(n, path, body)
    return st, got


def wait(what, fn, secs):
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            got = fn()
        except Exception:                               # noqa: BLE001
            got = None
        if got:
            return got
        time.sleep(2)
    return None


def cli(n, *a):
    r = subprocess.run([sys.executable, '-I', H.V + '/otp.py'] + list(a), env=H.E[n], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def events(n, needle):
    return int(dbq(n, "SELECT count(*) FROM events WHERE words LIKE '%%%s%%'" % needle.replace("'", "''")) or 0)


def lsn(s):
    hi, lo = s.split('/')
    return (int(hi, 16) << 32) | int(lo, 16)


# ---- the accounts and the daemons, fast ----------------------------------------------------------
H.helpers_on()
for n in 'ab':
    r = subprocess.run([sys.executable, '-I', H.V + '/otp.py', '--passwd', 'local'],
                       env=dict(H.E[n], OTP_PASSWORD=H.ADMIN_PW), capture_output=True, text=True)
    if r.returncode:
        subprocess.run([sys.executable, '-I', H.V + '/otp.py', '--add-user', 'local', '--role', 'fulladmin'],
                       env=dict(H.E[n], OTP_PASSWORD=H.ADMIN_PW), capture_output=True, text=True)
    H.stop(n)
for n in 'ab':
    ok('node %s up' % n, start(n))
    ok('signed in on %s' % n, H.login(n))
ok('both directions go at first', wait('healthy', lambda: api('a', '/api/ha')[1].get('replication', {}).get('healthy')
                                       and api('b', '/api/ha')[1].get('replication', {}).get('healthy'), 90))
st, d = api('b', '/api/ha')
ok('the view has peer_rebuild and checksums', 'peer_rebuild' in d and isinstance(d.get('checksums'), list), d.keys())
ok('nothing stalled while healthy', not d['replication'].get('stalled'), d['replication'].get('stalled'))
st, got = api('b', '/api/ha', {'action': 'rebuild_peer'})
ok('rebuild_peer is accepted while healthy (asked)', st == 200 and got.get('rebuild', {}).get('state') == 'asked', (st, got))
ok('...and refused by nodea, whose replication goes',
   wait('refused', lambda: (api('b', '/api/ha')[1].get('peer_rebuild') or {}).get('state') == 'refused', 60))
ok('...said as an event on nodea', events('a', 'was not done: what comes in from it goes') >= 1)

# ---- the slot of nodeb made unreadable --------------------------------------------------------
BASE = {'b': events('b', 'is broken: PostgreSQL on'), 'a': events('a', 'new error(s)'), 'goes': events('b', 'goes again')}
dbq('a', 'ALTER SUBSCRIPTION otp_from_2 DISABLE')
time.sleep(3)
H.in_node('b', 'for i in range(40):\n    st.add_event("ha", "t_broken filler %d" % i, "info")\n')
slot = psql(5433, "SELECT restart_lsn || ' ' || confirmed_flush_lsn FROM pg_replication_slots WHERE slot_name = 'otp_from_2'")
ok('nodeb has the slot otp_from_2', bool(slot), slot)
restart, flushed = slot.split()
H.stop('b')
subprocess.run(['pg_ctlcluster', '16', 'second', 'stop'], check=True)
ctl = subprocess.run(['runuser', '-u', 'postgres', '--', PGBIN + '/pg_controldata', '/var/lib/postgresql/16/second'],
                     capture_output=True, text=True).stdout
ckpt = re.search(r"Latest checkpoint location:\s+(\S+)", ctl).group(1)
ok('cleanly shut down', 'shut down' in re.search(r"Database cluster state:\s+(.*)", ctl).group(1), ctl[:200])
wal = '/var/lib/postgresql/16/second/pg_wal'
dump = subprocess.run(['runuser', '-u', 'postgres', '--', PGBIN + '/pg_waldump', '-p', wal, '-s', flushed, '-e', ckpt],
                      capture_output=True, text=True).stdout
target = None
for line in dump.splitlines():
    m = re.search(r'lsn: (\S+), prev', line)
    t = re.search(r'len \(rec/tot\):\s+\d+/\s*(\d+)', line)
    if m and t and lsn(m.group(1)) > lsn(flushed) and lsn(m.group(1)) < lsn(ckpt):
        at = lsn(m.group(1))
        if (at % 8192) + int(t.group(1)) < 8192 and (at % 8192) > 40:      # within one page
            target = at
            break
ok('a record after where nodea stands, before the checkpoint', target is not None, dump[-400:])
segsz = 16 << 20
seg = target // segsz
fname = '%s/%08X%08X%08X' % (wal, 1, seg // 256, seg % 256)
with open(fname, 'r+b') as f:
    f.seek(target % segsz)
    f.write(b'\0' * 24)
print('zeroed 24 bytes at %X/%08X in %s' % (target >> 32, target & 0xffffffff, os.path.basename(fname)), flush=True)
subprocess.run(['pg_ctlcluster', '16', 'second', 'start'], check=True)
ok('nodeb up again', start('b'))
H.login('b')
dbq('a', 'ALTER SUBSCRIPTION otp_from_2 ENABLE')
logf = sorted(__import__('glob').glob('/var/log/postgresql/postgresql-16-second.log*'))
got = wait('the error in its log', lambda: any('could not find record while sending logically-decoded data'
                                              in open(p, errors='replace').read() for p in logf), 60)
ok('PostgreSQL of nodeb now says the error of the user\'s node', got)

# ---- found -----------------------------------------------------------------------------------
def b_broken():
    r = api('b', '/api/ha')[1].get('replication') or {}
    return r if r.get('broken') else None
rb = wait('nodeb finds it', b_broken, 150)
ok('nodeb finds its slot broken', rb, api('b', '/api/ha')[1].get('replication'))
if rb:
    ok('...going out, not healthy', rb['broken'][0].get('dir') == 'out' and not rb.get('healthy'), rb)
    ok('...the reason said', 'could not find record' in json.dumps(rb), rb)


def a_broken():
    r = api('a', '/api/ha')[1].get('replication') or {}
    return r if r.get('broken') else None
ra = wait('nodea learns it', a_broken, 200)
ok('nodea learns it from nodeb\'s health row', ra, api('a', '/api/ha')[1].get('replication'))
if ra:
    ok('...coming in', ra['broken'][0].get('dir') == 'in', ra['broken'])
rc, out = cli('b', '--ha-status')
ok('--ha-status on nodeb says BROKEN and the way out', 'BROKEN' in out and '--ha-resync' in out, out[-600:])
rc, out = cli('a', '--ha-status')
ok('--ha-status on nodea says BROKEN', 'BROKEN' in out, out[-600:])
ok('one event "is broken" on nodeb, not one every 5 s', events('b', 'is broken: PostgreSQL on') - BASE['b'] == 1,
   events('b', 'is broken: PostgreSQL on') - BASE['b'])
time.sleep(20)
ok('...still one 20 s later', events('b', 'is broken: PostgreSQL on') - BASE['b'] == 1, events('b', 'is broken: PostgreSQL on') - BASE['b'])
ok('nodea says the errors coming in at most once so far', events('a', 'new error(s)') - BASE['a'] <= 2, events('a', 'new error(s)') - BASE['a'])

# ---- put right from nodeb's pages ----------------------------------------------------------------
st, got = api('b', '/api/ha', {'action': 'rebuild_peer'})
ok('"Rebuild nodea from nodeb" asked', st == 200 and (got.get('rebuild') or {}).get('state') == 'asked', (st, got))
fin = wait('rebuilt', lambda: (lambda j: j if j and j.get('state') in ('done', 'failed', 'refused') else None)(
    api('b', '/api/ha')[1].get('peer_rebuild')), 240)
ok('nodea rebuilt itself from nodeb', fin and fin.get('state') == 'done', fin)
ok('both directions go again', wait('healthy', lambda: api('a', '/api/ha')[1].get('replication', {}).get('healthy')
                                    and api('b', '/api/ha')[1].get('replication', {}).get('healthy')
                                    and not api('b', '/api/ha')[1]['replication'].get('broken'), 180))
H.login('a')
rc, out = cli('a', '--ha-compare')
ok('--ha-compare: the same rows', 'both nodes hold the same rows' in out, out[-800:])
ok('the broken state cleared with an event on nodeb', events('b', 'goes again') - BASE['goes'] >= 1)
done()
