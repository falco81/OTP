#!/usr/bin/env python3
"""systemctl for a container without systemd: runs a unit's ExecStart in the background, keeps its
pid in /run/shim/<unit>.pid. Enough of systemctl for install.sh and the tests."""
import os, re, signal, subprocess, sys, time, glob, shlex

RUN = '/run/shim'
DIRS = ['/etc/systemd/system', '/run/systemd/system', '/usr/local/lib/systemd/system',
        '/lib/systemd/system', '/usr/lib/systemd/system']
os.makedirs(RUN, exist_ok=True)
# Services the distribution starts its own way here.
NATIVE = {
    'postgresql': (['pg_ctlcluster', '16', 'main', 'start'], ['pg_ctlcluster', '16', 'main', 'stop'],
                   lambda: subprocess.run(['pg_ctlcluster', '16', 'main', 'status'], capture_output=True).returncode == 0),
    'nginx': (['nginx'], ['nginx', '-s', 'quit'], lambda: _pidalive('/run/nginx.pid')),
    'mariadb': (['service', 'mariadb', 'start'], ['service', 'mariadb', 'stop'],
                lambda: subprocess.run(['service', 'mariadb', 'status'], capture_output=True).returncode == 0),
}
NATIVE['mysql'] = NATIVE['mariadb']


def _pidalive(f):
    try:
        os.kill(int(open(f).read().split()[0]), 0)
        return True
    except Exception:
        return False


def norm(u):
    u = u.strip()
    if not re.search(r'\.(service|path|timer|socket|target|mount)$', u):
        u += '.service'
    return u


def base(u):
    return u.rsplit('.', 1)[0]


def find(u):
    for d in DIRS:
        p = os.path.join(d, u)
        if os.path.exists(p):
            return p
    return None


def read(u):
    p = find(u)
    out = {}
    if not p:
        return None
    files = [p] + sorted(glob.glob('/etc/systemd/system/%s.d/*.conf' % u))
    for f in files:
        for line in open(f, errors='replace'):
            line = line.strip()
            m = re.match(r'^(\w+)\s*=\s*(.*)$', line)
            if m:
                k, v = m.groups()
                if k in ('ExecStart', 'ExecStartPre', 'ExecStartPost', 'Environment', 'EnvironmentFile') and v == '':
                    out[k] = []
                    continue
                out.setdefault(k, []).append(v)
    return out


def php_unit(u):
    m = re.match(r'^php(\d\.\d)-fpm\.service$', u)
    return m and m.group(1)


def pidfile(u):
    return os.path.join(RUN, u + '.pid')


def active(u):
    b = base(u)
    if b in NATIVE:
        return NATIVE[b][2]()
    v = php_unit(u)
    if v:
        return _pidalive('/run/php/php%s-fpm.pid' % v)
    return _pidalive(pidfile(u)) or bool(strays(u))


def strays(u):
    """Pids running the unit's ExecStart though not started by this shim (a test's own starter,
    as the old container without systemctl had) - counted as the unit's, stopped with it."""
    cfg = read(u)
    if not cfg or not cfg.get('ExecStart'):
        return []
    ex = ' '.join(cmdline(cfg['ExecStart'][-1]))
    got = subprocess.run(['pgrep', '-f', '^' + re.escape(ex) + '$'], capture_output=True, text=True)
    return [int(x) for x in got.stdout.split() if x.strip()]


def envof(cfg):
    env = dict(os.environ)
    for e in cfg.get('Environment', []):
        for part in shlex.split(e):
            if '=' in part:
                k, v = part.split('=', 1)
                env[k] = v
    for f in cfg.get('EnvironmentFile', []):
        f = f.lstrip('-')
        try:
            for line in open(f):
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    env[k.strip()] = v.strip().strip('"')
        except OSError:
            pass
    return env


def cmdline(c):
    c = c.lstrip('@-+!:')
    return shlex.split(c)


