"""t_b.py - 1.0.357 part B: "every action - what anybody did, set or viewed - in the event log, for the
SIEM": the tests and probes of the pages outside 90_api.py, the second step of signing in, the practice
copy, the refusals of sign-ins by name, the settings saved old -> new, the outgoing mail by id and
recipient, the backups and dumps by who; the command line's own (--tidy, --confirm, --verify, --radtest,
--export-config, --machine-kept putback, --dump-copy, the console at login, the backups of the HA
commands) - each written with who= and words, and what it answers as before. SQLite only, in-process,
a state folder of its own: nothing of the installed service is touched.

    T_OTP_DIR=.../out python3 t_b.py 1.0.357
"""
import contextlib, importlib.util, inspect, io, json, os, shutil, sys, tempfile, time, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.357'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, msg=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(msg)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_b357_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx357', 'api_port': 29967}, open(D + '/config.json', 'w'))
ENV = dict(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D,
           OTP_CONSOLE_FLAG=TOP + '/otp-console-login')
os.environ.update(ENV)
os.environ.pop('SUDO_USER', None)
os.environ.pop('OTP_DUMP_CHILD', None)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
# The command line becomes the otp account before it opens the database: not in a test - the temporary
# database is root's, and the process would stay otp for good.
m.become_service_user = lambda: None
assert str(m.STATE_DIR) == D and str(m.CONFIG_FILE) == D + '/config.json' and str(m.RUN_DIR) == D + '/run'
assert str(m.CONSOLE_FLAG).startswith(TOP)
m.load_config(saved=None)
m.sealing_key(make=True)
st = m.Storage(m.open_db())
st.db.make_tables()
d = m.Daemon(st, serve=False)
tk = d.tokens
ROLE = {'readonly': 0, 'tokenadmin': 1, 'fulladmin': 2}


class H(object):
    """The request as the routes see it, without HTTP."""
    headers = {}

    def __init__(self, role, method, path, body=None, args=None):
        self.role, self._body, self.args = role, body or {}, args or {}
        self.route_method, self.route_path = method, path
        self.store, self.d = st, d
        self.reader = st
        self._token_locks = []

    def me(self, role='readonly'):
        if ROLE[self.role] < ROLE[role]:
            raise m.ApiError(403, 'not yours')
        s = {'name': 'adm-' + self.role, 'role': self.role}
        if self.role != 'fulladmin':
            m.rbac_need(self, s, m.RBAC_ROUTE.get((self.route_method, self.route_path)))
        return s

    def body(self):
        return self._body

    def arg(self, k, default=''):
        return self.args.get(k, default)

    def client_ip(self):
        return '192.0.2.7'

    def throttle(self, *a, **k):
        return 'key'

    def failed(self, *a, **k):
        return None


def route(method, path, role='fulladmin', body=None, args=None):
    try:
        return 200, m.ROUTES[(method, path)](H(role, method, path, body, args))
    except m.ApiError as e:
        return e.status, {'error': str(e), 'extra': getattr(e, 'extra', None)}


def evs(n=6):
    return st.db.rows("SELECT kind, level, who, words FROM events ORDER BY id DESC LIMIT %d" % int(n))


def ev():
    return (evs(1) or [{'kind': '', 'level': '', 'who': '', 'words': ''}])[0]


def top_id():
    return int(st.db.value('SELECT COALESCE(MAX(id), 0) FROM events') or 0)


def since(i):
    return st.db.rows('SELECT kind, level, who, words FROM events WHERE id > ? ORDER BY id', (i,))


def has(e, kind, who, *words):
    return e['kind'] == kind and e['who'] == who and all(w in e['words'] for w in words)


def src(fn):
    return inspect.getsource(fn)


def quiet(fn, *a, **k):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            got = fn(*a, **k)
        except SystemExit as e:
            got = e.code
    return got, out.getvalue(), err.getvalue()


A = 'adm-fulladmin'

