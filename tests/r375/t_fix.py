"""t_fix.py VERSION - 1.0.375, round 4 of the bug hunt: the rolling upgrade waits for the other node
to answer (not only to be out of maintenance); the portal's run-out code check no longer takes the
first press of Cancel / Keep the one I have; a sign-in through the balancer refused is not tried
again at every page; install.sh --upgrade puts the SELinux module in on a node without the pages."""
import os, sys, json, time, tempfile, subprocess
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.375'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r375-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'r375'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


SRC = open(V + '/otp.py', encoding='utf-8').read()

# 1. the rolling upgrade: the other node stepped aside by itself is not one that answers
i = SRC.find("# Never both out at once (1.0.44)")
body = SRC[i:i + 1200]
ok('1 waiting for the other node: in maintenance, gone, or stepped aside by itself',
   'node_stepped_aside(store, n[\'name\'])' in body and "maintenance_row(store, n['name']).get('on')" in body)

# 2. the portal's code check run out
i = SRC.find('def _portal_cancel(h):')
body = SRC[i:i + 900]
ok('2 a code check whose time is over is none to Cancel', "fnum(ver.get('exp')) < time.time()" in body and
   'portal_data_set(h, s, verify=None)' in body.split("if odict(s.get('data')).get('verify') and")[0])

# 3. the balancer's sign-in refused: held
P = open(V + '/web/index.php', encoding='utf-8').read()
i = P.find('if ($status === 401 || $status === 403) {')
ok('3 refused through the balancer: not tried again at the next page (the password works)',
   'otp_sso_hold(true);' in P[i:i + 700])
r = subprocess.run(['php', '-l', V + '/web/index.php'], capture_output=True, text=True)
ok('3 ...the page is PHP still', r.returncode == 0, r.stdout + r.stderr)

# 4. install.sh: the SELinux module on a node without the pages
S = open(V + '/install.sh', encoding='utf-8').read()
i = S.find('    if [[ -n "$WITH_WEB" ]]; then\n        ensure_php\n        install_pages\n    else')
ok('4 --upgrade without the pages puts otp\'s SELinux module in', i >= 0 and 'selinux_module' in S[i:i + 500])
r = subprocess.run(['bash', '-n', V + '/install.sh'], capture_output=True, text=True)
ok('4 ...install.sh reads as bash', r.returncode == 0, r.stderr)

JS = open(os.path.join(V, 'web', 'assets', 'admin.js')).read()
i = JS.find('function editRealm(r)')
ok('5 the realm form keeps the realm\'s own directory among the choices (not "none" when the list is late)',
   i >= 0 and 'dirList.push(r.directory)' in JS[i:i + 3000])
SRC = open(os.path.join(V, 'otp.py')).read()
for route in ('/api/clients', '/api/realms', '/api/directories'):
    i = SRC.find("@route('GET', '%s')" % route)
    ok('6 %s reads the lists again first when they were changed elsewhere' % route,
       i >= 0 and 'lists_fresh(h)' in SRC[i:i + 300])
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
