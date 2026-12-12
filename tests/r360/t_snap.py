"""t_snap.py [VERSION] - is otp consistent after a restore from a crash-consistent VM snapshot?

Run as root in the build container:  python3 t_snap.py 1.0.360     (default 1.0.359)

An agentless backup (Veeam on VMware / Hyper-V, no quiescing) captures every disk of the VM at one
instant while the services keep running. Restoring it is, to the services, a power cut at that
instant. This test makes that instant for each database engine otp supports - SQLite, PostgreSQL,
MariaDB - and checks that what comes back up is consistent and is exactly the snapshot moment.

Per engine (one child process each, all of its own, in a temp dir):
  - its own database server (PostgreSQL 16 initdb'd here / MariaDB from mariadb-install-db here,
    on a free port, unix socket in the temp dir; SQLite: otp.db in the state dir),
  - an otp daemon (RADIUS on 127.0.0.1, free ports),
  - a RADIUS load (right TOTP codes on 40 tokens, wrong codes on others, continuously) and an
    "administrator" process enrolling a token every 0.2 s through otp's own Storage API,
  - 3 cycles, each at a random moment:
      SIGSTOP every process that writes (the DB server and all its children, the daemon, the
      administrator) -> copy the otp state dir and the DB data dir (cp -a) -> SIGCONT;
      20 s more load and changes (tokens enrolled, a recovery code used, a token deleted);
      SIGKILL everything (the VM is gone); put the copies back, empty /run (a reboot);
      start the DB server (crash recovery by itself), start the daemon; check.

Note: stopping every writer and copying their files equals a power cut at that instant, except
that what sat in the OS page cache unflushed is captured too - a block-level snapshot of a VM
captures the guest's page cache only as far as it reached the virtual disk. A torn write of a
database page (which fsync-correct engines must survive with their own means: PG full_page_writes,
InnoDB doublewrite, SQLite WAL checksums) is not made here.

Every process is stopped by its exact PID; nothing of the system's own PostgreSQL clusters,
the MariaDB service, the installed otp or other tests is touched.
"""
import base64
import hashlib
import hmac
import json
import os
import random
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time

ARGS = [a for a in sys.argv[1:]]
VER = ARGS[0] if ARGS and re.match(r'^\d+\.\d+\.\d+$', ARGS[0]) else '1.0.359'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
PGBIN = '/usr/lib/postgresql/16/bin'
ENGINES = ('sqlite', 'postgres', 'mariadb')
CYCLES = int(os.environ.get('SNAP_CYCLES') or 3)
POST_S = 20                     # load after the snapshot, before the VM "dies"
R = []
T0 = time.time()


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok   ' if cond else 'FAIL ') + what + ('' if cond else '   <-- %s' % str(more)[:900]),
          flush=True)
    return bool(cond)


def note(w):
    print('     ' + w, flush=True)


def section(w):
    print('\n== %s ==  (+%.0f s)' % (w, time.time() - T0), flush=True)


def free_port(kind=socket.SOCK_DGRAM):
    s = socket.socket(socket.AF_INET, kind)
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def free_both():
    """A port free on UDP and TCP."""
    while True:
        p = free_port(socket.SOCK_STREAM)
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(('127.0.0.1', p))
            s.close()
            return p
        except OSError:
            continue