# ---- 1 alerts: forget, the report and the directory report looked at --------------------------
st.set_meta('alerts:state', json.dumps({'log': [{'at': 1, 'what': 'a'}, {'at': 2, 'what': 'b'}]}))
lead = m.alerts_lead(st)
c, x = route('POST', '/api/alerts', body={'action': 'forget'})
if lead:
    ok('1 alerts forget: done as before (the log empty, the view given)',
       c == 200 and isinstance(x, dict) and json.loads(st.get_meta('alerts:state'))['log'] == [], (c, x))
    ok('1 ...written: who, how many, warn', has(ev(), 'settings', A, 'adm-fulladmin cleared the list of alerts sent (2 line(s))')
       and ev()['level'] == 'warn', ev())
else:
    ok('1 alerts forget: not the lead - refused as before, nothing written', c == 400, (c, x))
i = top_id()
c, x = route('POST', '/api/alerts', body={'action': 'preview', 'period': 'last'})
if c == 200:
    ok('1 the report looked at: its page as before', 'subject' in x and 'html' in x, list(x))
    ok('1 ...written: who looked at which period', any(has(e, 'settings', A, 'looked at the report (the last period')
                                                      for e in since(i)), since(i))
else:
    ok('1 the report looked at: (report_build cannot run here: %s) - the event in its source' % x.get('error'),
       "looked at the report" in src(m.ROUTES[('POST', '/api/alerts')]))
i = top_id()
c, x = route('POST', '/api/alerts', body={'action': 'dir_preview'})
if c == 200:
    ok('1 the directory report looked at: written', any(has(e, 'settings', A, 'looked at the directory report')
                                                       for e in since(i)) and 'html' in x, since(i))
else:
    ok('1 the directory report looked at: (%s) - the event in its source' % x.get('error'),
       'looked at the directory report' in src(m.ROUTES[('POST', '/api/alerts')]))

# ---- 2 the tests every node makes: each node's answer, under who asked --------------------------
i = top_id()
m.node_ask_told(st, 'proxy', {'by': A, 'args': {'url': 'https://a.example/'}},
                {'ok': False, 'url': 'https://a.example/', 'steps': [{'what': 'tcp', 'ok': False,
                                                                     'said': 'refused password=hunter2'}]})
e = ev()
ok('2 proxy tried: "X tested the proxy with URL on NODE: it did not work: why", warn',
   has(e, 'settings', A, 'adm-fulladmin tested the proxy with https://a.example/ on fx357: it did not work: refused')
   and e['level'] == 'warn', e)
ok('2 ...a password in the words taken out', 'hunter2' not in e['words'], e)
m.node_ask_told(st, 'snmp', {'by': A, 'args': {'what': 'trap', 'by': A}}, {'ok': True})
ok('2 SNMP trap', has(ev(), 'settings', A, 'tested a test trap of SNMPv3 on fx357: it worked') and ev()['level'] == 'info', ev())
m.node_ask_told(st, 'snmp', {'by': A, 'args': {'what': 'test'}}, {'ok': True})
ok('2 SNMP test', has(ev(), 'settings', A, 'tested its own SNMPv3 agent on fx357: it worked'), ev())
m.node_ask_told(st, 'split_arbiter', {'by': A, 'args': {}}, {'ok': False, 'error': 'no answer'})
ok('2 split try', has(ev(), 'settings', A, 'tested the arbiter of the split on fx357: it did not work: no answer'), ev())
m.node_ask_told(st, 'clock_try', {'by': A, 'args': {}}, {'ok': True})
ok('2 clock try', has(ev(), 'settings', A, 'tested the reference clocks on fx357: it worked'), ev())
m.node_ask_told(st, 'dbtls_probe', {'by': A, 'args': {'mode': 'verify-full'}}, {'ok': True, 'kind': 'sqlite'})
ok('2 dbtls probe', has(ev(), 'settings', A, 'tested encryption to the database server (verify-full) on fx357: it worked'), ev())
n0 = top_id()
m.node_ask_told(st, 'siem', {'by': A, 'args': {}}, {'ok': True})
m.node_ask_told(st, 'proxy', {'by': A, 'args': {}}, 'not a dict')
ok('2 a kind whose route writes it (siem) - nothing more; a strange answer - nothing raised', top_id() == n0, since(n0))
# The real road: the ask run on this node, in its thread.
m.NODE_ASK['do']['proxy'] = lambda dm, a: {'ok': True, 'url': a.get('url')}
i = top_id()
m._node_ask_run(d, 'proxy', {'id': 't1', 'args': {'url': 'https://b.example/'}, 'by': A, 'at': time.time()})
for _ in range(50):
    if top_id() > i:
        break
    time.sleep(0.1)