def start(u):
    b = base(u)
    if b in NATIVE:
        for _ in range(30):
            if NATIVE[b][2]():
                break
            subprocess.run(NATIVE[b][0], capture_output=True)
            if NATIVE[b][2]():
                break
            time.sleep(0.3)
        return 0 if NATIVE[b][2]() else 1
    v = php_unit(u)
    if v:
        if not active(u):
            os.makedirs('/run/php', exist_ok=True)
            subprocess.run(['php-fpm%s' % v, '--fpm-config', '/etc/php/%s/fpm/php-fpm.conf' % v])
        return 0
    if u.endswith('.path') or u.endswith('.timer') or u.endswith('.socket') or u.endswith('.target'):
        return 0
    if active(u):
        return 0
    cfg = read(u)
    if cfg is None:
        sys.stderr.write('Unit %s not found.\n' % u)
        return 5
    env = envof(cfg)
    user = (cfg.get('User') or [''])[-1]
    wd = (cfg.get('WorkingDirectory') or ['/'])[-1].lstrip('-')
    for d in cfg.get('RuntimeDirectory', []):
        for one in d.split():
            p = '/run/' + one
            os.makedirs(p, exist_ok=True)
            if user:
                subprocess.run(['chown', user, p])
    for c in cfg.get('ExecStartPre', []):
        subprocess.run(cmdline(c), env=env, cwd=wd if os.path.isdir(wd) else '/')
    ex = cmdline(cfg['ExecStart'][-1])
    if user and user != 'root':
        ex = ['setpriv', '--reuid', user, '--regid', (cfg.get('Group') or [user])[-1], '--init-groups'] + ex
    log = open('/var/log/shim-%s.log' % b, 'ab')
    p = subprocess.Popen(ex, env=env, cwd=wd if os.path.isdir(wd) else '/', stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    open(pidfile(u), 'w').write(str(p.pid))
    time.sleep(0.3)
    for c in cfg.get('ExecStartPost', []):
        subprocess.run(cmdline(c), env=env)
    return 0


def stop(u):
    b = base(u)
    if b in NATIVE:
        if NATIVE[b][2]():
            subprocess.run(NATIVE[b][1], capture_output=True)
            for _ in range(100):            # gone before a start (its port free again)
                if not NATIVE[b][2]():
                    break
                time.sleep(0.1)
        return 0
    v = php_unit(u)
    if v:
        f = '/run/php/php%s-fpm.pid' % v
        if _pidalive(f):
            os.kill(int(open(f).read()), signal.SIGQUIT)
            for _ in range(50):
                if not _pidalive(f):
                    break
                time.sleep(0.1)
        return 0
    f = pidfile(u)
    if _pidalive(f):
        pid = int(open(f).read())
        try:
            os.killpg(pid, signal.SIGTERM)
        except Exception:
            os.kill(pid, signal.SIGTERM)
        for _ in range(100):
            if not _pidalive(f):
                break
            time.sleep(0.1)
        if _pidalive(f):
            try:
                os.killpg(pid, signal.SIGKILL)
            except Exception:
                pass
    for pid in strays(u):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(300):
        if not strays(u):
            break
        time.sleep(0.1)
    for pid in strays(u):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        os.unlink(f)
    except OSError:
        pass
    return 0


def reload(u):
    b = base(u)
    if b == 'nginx':
        subprocess.run(['nginx', '-s', 'reload'])
        return 0
    v = php_unit(u)
    if v and active(u):
        os.kill(int(open('/run/php/php%s-fpm.pid' % v).read()), signal.SIGUSR2)
        return 0
    f = pidfile(u)
    if _pidalive(f):
        os.kill(int(open(f).read()), signal.SIGHUP)
        return 0
    return start(u)


def main(a):
    args = [x for x in a if not x.startswith('-')]
    flags = [x for x in a if x.startswith('-')]
    if not args:
        return 0
    verb, units = args[0], [norm(u) for u in args[1:]]
    quiet = '--quiet' in flags or '-q' in flags
    if verb in ('daemon-reload', 'reset-failed', 'mask', 'unmask', 'preset', 'set-property', 'kill'):
        return 0
    if verb in ('enable', 'disable'):
        if '--now' in flags:
            for u in units:
                (start if verb == 'enable' else stop)(u)
        return 0
    if verb == 'start':
        return max([start(u) for u in units] or [0])
    if verb == 'stop':
        return max([stop(u) for u in units] or [0])
    if verb in ('restart', 'try-restart', 'reload-or-restart', 'try-reload-or-restart'):
        r = 0
        for u in units:
            if verb.startswith('try') and not active(u):
                continue
            stop(u)
            r = max(r, start(u))
        return r
    if verb == 'reload':
        return max([reload(u) for u in units] or [0])
    if verb == 'is-active':
        ok = all(active(u) for u in units)
        if not quiet:
            print('\n'.join('active' if active(u) else 'inactive' for u in units))
        return 0 if ok else 3
    if verb == 'is-enabled':
        ok = all(find(u) or base(u) in NATIVE or php_unit(u) for u in units)
        if not quiet:
            print('enabled' if ok else 'disabled')
        return 0 if ok else 1
    if verb == 'is-failed':
        return 1
    if verb == 'cat':
        p = find(units[0]) if units else None
        if p:
            print(open(p).read())
            return 0
        if units and php_unit(units[0]) and os.path.exists('/usr/sbin/php-fpm' + php_unit(units[0])):
            print('# %s' % units[0])
            return 0
        return 1
    if verb == 'list-unit-files':
        pats = [x for x in args[1:]]
        seen = set()
        for d in DIRS:
            for p in glob.glob(os.path.join(d, '*')):
                n = os.path.basename(p)
                if n in seen:
                    continue
                if pats and not any(__import__('fnmatch').fnmatch(n, x) for x in pats):
                    continue
                seen.add(n)
                print('%s enabled enabled' % n)
        return 0
    if verb == 'show':
        for u in units:
            print('ActiveState=%s' % ('active' if active(u) else 'inactive'))
            print('SubState=%s' % ('running' if active(u) else 'dead'))
            f = pidfile(u)
            print('MainPID=%s' % (open(f).read() if _pidalive(f) else '0'))
            print('LoadState=loaded')
            print('UnitFileState=enabled')
        return 0
    if verb == 'status':
        r = 0
        for u in units:
            a_ = active(u)
            print('● %s\n   Active: %s' % (u, 'active (running)' if a_ else 'inactive (dead)'))
            r = r if a_ else 3
        return r
    if verb == 'is-system-running':
        print('running')
        return 0
    return 0


sys.exit(main(sys.argv[1:]))