# ================================================================================================
# the administrator: enrolls a token every 0.2 s through otp's Storage API, writes each name to a
# file only once enroll() has returned (= committed). Run as:  t_snap.py VER --writer FILE PREFIX
# ================================================================================================
if '--writer' in ARGS:
    i = ARGS.index('--writer')
    out_file, prefix = ARGS[i + 1], ARGS[i + 2]
    sys.path.insert(0, V)
    sys.argv = ['x']
    import otp  # noqa: E402
    otp.load_config(saved=None)
    st = otp.Storage(otp.open_db())
    tk = otp.Tokens(st)
    fd = os.open(out_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    n = 0
    while True:
        n += 1
        name = '%s%04d@snap.test' % (prefix, n)
        try:
            os.write(fd, ('TRY %s\n' % name).encode())
            tk.enroll(name, 'snapwriter')
            os.write(fd, ('OK %s\n' % name).encode())
        except Exception as e:                      # noqa: BLE001
            os.write(fd, ('ERR %s %s\n' % (name, str(e).replace('\n', ' ')[:300])).encode())
            time.sleep(0.5)
        time.sleep(0.2)


# ================================================================================================
# RADIUS on the wire (as in r264/t_ftd_uag.py)
# ================================================================================================
ACCESS_REQUEST, ACCESS_ACCEPT, ACCESS_REJECT, STATUS_SERVER = 1, 2, 3, 12


def A(t, v):
    v = v.encode('utf-8') if isinstance(v, str) else bytes(v)
    return bytes([t, len(v) + 2]) + v


def pap_hide(password, secret, ra):
    pw = password.encode('utf-8')
    pw += b'\x00' * ((16 - len(pw) % 16) % 16 or (16 if not pw else 0))
    out, last = b'', ra
    for i in range(0, len(pw), 16):
        b = bytes(x ^ y for x, y in zip(pw[i:i + 16], hashlib.md5(secret + last).digest()))
        out += b
        last = b
    return out


class Req(object):
    def __init__(self, code, ident, attrs, secret, password=None):
        self.code, self.ident, self.secret = code, ident, secret
        ra = os.urandom(16)
        body = b''.join(attrs)
        if password is not None:
            body += A(2, pap_hide(password, secret, ra))
        body += bytes([80, 18]) + b'\x00' * 16
        head = struct.pack('>BBH', code, ident, 20 + len(body))
        mac = hmac.new(secret, head + ra + body, hashlib.md5).digest()
        body = body[:-16] + mac
        self.ra, self.data = ra, head + ra + body


class Reply(object):
    def __init__(self, data, req):
        self.code, self.ident, ln = struct.unpack('>BBH', data[:4])
        want = hashlib.md5(data[:4] + req.ra + data[20:ln] + req.secret).digest()
        self.valid = hmac.compare_digest(want, data[4:20]) and self.ident == req.ident

    def __repr__(self):
        return '<code %d id %d valid %s>' % (self.code, self.ident, self.valid)


class Nas(object):
    def __init__(self, secret, src='127.0.0.1'):
        self.secret = secret
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((src, 0))
        self.ident = random.randrange(256)
        self.lock = threading.Lock()

    def ask(self, code, attrs, password, port, timeout=3.0):
        with self.lock:
            self.ident = (self.ident + 1) % 256
            req = Req(code, self.ident, attrs, self.secret, password)
            self.sock.sendto(req.data, ('127.0.0.1', port))
            end = time.time() + timeout
            while time.time() < end:
                self.sock.settimeout(max(0.01, end - time.time()))
                try:
                    data, _ = self.sock.recvfrom(4096)
                except socket.timeout:
                    break
                except OSError:
                    return None
                rep = Reply(data, req)
                if rep.ident == req.ident and rep.valid:
                    return rep
            return None

    def login(self, user, code, port, timeout=3.0):
        return self.ask(ACCESS_REQUEST, [A(1, user), A(4, socket.inet_aton('10.20.0.5'))], code,
                        port, timeout)

    def status(self, port, timeout=1.0):
        return self.ask(STATUS_SERVER, [], None, port, timeout)


def totp(secret_b32, step, digits=6):
    key = base64.b32decode(secret_b32 + '=' * (-len(secret_b32) % 8), casefold=True)
    h = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    o = h[-1] & 15
    return '%0*d' % (digits, (struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 10 ** digits)


class Tok(object):
    """A token of the app; every step used once (otp's last_step), within otp's window of 1."""

    def __init__(self, name, secret, scratch):
        self.name, self.secret, self.scratch, self.last = name, secret, list(scratch), 0

    def step_now(self):
        """The next step otp would take now, or None (all used up until the next step)."""
        t = time.time()
        now = int(t // 30)
        s = max(self.last + 1, now - 1 if t % 30 < 25 else now)
        return s if s <= now + 1 else None

    def wrong(self):
        now = int(time.time() // 30)
        right = {totp(self.secret, s) for s in range(now - 2, now + 3)}
        while True:
            c = '%06d' % random.randrange(10 ** 6)
            if c not in right:
                return c


# ================================================================================================
# processes
# ================================================================================================
def ppid_of(pid):
    try:
        with open('/proc/%d/stat' % pid) as f:
            s = f.read()
        return int(s[s.rindex(')') + 2:].split()[1]), s[s.rindex(')') + 2]
    except (OSError, ValueError, IndexError):
        return None, None


def children(pid):
    out = []
    for d in os.listdir('/proc'):
        if d.isdigit():
            pp, _ = ppid_of(int(d))
            if pp == pid:
                out.append(int(d))
    return out


def tree(pid):
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        for c in children(p):
            if c not in out:
                out.append(c)
                todo.append(c)
    return out


def proc_state(pid):
    return ppid_of(pid)[1]


def alive(pid):
    st_ = proc_state(pid)
    return st_ is not None and st_ != 'Z'


def run(cmd, user=None, input_=None, env=None, timeout=120):
    kw = {}
    if user:
        kw.update(user=user, group=user, extra_groups=[])
    p = subprocess.run(cmd, input=input_.encode() if isinstance(input_, str) else input_,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd='/',
                       timeout=timeout, **kw)
    return p.returncode, p.stdout.decode('utf-8', 'replace')


def tail(path, n=40):
    try:
        with open(path, errors='replace') as f:
            return ''.join(f.readlines()[-n:])
    except OSError as e:
        return '(%s)' % e


# ================================================================================================
# orchestrator: one child per engine, the results added up
# ================================================================================================
if '--engine' not in ARGS:
    if os.geteuid() != 0:
        raise SystemExit('run as root')
    ROOT = tempfile.mkdtemp(prefix='otp-snap-')
    os.chmod(ROOT, 0o711)
    # A copy of the app in the temp dir: the build replaces its out/ folder as it goes (only the
    # newest version stays unpacked) - from the release's .tar.gz when the folder is gone.
    SRC = ROOT + '/otp-src'
    os.makedirs(SRC)
    tgz = '/home/claude/build/out/otp-%s.tar.gz' % VER
    if os.path.isfile(V + '/otp.py'):
        shutil.copy2(V + '/otp.py', SRC + '/otp.py')
    elif not os.environ.get('OTP_DIR') and os.path.isfile(tgz):
        import tarfile
        with tarfile.open(tgz) as tf:
            m = tf.getmember('otp-%s/otp.py' % VER)
            m.name = 'otp.py'
            tf.extract(m, SRC, filter='data')
        print('(%s is not unpacked: otp.py taken from %s)' % (V, tgz), flush=True)
    else:
        shutil.rmtree(ROOT)
        raise SystemExit('no %s/otp.py (nor %s)' % (V, tgz))
    env = dict(os.environ, SNAP_ROOT=ROOT, OTP_DIR=SRC)
    try:
        import pymysql  # noqa: F401
    except ImportError:
        # MariaDB needs PyMySQL, which this python lacks: put into the temp dir, not the system.
        lib = ROOT + '/pylib'
        rc, out = run([sys.executable, '-m', 'pip', 'install', '-q', '--disable-pip-version-check',
                       '--target', lib, 'PyMySQL'], timeout=180)
        print('(PyMySQL is not installed for %s: pip --target %s -> %s)'
              % (sys.executable, lib, 'ok' if rc == 0 else out[-500:]), flush=True)
        env['PYTHONPATH'] = lib + ((':' + env['PYTHONPATH']) if env.get('PYTHONPATH') else '')
    print('otp %s, %s (run from a copy); %d snapshot/restore cycles per engine'
          % (VER, V + '/otp.py', CYCLES),
          flush=True)
    a = b = 0
    per = []
    only = [e for e in ARGS if e in ENGINES] or list(ENGINES)
    for eng in only:
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), VER, '--engine', eng],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        got = None
        try:
            for line in p.stdout:
                line = line.decode('utf-8', 'replace')
                m = re.match(r'^RESULT (\d+) (\d+)$', line.strip())
                if m:
                    got = (int(m.group(1)), int(m.group(2)))
                    continue
                sys.stdout.write(line)
                sys.stdout.flush()
            p.wait()
        except KeyboardInterrupt:
            p.send_signal(signal.SIGTERM)
            p.wait(60)
            raise
        if got is None:
            got = (0, 1)
            print('FAIL %s: the engine run ended without its result (exit %s)' % (eng, p.returncode))
        per.append('%s %d/%d' % (eng, got[0], got[1]))
        a, b = a + got[0], b + got[1]
    shutil.rmtree(ROOT, ignore_errors=True)
    print('\n' + ', '.join(per))
    print('ALL %d / %d  (%.0f s)' % (a, b, time.time() - T0))
    sys.exit(0 if a == b else 1)


# ================================================================================================
# one engine
# ================================================================================================
ENGINE = ARGS[ARGS.index('--engine') + 1]
assert ENGINE in ENGINES
ROOT = os.environ.get('SNAP_ROOT') or tempfile.mkdtemp(prefix='otp-snap-')
TMP = os.path.join(ROOT, ENGINE)
os.makedirs(TMP)
os.chmod(TMP, 0o711)
STATE, RUN, LOGS, OUT, SNAP = (TMP + x for x in ('/state', '/run', '/logs', '/out', '/snap'))
for d in (STATE, RUN, LOGS, OUT):
    os.makedirs(d)
if os.environ.get('PYTHONPATH'):
    for pth in reversed(os.environ['PYTHONPATH'].split(':')):
        sys.path.insert(0, pth)

PW = secrets.token_urlsafe(18)          # the otp database account's (never printed)
PROCS = {}                              # name -> Popen (our direct children)
DBSRV = {'pid': None}
DEAD = threading.Event()


def kill_tree(root, sig):
    """`root` first (so it forks no more), then every descendant, until there are none new."""
    done = set()
    if root and alive(root):
        try:
            os.kill(root, sig)
        except OSError:
            pass
        done.add(root)
    for _ in range(5):
        new = [p for p in tree(root) if p not in done] if root else []
        if not new:
            break
        for p in new:
            try:
                os.kill(p, sig)
            except OSError:
                pass
            done.add(p)
    return sorted(done)


def kill_hard(root):
    """SIGKILL a whole tree at once: stopped first (so none forks or is reparented away unseen),
    then every one of them killed - a PG backend does not outlive the "VM" by noticing late."""
    pids = kill_tree(root, signal.SIGSTOP)
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    return pids


def cleanup():
    for name, p in list(PROCS.items()):
        try:
            if p.poll() is None:
                for q_ in [p.pid] + tree(p.pid):
                    try:
                        os.kill(q_, signal.SIGCONT)
                    except OSError:
                        pass
                p.terminate()
        except OSError:
            pass
    for name, p in list(PROCS.items()):
        try:
            p.wait(30)
        except subprocess.TimeoutExpired:
            kill_tree(p.pid, signal.SIGKILL)
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                pass
    # PG children are the postmaster's: gone with it; any left are killed by their PIDs
    for pid in list(LEFT):
        if alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    if os.environ.get('KEEP'):
        print('kept %s' % TMP)
    else:
        shutil.rmtree(TMP, ignore_errors=True)


LEFT = set()


def on_signal(sig, frame):
    raise SystemExit(130)


signal.signal(signal.SIGTERM, on_signal)
signal.signal(signal.SIGINT, on_signal)


# ---- the database servers -----------------------------------------------------------------------
class Sqlite(object):
    name = 'SQLite'
    datadir = None

    def setup(self):
        return {'db_engine': 'sqlite'}

    def start(self, n):
        return True

    def pids(self):
        return []

    def recovered(self, n):
        return None

    def connect(self):
        c = sqlite3.connect('file:%s/otp.db?mode=ro' % STATE, uri=True, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def q(self, sql, args=()):
        last = None
        for _ in range(30):
            try:
                c = self.connect()
                try:
                    return [dict(x) for x in c.execute(sql, args).fetchall()]
                finally:
                    c.close()
            except sqlite3.OperationalError as e:
                last = e
                time.sleep(0.1)
        raise last

    def integrity(self):
        c = sqlite3.connect('file:%s/otp.db?mode=ro' % STATE, uri=True, timeout=30)
        try:
            ic = [r[0] for r in c.execute('PRAGMA integrity_check').fetchall()]
            fk = c.execute('PRAGMA foreign_key_check').fetchall()
        finally:
            c.close()
        return ic == ['ok'] and not fk, 'integrity_check %s, foreign_key_check %d rows' % (ic[:5], len(fk))

    def stop(self):
        pass


class Postgres(object):
    name = 'PostgreSQL'

    def __init__(self):
        self.base = TMP + '/pg'
        self.datadir = self.base + '/data'
        self.sock = self.base + '/sock'
        self.port = free_port(socket.SOCK_STREAM)
        self.log = None

    def psql(self, sql, db='postgres'):
        return run([PGBIN + '/psql', '-X', '-q', '-A', '-t', '-v', 'ON_ERROR_STOP=1', '-h', self.sock,
                    '-p', str(self.port), '-U', 'postgres', '-d', db, '-f', '-'], user='postgres',
                   input_=sql)

    def setup(self):
        os.makedirs(self.sock)
        shutil.chown(self.base, 'postgres', 'postgres')
        shutil.chown(self.sock, 'postgres', 'postgres')
        os.chmod(self.base, 0o700)
        rc, out = run([PGBIN + '/initdb', '-D', self.datadir, '-U', 'postgres', '-E', 'UTF8',
                       '--locale=C', '--auth-local=peer', '--auth-host=scram-sha-256'],
                      user='postgres', timeout=180)
        if rc:
            raise SystemExit('initdb: %s' % out[-2000:])
        if not self.start(0):
            raise SystemExit('PostgreSQL did not start: %s' % tail(self.log))
        rc, out = self.psql("CREATE ROLE otp LOGIN PASSWORD '%s';\nCREATE DATABASE otp OWNER otp;\n"
                            % PW)
        if rc:
            raise SystemExit('PostgreSQL: the role/database: %s' % out[-800:])
        rc, out = self.psql('SHOW fsync; SHOW synchronous_commit; SHOW full_page_writes;')
        note('PostgreSQL 16 in %s, port %d; fsync / synchronous_commit / full_page_writes: %s'
             % (self.datadir, self.port, ' / '.join(out.split())))
        return {'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': self.port,
                'db_name': 'otp', 'db_user': 'otp', 'db_password': PW}

    def start(self, n):
        self.log = OUT + '/pg-%d.log' % n
        p = subprocess.Popen([PGBIN + '/postgres', '-D', self.datadir, '-p', str(self.port),
                              '-k', self.sock, '-c', 'listen_addresses=127.0.0.1'],
                             stdout=open(self.log, 'w'), stderr=subprocess.STDOUT, cwd='/',
                             user='postgres', group='postgres', extra_groups=[],
                             start_new_session=True)
        PROCS['postgres'] = p
        DBSRV['pid'] = p.pid
        end = time.time() + 90
        while time.time() < end:
            if p.poll() is not None:
                return False
            rc, _ = run([PGBIN + '/pg_isready', '-q', '-h', self.sock, '-p', str(self.port)])
            if rc == 0:
                return True
            time.sleep(0.2)
        return False

    def pids(self):
        pid = DBSRV['pid']
        out = [pid] + tree(pid)
        LEFT.update(out)
        return out

    def recovered(self, n):
        t = tail(OUT + '/pg-%d.log' % n, 200)
        lines = [ln for ln in t.splitlines() if re.search(
            r'not properly shut down|automatic recovery|redo starts|redo done|interrupted', ln)]
        return lines

    def connect(self):
        import psycopg2
        import psycopg2.extras
        c = psycopg2.connect(host='127.0.0.1', port=self.port, user='otp', password=PW,
                             dbname='otp', connect_timeout=5)
        c.autocommit = True
        return c

    def q(self, sql, args=()):
        import psycopg2.extras
        c = self.connect()
        try:
            with c.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql.replace('?', '%s'), args)
                return [dict(x) for x in cur.fetchall()]
        finally:
            c.close()

    def integrity(self):
        rc, out = run([PGBIN + '/pg_amcheck', '-h', self.sock, '-p', str(self.port), '-U', 'postgres',
                       '-d', 'otp', '--install-missing', '--heapallindexed', '--parent-check'],
                      user='postgres', timeout=300)
        counts = []
        for t in self.q("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"):
            counts.append('%s=%d' % (t['tablename'], self.q('SELECT count(*) AS n FROM "%s"'
                                                             % t['tablename'])[0]['n']))
        return rc == 0, 'pg_amcheck (heap + all btree indexes, heapallindexed) exit %d %s; counted ' \
            '%d tables' % (rc, out.strip()[-600:], len(counts))

    def stop(self):
        pid = DBSRV['pid']
        if pid and alive(pid):
            os.kill(pid, signal.SIGINT)     # fast shutdown


class Mariadb(object):
    name = 'MariaDB'

    def __init__(self):
        self.base = TMP + '/my'
        self.datadir = self.base + '/data'
        self.sock = self.base + '/sock'
        self.port = free_port(socket.SOCK_STREAM)

    def client(self, sql, db=''):
        return run(['/usr/bin/mariadb', '--no-defaults', '--socket=' + self.sock, '-u', 'root',
                    '-N', '-B'] + ([db] if db else []), input_=sql)

    def setup(self):
        os.makedirs(self.base)
        shutil.chown(self.base, 'mysql', 'mysql')
        os.chmod(self.base, 0o700)
        rc, out = run(['/usr/bin/mariadb-install-db', '--no-defaults', '--datadir=' + self.datadir,
                       '--user=mysql', '--auth-root-authentication-method=socket',
                       '--skip-test-db', '--basedir=/usr'], timeout=300)
        if rc:
            raise SystemExit('mariadb-install-db: %s' % out[-2000:])
        if not self.start(0):
            raise SystemExit('MariaDB did not start: %s' % tail(self.base + '/err-0.log'))
        rc, out = self.client(
            "CREATE DATABASE otp CHARACTER SET utf8mb4;\n"
            "CREATE USER 'otp'@'127.0.0.1' IDENTIFIED BY '%s';\n"
            "CREATE USER 'otp'@'localhost' IDENTIFIED BY '%s';\n"
            "GRANT ALL ON otp.* TO 'otp'@'127.0.0.1';\nGRANT ALL ON otp.* TO 'otp'@'localhost';\n"
            % (PW, PW))
        if rc:
            raise SystemExit('MariaDB: the account: %s' % out[-800:])
        rc, out = self.client("SELECT @@version, @@innodb_flush_log_at_trx_commit, "
                              "@@innodb_doublewrite, @@sync_binlog")
        note('MariaDB in %s, port %d; version, innodb_flush_log_at_trx_commit, doublewrite, '
             'sync_binlog: %s' % (self.datadir, self.port, out.strip()))
        return {'db_engine': 'mariadb', 'db_host': '127.0.0.1', 'db_port': self.port,
                'db_name': 'otp', 'db_user': 'otp', 'db_password': PW}

    def start(self, n):
        self.err = self.base + '/err-%d.log' % n
        p = subprocess.Popen(['/usr/sbin/mariadbd', '--no-defaults', '--datadir=' + self.datadir,
                              '--port=%d' % self.port, '--bind-address=127.0.0.1',
                              '--socket=' + self.sock, '--pid-file=' + self.base + '/mariadbd.pid',
                              '--log-error=' + self.err, '--skip-name-resolve'],
                             stdout=open(OUT + '/my-%d.out' % n, 'w'), stderr=subprocess.STDOUT,
                             cwd='/', user='mysql', group='mysql', extra_groups=[],
                             start_new_session=True)
        PROCS['mariadbd'] = p
        DBSRV['pid'] = p.pid
        end = time.time() + 120
        while time.time() < end:
            if p.poll() is not None:
                return False
            rc, _ = self.client('SELECT 1')
            if rc == 0:
                return True
            time.sleep(0.3)
        return False

    def pids(self):
        pid = DBSRV['pid']
        out = [pid] + tree(pid)
        LEFT.update(out)
        return out

    def recovered(self, n):
        t = tail(self.base + '/err-%d.log' % n, 300)
        return [ln for ln in t.splitlines() if re.search(
            r'crash recovery|Starting final batch to recover|log sequence number.*recover|'
            r'Rolled back|rollback|recovered', ln, re.I)]

    def connect(self):
        import pymysql
        import pymysql.cursors
        return pymysql.connect(host='127.0.0.1', port=self.port, user='otp', password=PW,
                               database='otp', autocommit=True, connect_timeout=5,
                               cursorclass=pymysql.cursors.DictCursor)

    def q(self, sql, args=()):
        c = self.connect()
        try:
            with c.cursor() as cur:
                cur.execute(sql.replace('?', '%s'), args)
                return [dict(x) for x in cur.fetchall()]
        finally:
            c.close()

    def integrity(self):
        tabs = [list(r.values())[0] for r in self.q('SHOW TABLES')]
        bad = []
        for t in tabs:
            rows_ = self.q('CHECK TABLE `%s` EXTENDED' % t)
            last = [r for r in rows_ if r.get('Msg_type') == 'status']
            if not last or last[-1].get('Msg_text') != 'OK':
                bad.append((t, rows_))
        return not bad and tabs, 'CHECK TABLE ... EXTENDED on %d tables; not OK: %s' % (len(tabs), bad[:3])

    def stop(self):
        pid = DBSRV['pid']
        if pid and alive(pid):
            os.kill(pid, signal.SIGTERM)


DBX = {'sqlite': Sqlite, 'postgres': Postgres, 'mariadb': Mariadb}[ENGINE]()

# ================================================================================================
section('%s: setting up' % DBX.name)
import atexit  # noqa: E402
atexit.register(cleanup)
DBCONF = DBX.setup()
AUTH, ACCT, API = free_both(), free_both(), free_both()
SECRET = secrets.token_urlsafe(16)
CONF = dict(DBCONF, radius_bind='127.0.0.1', radius_auth_port=AUTH, radius_acct_port=ACCT,
            api_port=API, node_name='snap', code_lang='en', mail_lang='en',
            rate_limit_tries=3, rate_limit_s=5, lockout_after=5, lockout_min=1)
CONF_FILE = TMP + '/config.json'
with open(os.open(CONF_FILE, os.O_WRONLY | os.O_CREAT, 0o600), 'w') as f:
    json.dump(CONF, f)
ENV = dict(os.environ, OTP_STATE=STATE, OTP_CONFIG=CONF_FILE, OTP_LOGDIR=LOGS, OTP_RUN=RUN,
           OTP_STAY_ROOT='1')
os.environ.update(ENV)
sys.path.insert(0, V)
_argv, sys.argv = sys.argv, ['x']
import otp  # noqa: E402
sys.argv = _argv
otp.load_config(saved=None)
st = otp.Storage(otp.open_db())
st.db.make_tables()
otp.sealing_key(make=True)
tk = otp.Tokens(st)
st.realm_save({'name': 'snap.test', 'suffix': 'snap.test', 'lookup': 'none', 'auth_mode': 'otp',
               'enabled': 1, 'methods': ['totp']})
st.client_save({'name': 'loc', 'address': '127.0.0.1', 'secret': SECRET, 'realm': 'snap.test'})


def enroll(name):
    g = tk.enroll(name, 'test')
    return Tok(name, g['secret'], g.get('scratch') or [])


LOAD = [enroll('load%02d@snap.test' % i) for i in range(40)]
WRONG = [enroll('wrong%d@snap.test' % i) for i in range(4)]
REPLAY = enroll('replay@snap.test')
ALLTOK = {t.name: t for t in LOAD + WRONG + [REPLAY]}
note('%d tokens enrolled; otp state %s' % (len(ALLTOK), STATE))
nas = Nas(SECRET.encode())

DAEMON = {'p': None, 'n': 0}


def start_daemon(n):
    out = OUT + '/daemon-%d.out' % n
    p = subprocess.Popen([sys.executable, V + '/otp.py', '--daemon'], env=ENV, cwd=TMP,
                         stdout=open(out, 'w'), stderr=subprocess.STDOUT, start_new_session=True)
    PROCS['daemon'] = p
    DAEMON['p'], DAEMON['n'] = p, n
    end = time.time() + 90
    while time.time() < end:
        if p.poll() is not None:
            return None
        r = nas.status(AUTH, timeout=0.5)
        if r is not None:
            return r
    return None


WRITER = {'p': None, 'file': None}


def start_writer(prefix):
    f = OUT + '/writer-%s.txt' % prefix
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), VER, '--writer', f, prefix],
                         env=ENV, cwd=TMP, stdout=open(OUT + '/writer-%s.out' % prefix, 'w'),
                         stderr=subprocess.STDOUT, start_new_session=True)
    PROCS['writer'] = p
    WRITER['p'], WRITER['file'] = p, f