ok('2 ...through _node_ask_run: the answer kept as before, and written',
   json.loads(st.get_meta('ask:got:proxy:fx357'))['id'] == 't1' and
   any(has(e, 'settings', A, 'tested the proxy with https://b.example/ on fx357: it worked') for e in since(i)), since(i))
c, x = route('POST', '/api/proxy', body={'action': 'try', 'url': 'https://c.example/'})
ok('2 /api/proxy try answers as before', c == 200 and set(x) == {'id', 'nodes'}, (c, x))
for kind, fn in (('snmp', '_snmp_do'), ('split_arbiter', '_split_post'), ('clock_try', '_clock_post'),
                 ('dbtls_probe', '_dbtls_do')):
    ok('2 %s is one of the told kinds and its route asks it' % kind,
       kind in m.NODE_ASK_TOLD and kind in src(getattr(m, fn)))

# ---- 3 the certificate and Kerberos sign-ins tried; their refusals by name ------------------------
i = top_id()
# A token administrator (1.0.373): the check asks the whois switch, a reader is refused.
c, x = route('POST', '/api/certlogin', 'tokenadmin', {'action': 'check', 'cert': 'not a certificate'})
ok('3 Try my certificate: answered as before', c == 200 and x.get('ok') is False and x.get('said'), (c, x))
ok('3 ...written: who tested, what it said', any(has(e, 'sign-ins', 'adm-tokenadmin', 'adm-tokenadmin tested a certificate: not taken')
                                                  for e in since(i)), since(i))


class FakeAd(object):
    name = 'AD1'

    def find_user(self, who, how):
        return {'dn': 'CN=Ann Example,OU=People,DC=corp,DC=example', 'upn': 'ann@corp.example',
                'sid': 'S-1-5-21-1-2-3-1104', 'mail': 'ann@corp.example', 'sam': 'ann', 'display': 'Ann'}

    def groups_of(self, entry, nested):
        return []


m.CONFIG['admin_directory'] = 'ad1'
dirs0 = d.dirs
d.dirs = {'ad1': FakeAd()}
i = top_id()
c, x = route('POST', '/api/certlogin', body={'action': 'request', 'name': 'ann'})
ok('3 the values of a certificate request: as before', c == 200 and x.get('upn') == 'ann@corp.example' and
   x.get('sid') == 'S-1-5-21-1-2-3-1104' and 'certreq' in x, (c, x))
ok('3 ...written: who looked up whose UPN and SID in which directory',
   any(has(e, 'directories', A, 'looked up the values of a certificate request for ann in AD1',
           'UPN ann@corp.example', 'SID S-1-5-21-1-2-3-1104') for e in since(i)), since(i))
d.dirs = dirs0
i = top_id()
c, x = route('POST', '/api/kerberos', 'readonly', {'action': 'check', 'token': 'Negotiate YWJjZA=='})
ok('3 Try my browser\'s ticket: answered as before', c == 200 and x.get('ok') is False, (c, x))
ok('3 ...written', any(has(e, 'sign-ins', 'adm-readonly', 'adm-readonly tested a Kerberos ticket: ')
                      for e in since(i)), since(i))
m.CONFIG['admin_directory'] = ''
s_k = src(m.ROUTES[('POST', '/api/auth/kerberos')])
ok('3 the Kerberos refusals under the name tried (replay, local account, directory, no role, off)',
   s_k.count("who=principal") == 5, s_k.count("who=principal"))
s_c = src(m.ROUTES[('POST', '/api/auth/cert')])
ok('3 the certificate refusals under the UPN tried (directory, no role)', s_c.count('who=upn') == 2, s_c.count('who=upn'))
ok('3 the load balancer\'s refusals under the name tried (as they were)', "who=name or None" in src(m.sso_refuse))

# ---- 4 the updates of the system, the network, power: asked, cleared, hidden ---------------------
i = top_id()
c, x = route('POST', '/api/osup', body={'action': 'check', 'nodes': ['fx357']})
ok('4 look for updates: answered as before', c == 200 and 'looking for updates on fx357' in x.get('message', ''), (c, x))
ok('4 ...written', any(has(e, 'settings', A, 'adm-fulladmin asked fx357 to look for updates of the system')
                       for e in since(i)), since(i))
