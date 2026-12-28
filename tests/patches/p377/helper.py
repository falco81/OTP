"""1.0.377: the root helper tunes the database server of its node, asked by the daemon (pgtune.ask)."""
import sys

D = (sys.argv[1] if len(sys.argv) > 1 else '/home/claude/build/out/otp-1.0.377').rstrip('/') + '/deploy/'


def sub(f, pairs):
    s = open(D + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(D + f, 'w').write(s)


PART = r'''
# ---- the database server of this node tuned for its machine (1.0.377) ---------------------
# Asked with pgtune.ask, answered at once; the work - otp --pg-tune apply --yes, which may take
# this node out of service and restart PostgreSQL here - runs as a unit of its own, as the data
# checksums do. What it says, and how far it is, go into pgtune.json. Never while the checksums
# of this node are being switched on, nor they while it runs.
PGTUNE_ASK = 'pgtune.ask'
PGTUNE_ANS = 'pgtune.ans'
PGTUNE_FILE = 'pgtune.json'
PGTUNE_LOCK = os.environ.get('OTP_PGTUNE_LOCK', '/run/otp-pgtune.lock')
PGTUNE_CLI = os.environ.get('OTP_PGTUNE_CLI', '/usr/local/bin/otp')
PGTUNE_MARKS = (('set', r'settings put in on|nothing to change on'),
                ('maint', r': in maintenance\b|stays in maintenance'),
                ('vip', r'VIP address'),
                ('restarted', r'PostgreSQL restarted'),
                ('repl', r'replication goes both ways again|replication is not back yet'),
                ('back', r'back in service|every setting is in effect'))


def pgtune_running():
    import fcntl
    try:
        fd = os.open(PGTUNE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def pgtune_part():
    d = web_fd()
    try:
        raw = read_req(PGTUNE_ASK, 4096)
    except FileNotFoundError:
        return
    except (Refused, OSError):
        drop_ask(PGTUNE_ASK, d)
        return
    drop_ask(PGTUNE_ASK, d)
    out = {'at': time.time(), 'ok': False, 'id': ''}
    try:
        r = json.loads(raw.decode('utf-8'))
        if not isinstance(r, dict) or r.get('do') != 'run':
            raise Refused('run only')
        out['id'] = re.sub(r'[^A-Za-z0-9]', '', str(r.get('id') or ''))[:40]
        if pgtune_running():
            raise Refused('the database server of this node is being tuned already')
        if pgsums_running():
            raise Refused('the data checksums of this node are being switched on - wait for it to end')
        by = re.sub(r'[^\w .@()\-]', '', str(r.get('by') or 'the pages'))[:140] or 'the pages'
        ident = out['id'] or os.urandom(6).hex()
        write_here(PGTUNE_FILE, json.dumps({'id': ident, 'state': 'starting', 'by': by, 'marks': [],
                                            'lines': [], 'began': time.time(), 'at': time.time()}))
        me = os.path.abspath(__file__)
        argv = [sys.executable, '-I', me, '--tune-job', ident]
        if shutil.which('systemd-run') and not NO_SERVICES and os.path.isdir('/run/systemd/system'):
            got = subprocess.run(['systemd-run', '--unit', 'otp-pgtune-%s' % ident[:12], '--collect',
                                  '--quiet', '--property', 'TimeoutStopSec=1h'] + argv,
                                 capture_output=True, text=True, timeout=30)
            if got.returncode != 0:
                raise Refused('systemd-run: %s' % (got.stderr or got.stdout).strip()[-200:])
        else:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        out['ok'] = True
        out['data'] = {'job': ident}
    except Refused as e:
        out['said'] = str(e)[:400]
    except Exception as e:                              # noqa: BLE001
        out['said'] = 'it went wrong: %s' % str(e)[:300]
    write_here(PGTUNE_ANS, json.dumps(out))


def pgtune_job(ident):
    """otp --pg-tune apply --yes, as root, in a process of its own; its lines into pgtune.json."""
    import fcntl
    import shlex
    fd = os.open(PGTUNE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 1
    try:
        st = json.loads(_read_or(os.path.join(WEB_DIR, PGTUNE_FILE)) or '{}')
    except ValueError:
        st = {}
    if st.get('id') != ident:
        st = {'id': ident, 'by': 'the pages', 'began': time.time()}
    st.update(state='running', marks=[], lines=[], at=time.time(), restart=None)
    last = [0.0]

    def put(force=False):
        st['at'] = time.time()
        if force or time.time() - last[0] > 0.5:
            last[0] = time.time()
            try:
                write_here(PGTUNE_FILE, json.dumps(st))
            except OSError:
                pass

    put(True)
    env = {'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C',
           'LC_ALL': 'C', 'HOME': '/root', 'OTP_ASKED_BY': st.get('by') or 'the pages'}
    env.update({k: v for k, v in os.environ.items() if k.startswith('OTP_') and k != 'OTP_ASKED_BY'})
    rc = 1
    try:
        p = subprocess.Popen(shlex.split(PGTUNE_CLI) + ['--pg-tune', 'apply', '--yes'], env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1)
        for line in p.stdout:
            line = re.sub(r'\x1b\[[0-9;]*m', '', line).rstrip()
            if not line:
                continue
            st['lines'] = (st['lines'] + [line[:300]])[-80:]
            if re.search(r'no restart needed|nothing to change on', line):
                st['restart'] = False
            elif re.search(r': in maintenance\b|VIP address|PostgreSQL restarted|single server', line):
                st['restart'] = True
            # a failed line marks no step (1.0.377: "[fail] ... is back in service" is no step done)
            if not re.match(r'^(\[fail\]|\[ !! \]|otp: |✘)', line):
                for mark, rx in PGTUNE_MARKS:
                    if mark not in st['marks'] and re.search(rx, line):
                        st['marks'].append(mark)
            put()
        rc = p.wait()
    except Exception as e:                              # noqa: BLE001
        st['lines'] = (st['lines'] + ['it went wrong: %s' % str(e)[:300]])[-80:]
    st['rc'] = rc
    st['ended'] = time.time()
    if rc == 0:
        st['state'] = 'done'
        st['marks'] = [m for m, _ in PGTUNE_MARKS]
        st['said'] = ''
    else:
        st['state'] = 'failed'
        bad = [ln for ln in st['lines'] if re.match(r'^(\[fail\]|\[ !! \]|otp: |✘)', ln)]
        said = bad[-1] if bad else (st['lines'][-1] if st['lines'] else 'it ended with %d' % rc)
        st['said'] = re.sub(r'^(\[fail\]|\[ !! \]|otp:|✘)\s*', '', said)[:400]
    put(True)
    return 0 if rc == 0 else 1

'''

sub('otp_web.py', [
    ('''# ---- updates of the operating system (1.0.158) ------------------------------------------''',
     PART.lstrip('\n') + '''
# ---- updates of the operating system (1.0.158) ------------------------------------------'''),
    ('''    try:
        pgsums_part()
    except Exception as e:                              # noqa: BLE001
        print('otp_web.py: the data checksums: %s' % e, file=sys.stderr)''',
     '''    try:
        pgsums_part()
    except Exception as e:                              # noqa: BLE001
        print('otp_web.py: the data checksums: %s' % e, file=sys.stderr)
    try:
        pgtune_part()
    except Exception as e:                              # noqa: BLE001
        print('otp_web.py: the tuning of the database server: %s' % e, file=sys.stderr)'''),
    ('''    if argv[:1] == ['--sums-job'] and len(argv) >= 2:''',
     '''    if argv[:1] == ['--tune-job'] and len(argv) >= 2:
        return pgtune_job(re.sub(r'[^A-Za-z0-9]', '', argv[1])[:40])
    if argv[:1] == ['--sums-job'] and len(argv) >= 2:'''),
])
# and the checksums never while a tuning runs here
sub('otp_web.py', [
    ('''        if pgsums_running():
            raise Refused('the data checksums are being switched on already')''',
     '''        if pgsums_running():
            raise Refused('the data checksums are being switched on already')
        if pgtune_running():
            raise Refused('the database server of this node is being tuned - wait for it to end')'''),
])
sub('otp-web.path', [('PathExists=/var/lib/otp/web/pgsums.ask\n',
                      'PathExists=/var/lib/otp/web/pgsums.ask\nPathExists=/var/lib/otp/web/pgtune.ask\n')])
print('helper 377 ok')
