"""1.0.360: a node of the HA sandbox put back to a snapshot - for real.

Node B (PostgreSQL cluster `second`, 5433) is snapshotted while both nodes run: its daemon and its
whole PostgreSQL stopped (SIGSTOP) for one instant, the data directory and the node's folder
copied, both let go (SIGCONT) - what a VM snapshot holds. Both nodes go on (tokens made on B
after it). Then B is switched off hard (SIGKILL, PostgreSQL stopped -m immediate), its disk put
back from the snapshot, and it starts again - what a revert or a restore from Veeam does.

Checked: both nodes find it (events, heartbeat rows, otp --ha-status), the data really are apart
(otp --ha-compare), the rebuild (otp --ha-resync) mends it and the finding is over on both; and
what must never be taken for a snapshot: a restart of the daemon, a restart of PostgreSQL,
replication paused and resumed, a copy put back with otp --restore.

Run as root: python3 t_ha_snap.py VERSION   (builds a new sandbox; stops it at the end)"""
import json, os, re, shutil, signal, subprocess, sys, time

VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.360'
H = '/home/claude/work/hasb'
O = '/home/claude/build/out/otp-%s' % VER
PGDATA_B = '/var/lib/postgresql/16/second'
WORK = '/home/claude/work/snap360'
R = []
T0 = time.time()


def ok(w, c, more=''):
    R.append(bool(c))
    print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:500]), flush=True)


def note(w):
    print('     ' + w, flush=True)


def sh(cmd, timeout=600, check=False):
    r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = r.stdout.decode('utf-8', 'replace')
    if check and r.returncode:
        raise SystemExit('failed: %s\n%s' % (cmd, out[-2000:]))
    return out


def env(n):
    """The environment of node n, as env.sh makes it."""
    out = sh('bash -c ". %s/env.sh %s; env"' % (H, n))
    e = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            e[k] = v
    return e