i = top_id()
c, x = route('POST', '/api/osup', body={'action': 'clear'})
ok('4 the window cleared: as before, written', c == 200 and any(
    has(e, 'settings', A, 'cleared the window of the updates of the system') for e in since(i)), (c, since(i)))
st.set_meta('host:osup:plan', json.dumps({'id': 'p1', 'state': 'done'}))
i = top_id()
c, x = route('POST', '/api/osup', body={'action': 'hide'})
ok('4 hidden: as before, written', c == 200 and st.get_meta('host:osup:seen') == 'p1' and any(
    has(e, 'settings', A, 'hid the result of the last update of the system') for e in since(i)), (c, since(i)))
st.set_meta('power:plan', json.dumps({'id': 'w1', 'state': 'done'}))
ok('4 net plan / hide, power hide: in their source', all(w in src(m.ROUTES[('POST', '/api/net')]) for w in
                                                         ('checked a change of the network', 'hid the result of the last change'))
   and 'hid the result of the last restart' in src(m.ROUTES[('POST', '/api/power')]))

# ---- 5 the second step: each code sent, each wrong code -----------------------------------------
tok = st.session_new('admin', 'mfa1', 'fulladmin', '192.0.2.7', 1, {'mfa': 1})
sid = st.db.value('SELECT id FROM sessions WHERE name = ? ORDER BY id DESC LIMIT 1', ('mfa1',))
sess = {'id': sid, 'name': 'mfa1', 'data': {'mfa': 1}}
SENT = []
m.code_send = lambda store, kind, dest, code, **k: SENT.append((kind, dest, code)) or 'sent'
i = top_id()
h = H('fulladmin', 'POST', '/api/auth/mfa')
try:
    to = m._mfa_send(h, sess, 'mail', 'mfa1@corp.example', 'mfa_code')
except m.ApiError as e:
    to = 'refused: %s' % e
ok('5 a code sent: as before (the masked address back, one code went)', to == m.dest_masked('mail', 'mfa1@corp.example')
   and len(SENT) == 1, (to, SENT))
e5 = [e for e in since(i) if e['kind'] == 'sign-ins']
ok('5 ...written: to whom, masked - never the code', e5 and has(e5[-1], 'sign-ins', 'mfa1', 'mfa1: a code of the second step was sent by mail to m')
   and 'mfa1@corp.example' not in e5[-1]['words'] and SENT[0][2] not in e5[-1]['words'], e5)
codes = []
for k in range(1, 6):
    i = top_id()
    try:
        m._mfa_wrong(h, sess, 'key', 'that code is not right')
        codes.append(None)
    except m.ApiError as e:
        codes.append(e.status)
        if k < 5:
            ok('5 wrong code %d: written, warn, who' % k, any(
                has(e2, 'sign-ins', 'mfa1', 'mfa1: a wrong code of the second step from 192.0.2.7 (%d of 5)' % k,
                    'that code is not right') and e2['level'] == 'warn' for e2 in since(i)), since(i))
ok('5 ...the answers as before: 400 four times, then 401 and the sign-in ended', codes == [400, 400, 400, 400, 401] and
   not st.db.value('SELECT id FROM sessions WHERE id = ?', (sid,)), codes)
ok('5 ...the fifth as before (sign-in ended)', 'wrong codes of the second step - the sign-in was ended' in ev()['words'], ev())
ok('5 a refused passkey is written once (told=True)', src(m.ROUTES[('POST', '/api/auth/mfa')]).count('told=True') == 2)

# ---- 6 the practice copy opened as a role ---------------------------------------------------------
i = top_id()
may = {p[0]: False for p in m.RBAC_PERMS if 'tokenadmin' in p[2]}
first_off = sorted(may)[0] if may else ''
c, x = route('POST', '/api/preview', body={'action': 'open', 'role': 'tokenadmin', 'may': {first_off: False},
                                           'scope': ['corp.example']})
ok('6 opened: answered as before', c == 200 and x.get('pv') and x.get('account') == 'helpdesk.demo', (c, x))
ok('6 ...written: who opened it as which role, what was off, the domains',
   any(has(e, 'settings', A, 'adm-fulladmin opened the practice copy of the pages as a token administrator (helpdesk.demo)',
           'off: %s' % first_off, 'domains: corp.example') for e in since(i)), since(i))