def writer_lines():
    try:
        with open(WRITER['file']) as f:
            return [ln.rstrip('\n') for ln in f if ln.endswith('\n')]
    except OSError:
        return []


# ---- the RADIUS load ----------------------------------------------------------------------------
class Load(object):
    def __init__(self):
        self.on = threading.Event()
        self.accepts = []           # (name, step, t_received)
        self.bad = []               # right code refused while the load was on (not around a stop)
        self.lost = 0
        self.spans = []             # (sent, answered or given up) of every request
        self.sent = 0
        self.quiet_until = 0.0      # around a stop no answer is expected
        # four senders, each with its own socket (not the test's): requests are in flight at the stop
        for k in range(4):
            threading.Thread(target=self.run, args=(k,), daemon=True).start()

    def run(self, k):
        nas_ = Nas(SECRET.encode())
        i = k
        wrong = WRONG[k % len(WRONG)]
        while not DEAD.is_set():
            if not self.on.is_set():
                time.sleep(0.05)
                continue
            i += 4
            tok = LOAD[i % len(LOAD)]
            s = tok.step_now()
            if s is not None:
                tok.last = s
                t_send = time.time()
                r = nas_.login(tok.name, totp(tok.secret, s), AUTH, timeout=2.0)
                self.sent += 1
                self.spans.append((t_send, time.time()))
                if r is None:
                    self.lost += 1
                elif r.code == ACCESS_ACCEPT:
                    self.accepts.append((tok.name, s, time.time()))
                elif t_send > self.quiet_until:
                    self.bad.append((tok.name, s, r.code, round(t_send, 2)))
            w = wrong
            t_send = time.time()
            if nas_.login(w.name, w.wrong(), AUTH, timeout=2.0) is None:
                self.lost += 1
            self.spans.append((t_send, time.time()))
            self.sent += 1
            time.sleep(0.005)


