"""1.0.371: the root helper switches the data checksums on, asked by the daemon (pgsums.ask)."""
D = '/home/claude/build/out/otp-1.0.371/deploy/'


def sub(f, pairs):
    s = open(D + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(D + f, 'w').write(s)


PART = r'''
# ---- the data checksums of PostgreSQL switched on (1.0.371) ------------------------------
# Asked with pgsums.ask, answered at once; the work - otp --pg-checksums on --yes, which stops otp
# and PostgreSQL here a moment - runs as a unit of its own (systemd-run), so it goes on while otp is
# stopped. What it says, and how far it is, go into pgsums.json.
PGSUMS_ASK = 'pgsums.ask'
PGSUMS_ANS = 'pgsums.ans'
PGSUMS_FILE = 'pgsums.json'
PGSUMS_LOCK = os.environ.get('OTP_PGSUMS_LOCK', '/run/otp-pgsums.lock')
PGSUMS_CLI = os.environ.get('OTP_PGSUMS_CLI', '/usr/local/bin/otp')
# What the command says, and the step it marks as done.
PGSUMS_MARKS = (('maint', r': in maintenance\b|stays in maintenance'),
                ('stopped', r'PostgreSQL stopped'),
                ('written', r'every page written with its checksum|are on already'),
                ('started', r'PostgreSQL started again|are on already'),
                ('repl', r'replication goes both ways again|replication is not back yet|are on already'),
                ('back', r'back in service|are on already'))


def pgsums_running():
    import fcntl
    try:
        fd = os.open(PGSUMS_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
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


def pgsums_part():
    d = web_fd()
    try:
        raw = read_req(PGSUMS_ASK, 4096)
    except FileNotFoundError:
        return
    except (Refused, OSError):
        drop_ask(PGSUMS_ASK, d)
        return
    drop_ask(PGSUMS_ASK, d)
    out = {'at': time.time(), 'ok': False, 'id': ''}
    try:
        r = json.loads(raw.decode('utf-8'))
        if not isinstance(r, dict) or r.get('do') != 'run':
            raise Refused('run only')
        out['id'] = re.sub(r'[^A-Za-z0-9]', '', str(r.get('id') or ''))[:40]
        if pgsums_running():
            raise Refused('the data checksums are being switched on already')
        by = re.sub(r'[^\w .@()\-]', '', str(r.get('by') or 'the pages'))[:140] or 'the pages'
        ident = out['id'] or os.urandom(6).hex()
        write_here(PGSUMS_FILE, json.dumps({'id': ident, 'state': 'starting', 'by': by, 'marks': [],
                                            'lines': [], 'began': time.time(), 'at': time.time()}))
        me = os.path.abspath(__file__)
        argv = [sys.executable, '-I', me, '--sums-job', ident]
        if shutil.which('systemd-run') and not NO_SERVICES and os.path.isdir('/run/systemd/system'):
            got = subprocess.run(['systemd-run', '--unit', 'otp-pgsums-%s' % ident[:12], '--collect',
                                  '--quiet', '--property', 'TimeoutStopSec=6h'] + argv,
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
    write_here(PGSUMS_ANS, json.dumps(out))


def pgsums_job(ident):
    """otp --pg-checksums on --yes, as root, in a process of its own; its lines into pgsums.json."""
    import fcntl
    import shlex
    fd = os.open(PGSUMS_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 1
    try:
        st = json.loads(_read_or(os.path.join(WEB_DIR, PGSUMS_FILE)) or '{}')
    except ValueError:
        st = {}
    if st.get('id') != ident:
        st = {'id': ident, 'by': 'the pages', 'began': time.time()}
    st.update(state='running', marks=[], lines=[], at=time.time())
    last = [0.0]

    def put(force=False):
        st['at'] = time.time()
        if force or time.time() - last[0] > 0.5:
            last[0] = time.time()
            try:
                write_here(PGSUMS_FILE, json.dumps(st))
            except OSError:
                pass

    put(True)
    env = {'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C',
           'LC_ALL': 'C', 'HOME': '/root', 'OTP_ASKED_BY': st.get('by') or 'the pages'}
    # Where this node keeps its things, as the helper itself was told (tests, other paths).
    env.update({k: v for k, v in os.environ.items() if k.startswith('OTP_') and k != 'OTP_ASKED_BY'})
    rc = 1
    try:
        p = subprocess.Popen(shlex.split(PGSUMS_CLI) + ['--pg-checksums', 'on', '--yes'], env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1)
        for line in p.stdout:
            line = re.sub(r'\x1b\[[0-9;]*m', '', line).rstrip()
            if not line:
                continue
            st['lines'] = (st['lines'] + [line[:300]])[-80:]
            for mark, rx in PGSUMS_MARKS:
                if mark not in st['marks'] and re.search(rx, line):
                    st['marks'].append(mark)
            m = re.search(r'pages of it \(([^,]+),', line)
            if m:
                st['size_words'] = m.group(1)
            put()
        rc = p.wait()
    except Exception as e:                              # noqa: BLE001
        st['lines'] = (st['lines'] + ['it went wrong: %s' % str(e)[:300]])[-80:]
    st['rc'] = rc
    st['ended'] = time.time()
    if rc == 0:
        st['state'] = 'done'
        st['marks'] = [m for m, _ in PGSUMS_MARKS]
        st['said'] = ''
    else:
        st['state'] = 'failed'
        bad = [ln for ln in st['lines'] if re.match(r'^(\[fail\]|\[ !! \]|otp: |✘)', ln) or 'not on' in ln]
        st['said'] = (bad[-1] if bad else (st['lines'][-1] if st['lines'] else 'it ended with %d' % rc))[:400]
    put(True)
    return 0 if rc == 0 else 1

'''

sub('otp_web.py', [
    ('''# ---- updates of the operating system (1.0.158) ------------------------------------------''',
     PART.lstrip('\n') + '''
# ---- updates of the operating system (1.0.158) ------------------------------------------'''),
    ('''    try:
        osup_part()
    except Exception as e:                              # noqa: BLE001
        print('otp_web.py: the updates of the system: %s' % e, file=sys.stderr)''',
     '''    try:
        osup_part()
    except Exception as e:                              # noqa: BLE001
        print('otp_web.py: the updates of the system: %s' % e, file=sys.stderr)
    try:
        pgsums_part()
    except Exception as e:                              # noqa: BLE001
        print('otp_web.py: the data checksums: %s' % e, file=sys.stderr)'''),
    ('''    if argv[:1] == ['--os-job'] and len(argv) >= 3 and argv[2] in ('check', 'upgrade'):''',
     '''    if argv[:1] == ['--sums-job'] and len(argv) >= 2:
        return pgsums_job(re.sub(r'[^A-Za-z0-9]', '', argv[1])[:40])
    if argv[:1] == ['--os-job'] and len(argv) >= 3 and argv[2] in ('check', 'upgrade'):'''),
])
sub('otp-web.path', [('PathExists=/var/lib/otp/web/osup.ask\n',
                      'PathExists=/var/lib/otp/web/osup.ask\nPathExists=/var/lib/otp/web/pgsums.ask\n')])
print('helper 371 ok')