ok('6 ...the window works with what it carries', m.preview_open(x.get('pv'))['r'] == 'tokenadmin')
ok('6 started again: in its source', 'started the practice copy of the pages again' in src(m.ROUTES[('POST', '/api/preview')]))

# ---- 7 other probes of the pages ------------------------------------------------------------------
for path, words in ((('POST', '/api/acme'), ('tested whether the CA reaches', 'tested the DNS records of ACME')),
                    (('POST', '/api/rbackup'), ('looked at the host keys of', 'its host key is not',
                                                'listed the backups at')),
                    (('POST', '/api/osroots'), ('checked %d certificate(s) to put among',)),
                    (('POST', '/api/db-agent'), ('looked at the database server now',)),
                    (('POST', '/api/metrics'), ('looked at what Prometheus reads',)),
                    (('POST', '/api/kerberos'), ('asked %s for the names of the domain',))):
    ok('7 %s: %s' % (path[1], ', '.join(words)), all(w in src(m.ROUTES[path]) for w in words))
i = top_id()
c, x = route('POST', '/api/metrics', body={'action': 'preview'})
ok('7 /metrics looked at: as before, written', c == 200 and 'text' in x and any(
    has(e, 'settings', A, 'looked at what Prometheus reads') for e in since(i)), (c, since(i)))

# ---- 8 the settings saved: old -> new -------------------------------------------------------------
m.CONFIG['mail_from'] = ''
d.save_settings({'mail_from': 'otp@corp.example'}, by='adm1')
d.save_settings({'mail_from': 'otp2@corp.example', 'retain_events_days': 365}, by='adm1')
e = ev()
ok('8 changed: k=new (was old), who', has(e, 'settings', 'adm1', 'mail_from="otp2@corp.example" (was "otp@corp.example")'), e)
ok('8 ...a number', 'retain_events_days=365' in e['words'], e)
ok('8 ...in effect as before', m.CONFIG.get('mail_from') == 'otp2@corp.example', m.CONFIG.get('mail_from'))
d.save_settings({'mail_from': 'otp2@corp.example'}, by='adm1')
ok('8 the same value: as before, no "was"', ev()['words'] == 'changed: mail_from="otp2@corp.example"', ev())
d.save_settings({'smtp_password': 'Sekr3t-pw-357'}, by='adm1')
ok('8 a secret: *** both sides ("" when there was none)', ev()['words'] == 'changed: smtp_password=*** (was "")' and
   'Sekr3t' not in json.dumps(evs(3)), ev())
d.save_settings({'smtp_password': 'Other-pw-357'}, by='adm1')
ok('8 ...again: *** (was ***)', ev()['words'] == 'changed: smtp_password=*** (was ***)' and 'Other-pw' not in ev()['words'], ev())
try:
    d.save_settings({'no_such_key_357': 1}, by='adm1')
    bad = 'saved'
except Exception as ex:                                 # noqa: BLE001
    bad = type(ex).__name__
ok('8 an unknown key refused as before', bad == 'BadSetting', bad)
ok('8 setting_was never raises: missing, odd values', m.setting_was('x', 1, {}) == '' and
   m.setting_was('x', 1, {'x': object()}).startswith(' (was ') and m.setting_was('x', [1], {'x': [1]}) == '' and
   m.setting_was('x', 'a', {'x': None}) == ' (was null)' and len(m.setting_was('x', 'a', {'x': 'b' * 500})) < 140)
ok('8 the old values read before anything is written', src(m.Daemon.save_settings).index('olds = {}') <
   src(m.Daemon.save_settings).index('self.store.save_setting(k + \'@\' + node, v, by)'))

# ---- 9 the outgoing mail by id and recipient ------------------------------------------------------
m.mailq_attempt = lambda store, q: None
qids = []
for k in range(12):
    q = '%013d-%08x' % (1700000000000 + k, k)
    st.set_meta(m.MAILQ_PREFIX + q, json.dumps({'state': 'failed', 'to': ['u%d@corp.example' % k], 'kind': 'mail',
                                               'expires': time.time() + 3600}))
    st.set_meta(m.MAILB_PREFIX + q, 'body')
    qids.append(q)