load = Load()


def q(sql, args=()):
    return DBX.q(sql, args)


def names():
    return {r['name'] for r in q('SELECT name FROM tokens')}


def scan_tracebacks():
    found = []
    for d in (OUT, LOGS):
        for fn in sorted(os.listdir(d)):
            pth = os.path.join(d, fn)
            if os.path.isfile(pth) and (fn.startswith('daemon') or d == LOGS):
                with open(pth, errors='replace') as f:
                    txt = f.read()
                if 'Traceback' in txt:
                    i = txt.index('Traceback')
                    found.append('%s: %s' % (fn, txt[i:i + 1500]))
    return found


def check_cmd():
    rc, out = run([sys.executable, V + '/otp.py', '--check'], env=ENV, timeout=180)
    fails = [ln for ln in out.splitlines() if ln.startswith('[fail]')]
    dbok = [ln for ln in out.splitlines() if ln.startswith('[ ok ] the database')]
    dberr = [ln for ln in out.splitlines() if re.search(
        r'(?i)database.*(error|corrupt|malformed|not reach|could not|cannot)|traceback|'
        r'malformed|integrity', ln)]
    return rc, out, fails, dbok, dberr


# ================================================================================================
section('%s: daemon up, load on' % DBX.name)
r = start_daemon(0)
if not ok('daemon answers Status-Server', r is not None and r.code == ACCESS_ACCEPT,
          tail(OUT + '/daemon-0.out')):
    print('RESULT %d %d' % (sum(R), len(R)))
    sys.exit(1)
