"""t_fix.py - 1.0.353: the practice copy of the pages (Settings - Roles - Open as this role): the window's
rules signed, the copy a process of its own with a database of its own, the routes answering there as the
role, nothing of it reaching the real database; the page, its policy, the window and its strings.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, atexit, base64
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.353'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:500]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r353_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r353', 'DROP ROLE IF EXISTS r353',
                "CREATE ROLE r353 LOGIN PASSWORD 'r353-test-pw'", 'CREATE DATABASE r353 OWNER r353'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r353',
               'db_user': 'r353', 'db_password': 'r353-test-pw', 'node_name': 'fx353', 'api_port': 29969},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx353', 'api_port': 29968}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
m.sealing_key(make=True)
st = m.Storage(m.open_db())
st.db.make_tables()
d = m.Daemon(st, serve=False)
d.reader = lambda *a, **k: st
d.tokens.enroll('real.person@firm.cz', 'test')
REAL_TOKENS = [r['name'] for r in st.db.rows('SELECT name FROM tokens')]

# ---- 1. the window's rules, signed -------------------------------------------------------------------
r = m.preview_rules('tokenadmin', {'see.settings': False, 'view.note': False, 'nonsense': True, 'tok.qr': 'yes'},
                    ['Corp.Example', 'bad domain!', 'corp.example'])
ok('1 the rules: unknown switches dropped, the rest as they come, domains cleaned',
   'nonsense' not in r['m'] and r['m']['see.settings'] is False and r['m']['tok.qr'] is False and
   r['m']['see.overview'] is True and r['s'] == ['corp.example'] and r['r'] == 'tokenadmin', r)
ok('1 a read-only account has no switches of a token administrator',
   'tok.create' not in m.preview_rules('readonly', {}, ['x.cz'])['m'] and m.preview_rules('readonly', {}, ['x.cz'])['s'] == [])
try:
    m.preview_rules('fulladmin', {}, [])
    ok('1 a full administrator is not a role to look at', False)
except m.ApiError as e:
    ok('1 a full administrator is not a role to look at', e.status == 400)
pv = m.preview_sign(r)
ok('1 signed, and read back as it was', m.preview_open(pv) == r)
raw, sig = pv.split('.')
body = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
body['m']['tok.qr'] = True
forged = base64.urlsafe_b64encode(json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).decode().rstrip('=')
ok('1 changed on its way: refused', m.preview_open(forged + '.' + sig) is None)
ok('1 nonsense: refused', m.preview_open('x') is None and m.preview_open('') is None and m.preview_open('a.b.c') is None)
ok('1 out of time: refused', m.preview_open(m.preview_sign(r, now=time.time() - m.PREVIEW_TTL_S - 5)) is None)

# ---- 2. who may open one ------------------------------------------------------------------------------
ROLE = {'readonly': 0, 'tokenadmin': 1, 'fulladmin': 2}


class H(object):
    def __init__(self, role, body=None, args=None):
        self.role, self._body, self.args = role, body or {}, args or {}
        self.store, self.d, self.reader = st, d, st

    def me(self, role='readonly'):
        if ROLE[self.role] < ROLE[role]:
            raise m.ApiError(403, 'not yours')
        return {'name': 'adm-' + self.role, 'role': self.role}

    def body(self):
        return self._body

    def arg(self, k, default=''):
        return self.args.get(k, default)

    def client_ip(self):
        return '127.0.0.1'


def route(method, path, role='fulladmin', body=None, args=None):
    try:
        return 200, m.ROUTES[(method, path)](H(role, body, args))
    except m.ApiError as e:
        return e.status, {'error': str(e)}


ok('2 a token administrator may not open one', route('POST', '/api/preview', 'tokenadmin',
                                                      {'action': 'open', 'role': 'readonly'})[0] == 403)
c_, x = route('POST', '/api/preview', body={'action': 'open', 'role': 'tokenadmin',
                                             'may': {'see.settings': False, 'view.note': False},
                                             'scope': []})
ok('2 a full administrator opens one: signed, as whom', c_ == 200 and x.get('account') == 'helpdesk.demo'
   and m.preview_open(x.get('pv')), x)
PV = x.get('pv')
ok('2 a window not otp\'s: refused', route('POST', '/api/preview', body={'action': 'get', 'pv': 'x.y',
                                                                          'what': 'status'})[0] == 400)
ok('2 asked while the nodes are apart, all the same', m.split_refuses.__code__ and
   any('/api/preview'.startswith(p.rstrip('/')) or '/api/preview' == p for p in m.SPLIT_FREE))


def get(what, pv=None):
    c_, x = route('POST', '/api/preview', body={'action': 'get', 'pv': pv or PV, 'what': what})
    assert c_ == 200, (c_, x)
    return x['answer']


def post(what, body, pv=None):
    c_, x = route('POST', '/api/preview', body={'action': 'post', 'pv': pv or PV, 'what': what, 'body': body})
    assert c_ == 200, (c_, x)
    return x['answer']


# ---- 3. the copy answers as the role ------------------------------------------------------------------
t0 = time.time()
a = get('whoami')
took = time.time() - t0
ok('3 the copy started and answered (as helpdesk.demo, a token administrator) in good time',
   a['code'] == 200 and a['body']['who']['name'] == 'helpdesk.demo' and a['body']['who']['role'] == 'tokenadmin'
   and took < 30, (a, took))
proc = m.PreviewCopy.proc
ok('3 a process of its own, its folder of its own', proc is not None and proc.pid != os.getpid() and
   m.PreviewCopy.top and os.path.isdir(m.PreviewCopy.top) and not m.PreviewCopy.top.startswith(D))
ok('3 ...with its own database: not this one', not os.path.exists(os.path.join(D, 'otp-practice')) and
   os.path.exists(os.path.join(m.PreviewCopy.top, 'config.json')))
a = get('tokens&q=&state=&kind=&pick=&limit=100&offset=0')
names = [t['name'] for t in a['body'].get('rows', [])]
ok('3 the made-up firm\'s tokens - and none of the real ones', a['code'] == 200 and len(names) >= 20 and
   'jnovak@corp.example' in names and 'real.person@firm.cz' not in names, (a['code'], names[:5]))
ok('3 its tokens in every state', {'active', 'pending', 'disabled'} <= set(t.get('state') for t in a['body']['rows']),
   set(t.get('state') for t in a['body']['rows']))
a = get('settings')
ok('3 a switch off: the Settings refused as they would be', a['code'] == 403 and 'Settings' in a['body'].get('error', ''), a)
a = get('token&name=edvorak%40corp.example')
ok('3 a piece not seen: the note emptied, said which', a['code'] == 200 and 'view.note' in (a['body'].get('hidden') or []), a['body'].get('hidden'))
a = get('dashboard&hours=24')
ok('3 the overview, with sign-ins to draw', a['code'] == 200 and a['body'].get('ok'), str(a)[:200])
a = get('activity&q=&hours=720&result=&kind=&client=&limit=50&offset=0')
ok('3 the log of sign-ins', a['code'] == 200 and a['body'].get('total', 0) > 100, str(a)[:200])
a = get('events&q=&kind=&limit=100&offset=0')
ok('3 the events', a['code'] == 200 and len(a['body'].get('rows', [])) > 10)
a = get('enrolment&q=&step=&since=0&all=1&limit=100&offset=0')
ok('3 the enrolment', a['code'] == 200 and len(a['body'].get('rows', [])) > 5)
a = get('net')
ok('3 the server itself: not part of the copy, said so', a['body'].get('practice') == 'host' and a['body'].get('ok') is False)
a = get('firewall')
ok('3 ...nor its firewall', a['body'].get('practice') == 'host')

# a token administrator for other domains
c_, x = route('POST', '/api/preview', body={'action': 'open', 'role': 'tokenadmin', 'may': {}, 'scope': ['other.example']})
a = post('token', {'action': 'unlock', 'name': 'dhorak@corp.example'}, x['pv'])
# Since 1.0.354 the made-up firm's corp.example stands for the domains set (every token was outside them),
# and partner.example is outside them.
ok('3 the domains of a token administrator: the firm\'s own stand for them', a['code'] == 200, a)
a = post('token', {'action': 'unlock', 'name': 'jdoe@partner.example'}, x['pv'])
ok('3 ...another firm\'s token refused, as it would be', a['code'] == 403 and
   'corp.example' in a['body'].get('error', ''), a)
c_, x = route('POST', '/api/preview', body={'action': 'open', 'role': 'readonly', 'may': {}})
RO = x['pv']
a = get('whoami', RO)
ok('3 read only: as auditor.demo', a['body']['who']['name'] == 'auditor.demo' and a['body']['who']['role'] == 'readonly')

# ---- 4. changes: in the copy only ---------------------------------------------------------------------
a = post('token', {'action': 'disable', 'name': 'jnovak@corp.example'})
ok('4 a token switched off - in the copy', a['code'] == 200 and a['body'].get('ok'), a)
ok('4 ...the copy says so', get('token&name=jnovak%40corp.example')['body']['token']['state'] == 'disabled')
ok('4 ...and the real database has none of it', [r['name'] for r in st.db.rows('SELECT name FROM tokens')] == REAL_TOKENS)
a = post('token', {'action': 'disable', 'name': 'jnovak@corp.example'}, RO)
ok('4 read only may not, in the copy either', a['code'] == 403, a)
a = post('settings', {'changes': {'site_name': 'X'}})
ok('4 a setting: not done, said so', a['body'].get('practice') == 'not_done' and a['body'].get('ok') is False)
a = post('token', {'action': 'mail', 'name': 'pkolar@corp.example'})
ok('4 mail: not done', a['body'].get('practice') == 'not_done')
a = post('token', {'action': 'enroll', 'name': 'new@corp.example', 'kind': 'mail', 'dest': 'x@y.cz'})
ok('4 a token sent by mail: not made', a['body'].get('practice') == 'not_done')
a = post('directories', {'action': 'whois', 'name': 'jnovak'})
ok('4 the directory: not asked', a['body'].get('practice') == 'not_done')
a = post('logout', {})
ok('4 signing out: not done', a['body'].get('practice') == 'not_done')
ok('4 the real settings untouched', m.CONFIG.get('site_name') != 'X')

# ---- 5. the page made for a window ------------------------------------------------------------------
c_, x = route('GET', '/api/preview/boot', args={'pv': PV})
ok('5 the window\'s page: who, and the first status, from the copy', c_ == 200 and x['me']['name'] == 'helpdesk.demo'
   and x['status'] and x['role'] == 'tokenadmin', str(x)[:300])
ok('5 ...for a window otp opened only', route('GET', '/api/preview/boot', args={'pv': 'nope.x'})[0] == 403)

# ---- 6. starting again, ending ----------------------------------------------------------------------
c_, x = route('POST', '/api/preview', body={'action': 'again', 'pv': PV})
top_was = m.PreviewCopy.top
ok('6 start again: the copy ended, its folder gone', c_ == 200 and m.PreviewCopy.proc is None and not
   (top_was and os.path.exists(top_was)))
ok('6 ...and the firm as it was', get('token&name=jnovak%40corp.example')['body']['token']['state'] == 'active')
m.PreviewCopy.proc.kill()
m.PreviewCopy.proc.wait()
ok('6 a copy that ended is started again by itself', get('whoami')['code'] == 200)
env = {'PATH': os.environ['PATH'], 'OTP_STATE': D}
p = subprocess.run([sys.executable, '-I', '-c', 'import sys; sys.path.insert(0, %r); sys.argv = ["otp"]; import otp; '
                    'otp.preview_copy_main()' % V], env=env, capture_output=True, text=True, timeout=60, input='')
ok('6 the copy\'s process will not run on a real state folder', p.returncode == 2 and 'only as otp starts it' in p.stderr,
   (p.returncode, p.stderr[-300:]))
m.PreviewCopy.restart()

# ---- 7. the pages ----------------------------------------------------------------------------------
web = V + '/web'
idx = open(web + '/admin/index.php').read()
core = open(web + '/assets/core.js').read()
adm = open(web + '/assets/admin.js').read()
css = open(web + '/assets/otp.css').read()
ok('7 the page of a window: nothing over the network, framed by these pages only',
   "connect-src 'none'" in idx and "frame-ancestors 'self'" in idx and "form-action 'none'" in idx)
ok('7 ...who it is from the copy, never this sign-in; no cookie, no PHP safety', "'/api/preview/boot?'" in idx and
   '$me      = $pv_boot ? $pv_boot[\'me\'] : otp_whoami();' in idx and '!$pv_boot && ($_COOKIE' in idx and
   '(!$pv_boot && ($me[\'role\']' in idx)
ok('7 /api/preview reached through the pages', "'preview' => '/api/preview'" in idx)
ok('7 the window\'s pages ask the page around them', 'if (window.OTP_PREVIEW) return pvApi(what, body, ctl);' in core
   and "window.parent.postMessage({otpPv: 'ask'" in core and 'e.source !== window.parent' in core)
ok('7 the frame sandboxed: scripts only', "f.setAttribute('sandbox', 'allow-scripts');" in adm and
   'e.source !== PVW.frame.contentWindow' in adm)
ok('7 downloads and uploads stay in', adm.count("pvGo('?api=") == 5 and "window.location.href = '?api=" not in adm and
   'if (window.OTP_PREVIEW) { var pe = new Error(PV_NOT_DONE)' in adm)
ok('7 the window and its button', "cmdButton('Open as this role', 'eye'" in adm and '.pvw-back{' in css and '.toast.practice' in css)
cs = json.load(open(V + '/web/lang/cs.json'))
src = {v['source']: v.get('target', v.get('cs', '')) for v in cs['strings'].values()}
miss = [w for w in ('Open as this role', 'Practice copy · nothing is saved', 'The pages as this role sees them',
                    'Not done in the practice copy - nothing was changed.', 'Start again') if w not in src]
ok('7 in Czech too', not miss, miss)

print('ALL %d / %d' % (sum(R), len(R)))