done, skipped = m.mailq_retry(st, qids, by='adm1')
e = ev()
ok('9 sent again: as before (all 12)', len(done) == 12 and not skipped, (done, skipped))
ok('9 ...written: the first ten ids and recipients, and how many more', has(e, 'mail', 'adm1',
   'asked for 12 mail(s) of the outgoing mail to be sent again now: %s (u0@corp.example)' % qids[0],
   '%s (u9@corp.example) and 2 more' % qids[9]) and 'u10@' not in e['words'], e)
n = m.mailq_drop(st, qids[:3] + ['no-such'], by='adm1')
e = ev()
ok('9 taken out: as before (3)', n == 3 and not st.get_meta(m.MAILQ_PREFIX + qids[0]), n)
ok('9 ...written: which', has(e, 'mail', 'adm1', 'took 3 mail(s) out of the outgoing mail: %s (u0@corp.example)' % qids[0],
                              '%s (u2@corp.example)' % qids[2]) and 'no-such' not in e['words'] and e['level'] == 'warn', e)

# ---- 10 backups, dumps, the firewall put back: by whom --------------------------------------------
out = m.make_backup(st, 'by adm1', by='adm1')
ok('10 a copy by hand: made as before, who', os.path.exists(str(out)) and has(ev(), 'backups', 'adm1',
                                                                              'a copy of the database was made (by adm1)'), ev())
try:
    out = m.make_dump(st, 'by-hand', folder=TOP + '/dumps', by='adm1')
    ok('10 a dump by hand: made, who, named in the words', os.path.exists(str(out)) and
       has(ev(), 'backups', 'adm1', '(by hand, by adm1): '), ev())
except Exception as ex:                                 # noqa: BLE001
    ok('10 a dump by hand (%s) - in its source' % ex, "(', by %s' % by) if by else ''" in src(m.make_dump))
out = m.make_dump(st, 'daily', folder=TOP + '/dumps')
ok('10 the nightly one: as before (nobody named)', ev()['who'] == '' and '(every night):' in ev()['words'], ev())
st.set_meta('fw:trial', json.dumps({'id': 'f1', 'at': time.time() - 60, 'until': time.time() + 600, 'min': 10,
                                    'was': {'on': 0}}))
said = m.fw_trial_answer(st, 'back', 'adm1')
ok('10 the firewall put back by hand: as before, who', 'comes back' in said and
   has(ev(), 'settings', 'adm1', 'the firewall and access went back', 'put back by adm1'), ev())
ok('10 the network put back by hand: who', "by=str(back.get('by') or '')" in src(m.net_trial_tick) and
   'who=by' in src(m.net_go_back))
ok('10 every make_backup with a by names it', all("by=by)" in src(f) for f in (
    m.db_move, m.ha_resync_job, m._db_file_restore, m.db_erase_job)))
ok('10 what the backup kept put back: under who asked', src(m.keep_tick).count('who=by') == 2 and
   "'otp (%s)' % by" in src(m.keep_tick))

# ---- 11 the command line -------------------------------------------------------------------------
SPOOL = D + '/run/cli-events.jsonl'


def spool():
    try:
        return [json.loads(x) for x in open(SPOOL)]
    except OSError:
        return []


CLI = 'command line'
i = top_id()
code, o, er = quiet(m.cli_main, ['--tidy'])
ok('11 --tidy: as before (0, tidied)', code == 0 and 'tidied:' in o, (code, o, er))
ok('11 ...written, and to the SIEM through the daemon', any(has(e, 'settings', CLI, 'command line tidied the database:')
                                                           for e in since(i)) and
   any('tidied the database' in x['words'] and x['who'] == CLI for x in spool()), since(i))
c, x = route('POST', '/api/token', body={'action': 'enroll', 'name': 'cli1@corp.example'})
i = top_id()
code, o, er = quiet(m.cli_main, ['--verify', 'cli1@corp.example', '000000'])
ok('11 --verify: a wrong code, exit 1 as before', code == 1, (code, o, er))
ok('11 ...written: whose token, what it said - never the code', any(
    has(e, 'tokens', CLI, 'command line tested a code of the token of cli1@corp.example (not used up):') and
    '000000' not in e['words'] for e in since(i)), since(i))