start_writer('c1w')
load.on.set()
time.sleep(4)
ok('load running: right codes accepted, the administrator enrolling',
   len(load.accepts) > 0 and any(ln.startswith('OK ') for ln in writer_lines()),
   (len(load.accepts), writer_lines()[-3:], load.bad[:3]))

for cyc in range(1, CYCLES + 1):
    section('%s: cycle %d - snapshot under load' % (DBX.name, cyc))
    tag = 'c%d' % cyc
    # tokens for the changes after the snapshot (made before it, committed: they are in it)
    rec = enroll('rec%d@snap.test' % cyc)
    dele = enroll('del%d@snap.test' % cyc)
    scratch_before = q('SELECT scratch_left FROM tokens WHERE name = ?', (rec.name,))[0]['scratch_left']
    wait = random.uniform(3, 12)
    note('load for %.1f s more, then the snapshot' % wait)
    time.sleep(wait)
    # a code of the current step, accepted just before the snapshot
    while REPLAY.last >= int(time.time() // 30):
        time.sleep(0.5)
    rs = int(time.time() // 30)
    REPLAY.last = rs
    replay_code = totp(REPLAY.secret, rs)
    pre_names = names()
    pre_radius = q('SELECT MAX(id) AS m FROM radius_log')[0]['m'] or 0
    rr = nas.login(REPLAY.name, replay_code, AUTH, timeout=3)
    time.sleep(random.uniform(0, 0.25))     # not in step with the load or the administrator
    lost0 = load.lost
    # ---- the instant ----
    load.quiet_until = time.time() + 5
    t_stop = time.time()
    stopped = []
    if DBSRV['pid'] and ENGINE != 'sqlite':
        stopped += kill_tree(DBSRV['pid'], signal.SIGSTOP)
        LEFT.update(stopped)
    stopped += kill_tree(DAEMON['p'].pid, signal.SIGSTOP)
    stopped += kill_tree(WRITER['p'].pid, signal.SIGSTOP)
    t_stopped = time.time()
    end = time.time() + 3
    while time.time() < end and not all(proc_state(p) in ('T', None, 'Z') for p in stopped):
        time.sleep(0.01)
    states = {p: proc_state(p) for p in stopped}
    ok('%s: every writer stopped (%d processes: %sdaemon, administrator) in %.0f ms'
       % (tag, len(stopped), {'sqlite': '', 'postgres': 'postmaster + children, ',
                              'mariadb': 'mariadbd, '}[ENGINE],
          (t_stopped - t_stop) * 1000),
       all(s in ('T', None, 'Z') for s in states.values()), states)
    ok('%s: the code just before the snapshot was accepted (replay@, step %d)' % (tag, rs),
       rr is not None and rr.code == ACCESS_ACCEPT, rr)
    acc_before = {}
    for name, s, t in load.accepts:
        if t < t_stop:
            acc_before[name] = max(acc_before.get(name, 0), s)
    if rr is not None and rr.code == ACCESS_ACCEPT:
        acc_before[REPLAY.name] = rs
    wl = writer_lines()
    w_ok = [ln.split()[1] for ln in wl if ln.startswith('OK ')]
    w_try = [ln.split()[1] for ln in wl if ln.startswith('TRY ')]
    w_err = [ln for ln in wl if ln.startswith('ERR ')]
    in_flight = [n for n in w_try if n not in w_ok]       # started, not known committed
    if os.path.exists(SNAP):
        shutil.rmtree(SNAP)
    os.makedirs(SNAP)
    t_c = time.time()
    rc1, o1 = run(['cp', '-a', STATE, SNAP + '/state'])
    rc2, o2 = (0, '')
    if DBX.datadir:
        rc2, o2 = run(['cp', '-a', DBX.datadir, SNAP + '/db'])
    took = time.time() - t_c
    for p in stopped:
        try:
            os.kill(p, signal.SIGCONT)
        except OSError:
            pass
    ok('%s: the state dir%s copied while everything stood still (%.2f s)'
       % (tag, ' and the DB data dir' if DBX.datadir else '', took), rc1 == 0 and rc2 == 0, o1 + o2)
    if DBX.datadir:
        s_ = os.stat(SNAP + '/db')
        note('copied data dir: owner %d mode %o (live: %d %o)' % (
            s_.st_uid, s_.st_mode & 0o777, os.stat(DBX.datadir).st_uid, os.stat(DBX.datadir).st_mode & 0o777))
    note('at the snapshot: %d tokens seen just before, the administrator had %d committed (%d '
         'started and not known committed: %s), %d accepts in the load so far, radius_log max id %d'
         % (len(pre_names), len(w_ok), len(in_flight), in_flight, len(acc_before), pre_radius))
    if w_err:
        note('administrator errors so far: %s' % w_err[-3:])

    # ---- after the snapshot: the VM goes on ----
    section('%s: cycle %d - %d s more, changes after the snapshot' % (DBX.name, cyc, POST_S))
    t_after = time.time()
    r_rec = nas.login(rec.name, rec.scratch[0], AUTH, timeout=3)
    ok('%s: after the snapshot: a recovery code of %s used -> Accept' % (tag, rec.name),
       r_rec is not None and r_rec.code == ACCESS_ACCEPT, r_rec)
    st.token_drop(dele.name)
    after_tok = enroll('after%d@snap.test' % cyc)
    gone_now = dele.name not in names() and after_tok.name in names()
    ok('%s: after the snapshot: %s deleted, %s enrolled' % (tag, dele.name, after_tok.name), gone_now)
    time.sleep(max(0, POST_S - (time.time() - t_after)))
    wl2 = writer_lines()
    w_ok2 = [ln.split()[1] for ln in wl2 if ln.startswith('OK ')]
    w_after = [n for n in w_ok2 if n not in w_ok and n not in in_flight]
    spanning = [x for x in load.spans if x[0] < t_stop and x[1] > t_stopped]
    note('after the snapshot the administrator enrolled %d more; the load %d accepts, %d sent; '
         '%d RADIUS requests were in flight across the stop (%d of them unanswered)'
         % (len(w_after), len(load.accepts), load.sent, len(spanning), load.lost - lost0))
    load.spans = []

    # ---- the VM is gone ----
    section('%s: cycle %d - SIGKILL everything, restore the snapshot' % (DBX.name, cyc))
    load.on.clear()
    time.sleep(2.2)         # the last request out of the load thread
    killed = []
    if DBSRV['pid'] and ENGINE != 'sqlite':
        killed += kill_hard(DBSRV['pid'])
        LEFT.update(killed)
    killed += kill_hard(DAEMON['p'].pid)
    killed += kill_hard(WRITER['p'].pid)
    for name in ('writer', 'daemon', 'postgres', 'mariadbd'):
        if name in PROCS:
            try:
                PROCS[name].wait(20)
            except subprocess.TimeoutExpired:
                pass
    end = time.time() + 20
    while time.time() < end and any(alive(p) for p in killed):
        time.sleep(0.1)
    ok('%s: all %d processes gone after SIGKILL' % (tag, len(killed)), not any(alive(p) for p in killed),
       [p for p in killed if alive(p)])
    st.db.close()
    shutil.rmtree(STATE)
    rc1, o1 = run(['cp', '-a', SNAP + '/state', STATE])
    shutil.rmtree(RUN)
    os.makedirs(RUN)                                         # /run is empty after a boot
    rc2, o2 = (0, '')
    if DBX.datadir:
        shutil.rmtree(DBX.datadir)
        rc2, o2 = run(['cp', '-a', SNAP + '/db', DBX.datadir])
    ok('%s: snapshot copies put back' % tag, rc1 == 0 and rc2 == 0, o1 + o2)

    # ---- up again ----
    if ENGINE != 'sqlite':
        up = DBX.start(cyc)
        logf = OUT + '/pg-%d.log' % cyc if ENGINE == 'postgres' else DBX.base + '/err-%d.log' % cyc
        if not ok('%s: %s starts on the restored data dir' % (tag, DBX.name), up, tail(logf)):
            break
        rec_lines = DBX.recovered(cyc)
        ok('%s: %s did crash recovery by itself (its log)' % (tag, DBX.name), rec_lines, tail(logf, 30))
        for ln in rec_lines[:4]:
            note('  ' + ln.strip()[:200])
    t_up = time.time()
    r = start_daemon(cyc)
    if not ok('%s: the daemon starts on the restored state and answers Status-Server (%.1f s)'
              % (tag, time.time() - t_up), r is not None and r.code == ACCESS_ACCEPT,
              tail(OUT + '/daemon-%d.out' % cyc)):
        break
    # first of all: the code accepted just before the snapshot, again
    m0 = q('SELECT MAX(id) AS m FROM radius_log')[0]['m'] or 0
    r2 = nas.login(REPLAY.name, replay_code, AUTH, timeout=3)
    step_now = int(time.time() // 30)
    time.sleep(0.6)
    lg = q('SELECT reason, result FROM radius_log WHERE id > ? AND username = ? ORDER BY id',
           (m0, REPLAY.name))
    why = lg[-1]['reason'] if lg else '(not logged)'
    in_window = step_now <= rs + 1
    ok('%s: the code accepted just before the snapshot (step %d, now %d%s) cannot be replayed '
       '-> Reject' % (tag, rs, step_now, ', still within the window' if in_window else ', expired'),
       r2 is not None and r2.code == ACCESS_REJECT and (not in_window or 'already been used' in why),
       (r2, why))
    note('  reason logged: %s' % why)
    trow = q('SELECT last_step FROM tokens WHERE name = ?', (REPLAY.name,))
    ok('%s: replay@ last_step in the restored DB is the snapshot\'s (%d)' % (tag, rs),
       trow and int(trow[0]['last_step'] or 0) >= rs, trow)
    # a fresh login works
    lt = min(LOAD, key=lambda t: t.last)
    s = lt.step_now()
    while s is None:
        time.sleep(1)
        s = lt.step_now()
    lt.last = s
    r3 = nas.login(lt.name, totp(lt.secret, s), AUTH, timeout=3)
    ok('%s: a right TOTP code -> Accept' % tag, r3 is not None and r3.code == ACCESS_ACCEPT, r3)

    # integrity
    good, how = DBX.integrity()
    ok('%s: %s integrity' % (tag, DBX.name), good, how)
    note('  ' + how[:300])
    rc, out, fails, dbok, dberr = check_cmd()
    ok('%s: otp.py --check: "[ ok ] the database", no [fail], no database error' % tag,
       dbok and not fails and not dberr, (rc, fails, dberr, out[-1500:]))

    # data = the snapshot moment
    now_names = names()
    must = (pre_names | set(w_ok) | {rec.name, dele.name}) - set()
    may = set(in_flight)
    missing = sorted(must - now_names)
    extra = sorted(now_names - must - may)
    ok('%s: every token committed before the snapshot is there (%d)' % (tag, len(must)), not missing,
       missing[:10])
    ok('%s: no token from after the snapshot (administrator %d, %s)' % (tag, len(w_after), after_tok.name),
       not extra and after_tok.name not in now_names and not (set(w_after) & now_names), extra[:10])
    note('  in flight at the snapshot (may be either way): %s -> %s'
         % (in_flight, [n for n in in_flight if n in now_names]))
    ok('%s: %s, deleted after the snapshot, is back' % (tag, dele.name), dele.name in now_names)
    sl = q('SELECT scratch_left FROM tokens WHERE name = ?', (rec.name,))
    ok('%s: %s has its recovery codes of the snapshot (%s)' % (tag, rec.name, scratch_before),
       sl and sl[0]['scratch_left'] == scratch_before, sl)
    r4 = nas.login(rec.name, rec.scratch[0], AUTH, timeout=3)
    ok('%s: the recovery code used after the snapshot works again -> Accept (expected of any '
       'restore: the use is not in the snapshot)' % tag, r4 is not None and r4.code == ACCESS_ACCEPT, r4)
    r5 = nas.login(rec.name, rec.scratch[0], AUTH, timeout=3)
    ok('%s: ...and once only -> Reject' % tag, r5 is not None and r5.code == ACCESS_REJECT, r5)
    # every Access-Accept answered before the snapshot is in the restored DB
    rows_ = {r_['name']: int(r_['last_step'] or 0) for r_ in q(
        'SELECT name, last_step FROM tokens WHERE name LIKE ? OR name = ?', ('load%', REPLAY.name))}
    lostacc = [(n, s_, rows_.get(n)) for n, s_ in acc_before.items() if rows_.get(n, 0) < s_]
    ok('%s: every Access-Accept answered before the snapshot is durable in it (last_step of %d '
       'tokens)' % (tag, len(acc_before)), not lostacc, lostacc[:10])
    m_now = q('SELECT MAX(id) AS m FROM radius_log')[0]['m'] or 0
    ok('%s: radius_log rows committed before the snapshot are there (max id %d >= %d)'
       % (tag, m_now, pre_radius), m_now >= pre_radius)
    ok('%s: no right code refused during the load' % tag, not load.bad, load.bad[:5])
    load.bad = []
    tb = scan_tracebacks()
    ok('%s: no Traceback in the daemon output and logs' % tag, not tb, tb[:2])

    # the next cycle starts from here: the restored server, load and administrator again
    load.accepts = []
    start_writer('c%dw' % (cyc + 1))
    load.on.set()

# ================================================================================================
section('%s: the end' % DBX.name)
load.on.clear()
time.sleep(2.2)
DEAD.set()
ok('daemon still running', DAEMON['p'].poll() is None)
p = WRITER['p']
if p and p.poll() is None:
    p.terminate()
    p.wait(10)
d = DAEMON['p']
d.terminate()
try:
    d.wait(30)
except subprocess.TimeoutExpired:
    kill_tree(d.pid, signal.SIGKILL)
DBX.stop()
for name in ('postgres', 'mariadbd'):
    if name in PROCS:
        try:
            PROCS[name].wait(60)
        except subprocess.TimeoutExpired:
            pass
tb = scan_tracebacks()
ok('no Traceback in the daemon output and logs (all runs)', not tb, tb[:2])
if not all(R):
    for fn in sorted(os.listdir(OUT)):
        if fn.startswith(('daemon', 'pg-')):
            print('--- %s (tail) ---\n%s' % (fn, tail(os.path.join(OUT, fn), 25)))
print('%s: %d / %d  (%.0f s)' % (DBX.name, sum(R), len(R), time.time() - T0), flush=True)
print('RESULT %d %d' % (sum(R), len(R)), flush=True)
sys.exit(0 if all(R) else 1)
