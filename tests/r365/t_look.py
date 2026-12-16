"""t_look.py - 1.0.365: the looks of the pages (Classic, Spectro dark/light/as the device).
The settings and an account's own choice as the built otp.py keeps them; the files of the look as
built and as installed; the stylesheets' own checks (ui_lint, look_sync); Classic as it was.

    python3 t_look.py VERSION        (OTP_DIR=folder to load another build)
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, atexit, hashlib
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.365'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
TOOLS = '/home/claude/build/tools'
WEB = '/var/www/otp'
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r365_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx365', 'api_port': 29965}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)

# 1 the settings: Classic and dark as it comes, nothing else taken
ok('1 ui_look is classic as it comes', m.DEFAULTS.get('ui_look') == 'classic', m.DEFAULTS.get('ui_look'))
ok('1 ui_theme is dark as it comes', m.DEFAULTS.get('ui_theme') == 'dark', m.DEFAULTS.get('ui_theme'))
for k, v in (('ui_look', 'classic'), ('ui_look', 'spectro'), ('ui_theme', 'dark'), ('ui_theme', 'light'),
             ('ui_theme', 'system')):
    try:
        got = m.check_setting(k, v)
        ok('1 %s=%s taken' % (k, v), got == v, got)
    except Exception as e:
        ok('1 %s=%s taken' % (k, v), False, e)
for k, v in (('ui_look', 'neon'), ('ui_look', ''), ('ui_theme', 'pink'), ('ui_theme', 'Dark')):
    try:
        m.check_setting(k, v)
        ok('1 %s=%r refused' % (k, v), False, 'taken')
    except m.BadSetting:
        ok('1 %s=%r refused' % (k, v), True)
ok('1 both on a pane of their own', m.PANES.get('look') == ['ui_look', 'ui_theme'], m.PANES.get('look'))
ok('1 the colours only shown with Spectro', m.ONLY_WHEN.get('ui_theme') == ['ui_look', 'spectro'],
   m.ONLY_WHEN.get('ui_theme'))
ok('1 both named for the events', all(k in m.NAMES for k in ('ui_look', 'ui_theme')))

# 2 an account's own choice
cp = m.Storage.clean_prefs
ok('2 look and theme of one\'s own kept', cp({'look': 'spectro', 'theme': 'light'}) == {'look': 'spectro', 'theme': 'light'})
ok('2 "" is as the server says', cp({'look': '', 'theme': ''}) == {'look': '', 'theme': ''})
ok('2 None is as the server says', cp({'look': None}) == {'look': ''})
ok('2 the language and the meter still as before', cp({'lang': 'cs'}) == {'lang': 'cs'})
for bad in ({'look': 'neon'}, {'theme': 'pink'}, {'look': 'Spectro'}, {'theme': 1}):
    try:
        cp(bad)
        ok('2 %r refused' % bad, False, 'taken')
    except ValueError:
        ok('2 %r refused' % bad, True)

# 3 the files of the look, as built and as installed
need = ['assets/looks/spectro/theme.css', 'assets/looks/spectro/otp.css', 'assets/looks/spectro/hload.css',
        'assets/fonts/zalando-sans.woff2', 'assets/fonts/roboto-mono.woff2', 'assets/fonts/OFL-zalando-sans.txt',
        'assets/fonts/LICENSE-roboto-mono.txt', 'assets/otp.css', 'assets/hload.css']
for f in need:
    ok('3 built: ' + f, os.path.getsize(V + '/web/' + f) > 100 if os.path.exists(V + '/web/' + f) else False)


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest() if os.path.exists(p) else None


if os.path.isdir(WEB) and os.path.exists(WEB + '/otp-page.php') and \
        "OTP_LOOKS" in open(WEB + '/otp-page.php').read():
    for f in need:
        ok('3 installed as built: ' + f, sha(V + '/web/' + f) == sha(WEB + '/' + f))
    mode = oct(os.stat(WEB + '/assets/looks/spectro').st_mode & 0o777)
    ok('3 the look\'s folder readable by the web server (0755)', mode == '0o755', mode)
    mode = oct(os.stat(WEB + '/assets/looks/spectro/theme.css').st_mode & 0o777)
    ok('3 its files 0644', mode == '0o644', mode)
else:
    print('     (no 1.0.365 installed here: the installed files not looked at)')
ok('3 every file signed (MANIFEST)', all(('web/' + f) in open(V + '/MANIFEST').read() for f in need))
fonts = open(V + '/web/assets/looks/spectro/theme.css').read()
ok('3 the fonts named where they are', '../../fonts/zalando-sans.woff2' in fonts and '../../fonts/roboto-mono.woff2' in fonts)
ok('3 no font from the net', 'http://' not in fonts and 'https://' not in fonts and
   '@import' not in open(V + '/web/assets/looks/spectro/otp.css').read())

# 4 the stylesheets' own checks
r = subprocess.run([sys.executable, '-I', TOOLS + '/ui_lint.py', '--web', V + '/web'], capture_output=True, text=True)
ok('4 ui_lint: nothing found', r.returncode == 0, (r.stdout + r.stderr)[-600:])
r = subprocess.run([sys.executable, '-I', TOOLS + '/look_sync.py', '--check'], capture_output=True, text=True,
                   env=dict(os.environ, OTP_WEB=V + '/web'))
ok('4 look_sync --check: the Spectro copy has every rule of Classic', r.returncode == 0, (r.stdout + r.stderr)[-600:])

# 5 Classic as it was: its stylesheet only grew (the Appearance pane's .lk- rules), hload.css the same
OLD = '/home/claude/otp/web/assets'
if os.path.exists(OLD + '/otp.css') and 'OTP_LOOKS' not in open('/home/claude/otp/web/otp-page.php').read():
    old = open(OLD + '/otp.css').read().splitlines()
    new = open(V + '/web/assets/otp.css').read().splitlines()
    import difflib
    gone = [l for l in difflib.unified_diff(old, new, lineterm='', n=0) if l.startswith('-') and not l.startswith('---')]
    ok('5 Classic otp.css: no line of 1.0.364 changed or gone', not gone, gone[:5])
    ok('5 Classic hload.css the same', sha(OLD + '/hload.css') == sha(V + '/web/assets/hload.css'))
else:
    print('     (no 1.0.364 release here: Classic not compared)')

# 6 the pages: php -l
for f in ('otp-page.php', 'admin/index.php', 'index.php'):
    r = subprocess.run(['php', '-l', V + '/web/' + f], capture_output=True, text=True)
    ok('6 php -l ' + f, r.returncode == 0, r.stdout + r.stderr)

print('ALL %d/%d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