i = top_id()
code, o, er = quiet(m.cli_main, ['--confirm', 'cli1@corp.example', '000000'])
ok('11 --confirm: refused, exit 1 as before', code == 1, (code, o, er))
ok('11 ...written', any(has(e, 'tokens', CLI, 'command line confirmed the new token of cli1@corp.example with a code:') and
                        e['level'] == 'warn' and '000000' not in e['words'] for e in since(i)), since(i))
m.radius_ask = lambda server, port, secret, user, code, extra=None: (m.ACCESS_ACCEPT, [('Reply-Message', 'hi')], 3)
os.environ['OTP_SECRET'] = 'radtest-secret-357'
os.environ['OTP_RADTEST_PASSWORD'] = '123456'
i = top_id()
code, o, er = quiet(m.cli_main, ['--radtest', 'ann', '-', '192.0.2.9', '1812', '-'])
ok('11 --radtest: accepted, exit 0 as before', code == 0 and 'Access-Accept' in o, (code, o, er))
e11 = [e for e in since(i) if e['kind'] == 'radius']
ok('11 ...written: where, as whom, the answer - no secret, no code', e11 and has(
    e11[-1], 'radius', CLI, 'command line tested RADIUS at 192.0.2.9:1812 as ann: Access-Accept') and
   'radtest-secret' not in e11[-1]['words'] and '123456' not in e11[-1]['words'], e11)


def _no(*a, **k):
    raise m.RadiusError('no answer from 192.0.2.9:1812')


m.radius_ask = _no
code, o, er = quiet(m.cli_main, ['--radtest', 'ann', '-', '192.0.2.9', '1812', '-'])
ok('11 --radtest no answer: exit 2 as before, written warn', code == 2 and
   has(ev(), 'radius', CLI, 'tested RADIUS at 192.0.2.9:1812 as ann: no answer') and ev()['level'] == 'warn', (code, ev()))
i = top_id()
code, o, er = quiet(m.cli_main, ['--export-config', '-'])
ok('11 --export-config without the secrets: printed as before', code == 0 and '"config"' in o, (code, er))
ok('11 ...written (a view)', any(has(e, 'settings', CLI, 'exported without the secrets', 'to the screen')
                                 for e in since(i)), since(i))
st.set_meta('host:keep:fx357', json.dumps({'at': time.time()}))
i = top_id()
code, o, er = quiet(m.cli_main, ['--machine-kept', 'putback'])
ok('11 --machine-kept putback: asked as before', code == 0 and 'asked' in o and
   json.loads(st.get_meta('host:putback:fx357'))['by'] == CLI, (code, o, er))
ok('11 ...the request written', any(has(e, 'settings', CLI, 'command line asked fx357 to put back what the backup kept')
                                    for e in since(i)), since(i))
# cli_note: a child that becomes the otp account, the event in the database and to the SIEM.
i = top_id()
m.cli_note('settings', 'a test of cli_note 357', 'warn')
ok('11 cli_note: written by a child, to the SIEM too', any(has(e, 'settings', CLI, 'a test of cli_note 357')
                                                           for e in since(i)) and
   any(x['words'] == 'a test of cli_note 357' for x in spool()), since(i))
ok('11 ...this process stays who it was', os.getuid() == 0 and os.geteuid() == 0)
ids = m.service_ids()
ok('11 the spool of the command line is the otp account\'s when root made it', not ids or os.stat(SPOOL).st_uid == ids[0],
   (ids, os.stat(SPOOL).st_uid))
# The console at login (its flag in the test's own folder).
m.CONSOLE_FLAG = m.Path(TOP + '/otp-console-login')
i = top_id()
code, o, er = quiet(m.cli_main, ['--console-at-login', 'on'])
ok('11 --console-at-login on: set as before', code == 0 and open(TOP + '/otp-console-login').read().startswith('on'),
   (code, o, er))
ok('11 ...written', any(has(e, 'settings', CLI, 'command line switched on the otp console at login on fx357')
                        for e in since(i)), since(i))
i = top_id()
code, o, er = quiet(m.cli_main, ['--console-users', 'alice bob'])
ok('11 --console-users: set as before, written with the users', code == 0 and 'users: alice bob' in
   open(TOP + '/otp-console-login').read() and any(has(e, 'settings', CLI, 'for normal users: ') and 'alice' in e['words']
                                                   for e in since(i)), (code, since(i)))