def cli(n, args, timeout=600):
    r = subprocess.run([sys.executable, '-I', O + '/otp.py', '--no-color'] + args, env=env(n),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    return r.stdout.decode('utf-8', 'replace')


SB = None
DBNAME = None


def psql(port, sql):
    return sh("runuser -u postgres -- psql -p %d -d %s -XAtq -c %s" % (port, DBNAME, shquote(sql))).strip()


def shquote(s):
    return "'" + s.replace("'", "'\\''") + "'"


def beat_row(port, node):
    v = psql(port, "SELECT v FROM meta WHERE k = 'node:%s'" % node)
    try:
        return json.loads(v)
    except ValueError:
        return {}


def events(port, since, like):
    return psql(port, "SELECT count(*) FROM events WHERE ts >= %d AND words LIKE '%s'" % (int(since), like))


def daemon_pid(n):
    conf = '%s/%s/config.json' % (SB, n)
    for p in sh('pgrep -f "otp.py --daemon"').split():
        try:
            e = open('/proc/%s/environ' % p, 'rb').read().split(b'\0')
        except OSError:
            continue
        if ('OTP_CONFIG=' + conf).encode() in e:
            return int(p)
    return None


def pg_pids(datadir):
    try:
        top = int(open(datadir + '/postmaster.pid').readline().strip())
    except (OSError, ValueError):
        return []
    kids = [int(x) for x in sh('ps --ppid %d -o pid=' % top).split()]
    return [top] + kids


def wait(what, fn, secs, step=3):
    end = time.time() + secs
    got = None
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(step)
    return got


def node_b_name():
    return 'nodeb'


def node_a_name():
    a = json.load(open('%s/a/config.json' % SB))
    return a.get('node_name') or ''


# ---- a new sandbox ------------------------------------------------------------------------------
SBN = '/tmp/hasb360-%s' % time.strftime('%H%M%S')
out = sh('cd %s && bash newsb.sh %s %s 2>&1 | tail -2' % (H, SBN, VER), timeout=900)
SB = open(H + '/current').read().strip()
ok('a new two-node sandbox made and joined', SB == SBN and 'made and joined' in out, out)
if SB != SBN:
    raise SystemExit(1)
helpers = subprocess.Popen(['setsid', 'bash', H + '/helpers.sh', VER], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
sh('bash %s/start.sh a %s >/dev/null 2>&1; bash %s/start.sh b %s >/dev/null 2>&1' % (H, VER, H, VER))
DBNAME = json.load(open('%s/a/config.json' % SB)).get('db_name')
A, B = node_a_name() or 'nodea', node_b_name()
cfg_a = json.load(open('%s/a/config.json' % SB))
A = cfg_a.get('node_name') or sh('hostname').strip()
note('sandbox %s, database %s, nodes %s (5432) and %s (5433)' % (SB, DBNAME, A, B))

try:
    # ---- both beating with chains ---------------------------------------------------------------
    def chains():
        ra, rb = beat_row(5432, A), beat_row(5433, B)
        ra2, rb2 = beat_row(5433, A), beat_row(5432, B)
        return ra.get('tl') and rb.get('tl') and (rb2.get('seen') or {}).get(A) and \
            (ra2.get('seen') or {}).get(B) and (ra, rb)
    got = wait('chains', chains, 120)
    ok('both nodes write a chain into their heartbeat, and each has seen the other\'s', bool(got),
       (beat_row(5432, A).get('tl'), beat_row(5433, B).get('tl')))
    T_START = time.time()

    def no_verdict(port_a=5432, port_b=5433):
        ra, rb = beat_row(port_a, A), beat_row(port_b, B)
        return not ra.get('revert') and not rb.get('revert') and not (ra.get('fork') or {}) and \
            not (rb.get('fork') or {})

    # ---- never a snapshot: restarts, pauses ----------------------------------------------------
    sh('bash %s/start.sh b %s >/dev/null 2>&1' % (H, VER))
    time.sleep(50)
    ok('a restart of B\'s daemon: no finding', no_verdict())
    sh('pg_ctlcluster 16 second restart')
    time.sleep(60)
    ok('a restart of B\'s PostgreSQL: no finding', no_verdict())
    note(cli('a', ['--ha-pause', 'both']).strip().splitlines()[-1:][0] if True else '')
    time.sleep(50)
    note(cli('a', ['--ha-resume']).strip().splitlines()[-1:][0] if True else '')
    time.sleep(60)
    ok('replication paused for 50 s and resumed: no finding', no_verdict())
    ok('no event of a node put back so far', events(5432, T_START, '%put back to an older copy%') == '0'
       and events(5433, T_START, '%put back to an older copy%') == '0'
       and events(5432, T_START, '%went back to an older copy%') == '0')

    # ---- the snapshot of B, taken while it runs --------------------------------------------------
    if os.path.isdir(WORK):
        shutil.rmtree(WORK)
    os.makedirs(WORK)
    pid_b = daemon_pid('b')
    pgs = pg_pids(PGDATA_B)
    ok('B\'s daemon and its PostgreSQL found', pid_b and len(pgs) > 1, (pid_b, pgs))
    froze = [pid_b] + pgs
    for p in froze:
        os.kill(p, signal.SIGSTOP)
    t_snap = time.time()
    try:
        sh('cp -a %s %s/pgdata' % (PGDATA_B, WORK), check=True)
        sh('cp -a %s/b %s/nodeb' % (SB, WORK), check=True)
    finally:
        for p in froze:
            try:
                os.kill(p, signal.SIGCONT)
            except ProcessLookupError:
                pass
    s_at_snap = (beat_row(5433, B).get('tl') or {}).get('s')
    note('snapshot taken in %.1f s with everything of B stopped; B\'s chain at %s' % (time.time() - t_snap, s_at_snap))

    # ---- life goes on after the snapshot ---------------------------------------------------------
    made = []
    for i in range(3):
        n = 'after-snap-%d@snap.test' % i
        out = cli('b', ['--enroll', n, '--no-qr'])
        made.append(n)
    time.sleep(100)
    have_a = psql(5432, "SELECT count(*) FROM tokens WHERE name LIKE 'after-snap-%'")
    ok('tokens made on B after the snapshot reached A', have_a == '3', have_a)
    ok('still no finding before the revert', no_verdict())

    # ---- B switched off hard and put back to the snapshot ---------------------------------------
    pid_b = daemon_pid('b')
    if pid_b:
        os.kill(pid_b, signal.SIGKILL)
    sh('pg_ctlcluster 16 second stop -m immediate')
    t_off = time.time()
    shutil.rmtree(PGDATA_B)
    sh('cp -a %s/pgdata %s' % (WORK, PGDATA_B), check=True)
    shutil.rmtree('%s/b' % SB)
    sh('cp -a %s/nodeb %s/b' % (WORK, SB), check=True)
    logp = '/var/log/postgresql/postgresql-16-second.log'
    before = os.path.getsize(logp) if os.path.exists(logp) else 0
    sh('pg_ctlcluster 16 second start 2>&1')
    with open(logp, errors='replace') as f:
        f.seek(before); since = f.read()
    up = 'online' in sh('pg_lsclusters 16 second 2>&1')
    ok('B\'s PostgreSQL starts from the snapshot (crash recovery by itself)',
       up and ('not properly shut down' in since or 'redo done' in since or 'ready to accept' in since),
       (up, since[-600:]))
    sh('bash %s/start.sh b %s reboot >/dev/null 2>&1' % (H, VER))
    t_back = time.time()
    have_b = psql(5433, "SELECT count(*) FROM tokens WHERE name LIKE 'after-snap-%'")
    ok('B is back as it was at the snapshot: the tokens made after it are not on B', have_b == '0', have_b)

    # ---- found, on both nodes --------------------------------------------------------------------
    def b_knows():
        rb = beat_row(5433, B)
        rv = rb.get('revert') or {}
        return rv.get('g') and rv.get('g') == (rb.get('tl') or {}).get('g') and rv
    got_b = wait('B knows', b_knows, 240, 5)
    took_b = time.time() - t_back
    ok('B finds it was put back (its heartbeat says so)', bool(got_b), beat_row(5433, B))
    note('B knew %.0f s after it started again: %s' % (took_b, json.dumps(got_b)[:300]))
    ok('B knew within 3 minutes of starting again', bool(got_b) and took_b < 180, took_b)
    ok('B: how much is missing, at least, is more than nothing', bool(got_b) and got_b.get('seen_s', 0) > got_b.get('here_s', 10 ** 9))

    def a_knows():
        ra = beat_row(5432, A)
        return (ra.get('fork') or {}).get(B)
    got_a = wait('A knows', a_knows, 240, 5)
    ok('A finds that B went back (its heartbeat says so)', bool(got_a), beat_row(5432, A).get('fork'))
    ok('an event of level error on B: put back', wait('ev', lambda: events(5433, t_back - 5, '%was put back to an older copy of its disk%') != '0', 60))
    ok('an event of level error on A: B went back', wait('ev', lambda: events(5432, t_back - 5, '%went back to an older copy of its disk%') != '0', 60))
    st = cli('a', ['--ha-status'])
    ok('otp --ha-status on A says B was put back', re.search(r'%s was put back to an older copy' % re.escape(B), st), st[-800:])
    st = cli('b', ['--ha-status'])
    ok('otp --ha-status on B says it too', re.search(r'%s was put back to an older copy' % re.escape(B), st), st[-800:])
    cmp_out = cli('a', ['--ha-compare'], timeout=300)
    ok('otp --ha-compare: the data really are apart (DIFFERENT)', 'DIFFERENT' in cmp_out, cmp_out[-600:])
    ok('RADIUS was never stopped (warn mode): B\'s daemon runs', daemon_pid('b') is not None)

    # ---- the way out: rebuild B from A ----------------------------------------------------------
    t_rb = time.time()
    out = cli('b', ['--maintenance', 'on', '--why', 'rebuild after a snapshot'])
    out = cli('b', ['--ha-resync', '--yes'], timeout=1800)
    ok('otp --ha-resync on B went through', 'rebuilt' in out.lower() or 'copied' in out.lower() or 'done' in out.lower(), out[-800:])
    cli('b', ['--maintenance', 'off'])
    sh('bash %s/start.sh b %s >/dev/null 2>&1' % (H, VER))

    def clean():
        rb, ra = beat_row(5433, B), beat_row(5432, A)
        rvb = rb.get('revert') or {}
        b_ok = not rvb or rvb.get('g') != (rb.get('tl') or {}).get('g')
        fa = (ra.get('fork') or {}).get(B)
        a_ok = not fa or fa.get('g') != (beat_row(5432, B).get('tl') or {}).get('g')
        return b_ok and a_ok and (ra, rb)
    got = wait('clean', clean, 240, 5)
    ok('after the rebuild: the finding is over on both nodes', bool(got),
       (beat_row(5433, B).get('revert'), beat_row(5432, A).get('fork')))
    time.sleep(30)
    have_b = psql(5433, "SELECT count(*) FROM tokens WHERE name LIKE 'after-snap-%'")
    ok('after the rebuild: B has the tokens made after the snapshot again', have_b == '3', have_b)
    cmp_out = cli('a', ['--ha-compare'], timeout=300)
    same = 'DIFFERENT' not in re.sub(r'(?m)^.*\b(radius_log|otp_log|events)\b.*$', '', cmp_out)
    ok('after the rebuild: otp --ha-compare the same (but the ever-growing logs)', same, cmp_out[-800:])
    st = cli('a', ['--ha-status'])
    ok('after the rebuild: otp --ha-status says nothing of a snapshot', 'put back to an older copy' not in st, st[-600:])

    # ---- a copy put back on purpose is no snapshot ----------------------------------------------
    t_cp = time.time()
    out = cli('a', ['--backup'])
    m = re.search(r'(/\S+otp-\S+\.json\.gz)', out)
    ok('a copy made on A', bool(m), out[-400:])
    if m:
        time.sleep(20)
        out = cli('a', ['--restore', m.group(1), '--yes'], timeout=900)
        note('restore: ' + out.strip().splitlines()[-1][:200] if out.strip() else 'restore: (nothing said)')
        time.sleep(150)
        ok('a copy put back with otp --restore: not taken for a snapshot (on either node)',
           no_verdict() and events(5432, t_cp, '%put back to an older copy%') == '0'
           and events(5432, t_cp, '%went back to an older copy%') == '0'
           and events(5433, t_cp, '%went back to an older copy%') == '0',
           (beat_row(5432, A).get('fork'), beat_row(5433, B).get('fork'), beat_row(5432, A).get('revert')))
    tb = sh('grep -h Traceback %s/a/daemon.out %s/b/daemon.out | head -3' % (SB, SB)).strip()
    ok('no traceback in either daemon\'s output', not tb, tb)
finally:
    # ---- the sandbox stopped, as hapv.sh does ------------------------------------------------------
    try:
        os.killpg(helpers.pid, signal.SIGTERM)
    except Exception:
        pass
    for n in ('a', 'b'):
        p = daemon_pid(n)
        if p:
            try:
                os.kill(p, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for p in sh('pgrep -f "mailsink.py 2526 "').split():
        try:
            os.kill(int(p), signal.SIGTERM)
        except (ProcessLookupError, ValueError):
            pass
    for p in sh('pgrep -f "keepalived .*%s/"' % SB).split():
        try:
            os.kill(int(p), signal.SIGTERM)
        except (ProcessLookupError, ValueError):
            pass
    shutil.rmtree(WORK, ignore_errors=True)
    note('ran %.0f s' % (time.time() - T0))

print('ALL %d / %d' % (sum(R), len(R)))