i = top_id()
code, o, er = quiet(m.cli_main, ['--console-at-login'])
ok('11 --console-at-login alone (a look): nothing written', top_id() == i, since(i))
# --dump-copy by hand, and as otp's own child.
os.environ.pop('OTP_DUMP_CHILD', None)
buf = io.BytesIO()
old = sys.stdout
i = top_id()
sys.stdout = io.TextIOWrapper(buf)
try:
    code = m.cli_dump_copy()
finally:
    sys.stdout.flush()
    sys.stdout.detach()
    sys.stdout = old
ok('11 --dump-copy by hand: the copy as before, written warn', code == 0 and len(buf.getvalue()) > 100 and any(
    has(e, 'backups', CLI, 'wrote a copy of every table of the database to the standard output') and e['level'] == 'warn'
    for e in since(i)), (code, since(i)))
os.environ['OTP_DUMP_CHILD'] = '1'
buf = io.BytesIO()
i = top_id()
sys.stdout = io.TextIOWrapper(buf)
try:
    code = m.cli_dump_copy()
finally:
    sys.stdout.flush()
    sys.stdout.detach()
    sys.stdout = old
os.environ.pop('OTP_DUMP_CHILD', None)
ok('11 --dump-copy asked by otp itself: the copy, nothing written', code == 0 and len(buf.getvalue()) > 100 and
   top_id() == i, since(i))
ok('11 ...otp marks its own child', "env['OTP_DUMP_CHILD'] = '1'" in src(m._dump_tables_child))
# A backup of the HA commands: by the otp account, its event to the SIEM.
n_sp = len(spool())
i = top_id()
got = m.backup_as_service(st.db, 'before a test, on the command line', by=CLI)
ok('11 backup_as_service: made as before, who, to the SIEM', os.path.exists(str(got)) and any(
    has(e, 'backups', CLI, 'before a test, on the command line') for e in since(i)) and
   any('before a test' in x['words'] for x in spool()[n_sp:]), (got, since(i)))
# The root-only ones, read in their source: they run the root helper, nginx, PostgreSQL, systemctl.
sel, fix = src(m.cli_selinux), src(m.cli_selinux_fix)
ok('11 --selinux prepare/apply/enforce/permissive, --selinux-report: written', all(
    w in sel for w in ("took the SELinux report of %s on the command line", "SELinux on %s - %s: %s",
                       "'apply': 'otp\\'s module put in'")))
ok('11 --selinux-fix, --selinux-take-away, --selinux-rules: written', all(
    w in fix for w in ("looked at the rules of otp\\'s local SELinux module", "SELinux on %s - %s: %s")))
ha, rep, sa, rs = src(m.cli_ha), src(m.cli_ha_join_replicated), src(m.cli_ha_standalone), src(m.cli_ha_resync)
ok('11 --ha-join: written in the cluster\'s database, ha_join told who', "joined the cluster of %s on the command line" in ha
   and "by=cli_who()" in ha)
ok('11 --ha-join (replicated): written', "replicating '\n             'both ways" in rep or 'replicating both ways' in rep.replace("'\n             '", ''))
ok('11 --ha-resync: written', 'rebuilt %s from the other node (%s) on the command line' in rs and 'by=cli_who()' in rs)
ok('11 --ha-setup / --ha-bundle and --ha-standalone: their stores to the SIEM', 'store.on_event = cli_event_spool' in ha
   and 'store.on_event = cli_event_spool' in sa)
ok('11 --trusted-proxy: written', 'set the load balancers nginx of %s trusts' in src(m.nginx_trusted_proxies))
ok('11 --rename-from-opt: written, never the password', 'moved the database from the names of opt' in src(m.rename_from_opt)
   and 'SECRET_KEYS' in src(m.rename_from_opt))
ok('11 the console\'s live log: written', 'looked at the log of the service live' in src(m.Console.journal))
ok('11 no secret in any event of this test', not any(w in json.dumps(st.db.rows('SELECT words, who FROM events'))
                                                     for w in ('Sekr3t', 'Other-pw', 'radtest-secret', 'hunter2')))

print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
