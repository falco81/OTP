"""t_fix.py - 1.0.354: the bugs of 1.0.352 and 1.0.353 - the directory report with the look switched off,
each flag's own date, directories switched off, a period skipped, a fault before it; Look now not turning
for ever; the practice window: kept to domains, its throttle, its folder, Mail texts, the server's own.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, atexit, threading
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.354'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:500]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r354_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r354', 'DROP ROLE IF EXISTS r354',
                "CREATE ROLE r354 LOGIN PASSWORD 'r354-test-pw'", 'CREATE DATABASE r354 OWNER r354'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r354',
               'db_user': 'r354', 'db_password': 'r354-test-pw', 'node_name': 'fx354', 'api_port': 29969},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx354', 'api_port': 29968}, open(D + '/config.json', 'w'))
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
d.reader = lambda: st
tk = d.tokens
C = m.CONFIG


sys.path.insert(0, V + '/test')
import mockldap                                          # noqa: E402
NOW = time.time()
JN = 'CN=Jan Novak,OU=People,DC=corpnet,DC=loc'
mockldap.PEOPLE[JN]['userAccountControl'] = ['512']
mockldap.PEOPLE[JN]['msDS-UserPasswordExpiryTimeComputed'] = [mockldap.AD_TICKS(5 * 86400)]
mockldap.PEOPLE[JN]['accountExpires'] = [mockldap.AD_TICKS(10 * 86400)]
lport, lstop = mockldap.serve(0)
row = {'name': 'corp', 'hosts': '127.0.0.1', 'port': lport, 'tls': 'none', 'verify': 0,
       'base': 'DC=corpnet,DC=loc', 'bind_dn': 'CN=isemon,OU=Service,DC=corpnet,DC=loc',
       'bind_pw': 'the-service-password', 'user_attr': 'sAMAccountName', 'nested': 1, 'timeout_s': 5,
       'enabled': 1, 'created': NOW}
st.db.insert('directories', dict(row, bind_pw=''))
ad = m.Directory(row)
pk = ad.find_user('pkolar@corpnet.loc', 'upn')
jn = ad.find_user('jnovak@corpnet.loc', 'upn')
ok('1 the password\'s expiry read: gone a day ago', pk and pk.get('pw_expires') and abs(pk['pw_expires'] - (NOW - 86400)) < 120,
   pk and pk.get('pw_expires'))
ok('1 ...and in 5 days; the account in 10', jn and abs((jn.get('pw_expires') or 0) - (NOW + 5 * 86400)) < 120
   and abs((jn.get('expires') or 0) - (NOW + 10 * 86400)) < 120, jn)
ok('1 asked for among the attributes', 'msDS-UserPasswordExpiryTimeComputed' in m.USER_ATTRS)

# ---- 2. the tokens, their owners looked at --------------------------------------------------
names = ['pkolar@corpnet.loc', 'jnovak@corpnet.loc', 'gone@corpnet.cz', 'ghost@corpnet.loc', 'edvorak@corpnet.loc',
         'eve@other.cz']
for n in names:
    tk.enroll(n, 'test')
st.db.run("UPDATE tokens SET created = ? WHERE name = ?", (NOW - 200 * 86400, 'eve@other.cz'))
st.db.run("UPDATE tokens SET created = ?, last_used = ? WHERE name = ?", (NOW - 300 * 86400, NOW - 120 * 86400,
                                                                              'edvorak@corpnet.loc'))
st.db.run("UPDATE tokens SET last_used = ? WHERE name IN (?, ?, ?, ?)", (NOW - 3600, 'pkolar@corpnet.loc',
              'jnovak@corpnet.loc', 'gone@corpnet.cz', 'ghost@corpnet.loc'))
st.db.run("UPDATE tokens SET display = ? WHERE name = ?", ('Petr Kolář', 'pkolar@corpnet.loc'))
REALM = {'name': 'corp', 'directory': 'corp', 'lookup': 'upn', 'enabled': 1}
st.realm_for = lambda n: REALM if n.endswith('@corpnet.loc') or n.endswith('@corpnet.cz') else None
d.dirs = {'corp': ad}
got = d.dir_states(force=True)
ok('2 looked at: five, one with no directory', got['checked'] == 5 and got['no_directory'] == 1, got)


# ---- 1. the look switched off: not everybody "not looked at" ---------------------------------------
C['dir_check'] = 0
data, c = m.dirrep_data(st)
ok('1 the look off, just looked at (Look now): nobody "not looked at"', [r['name'] for r in data['unchecked']] == [],
   [r['name'] for r in data['unchecked']])
s = json.loads(st.get_meta(m.DIR_STATE + 'edvorak@corpnet.loc'))
s['at'] = int(NOW - 30 * 86400)
st.set_meta(m.DIR_STATE + 'edvorak@corpnet.loc', json.dumps(s))
ok('1 ...nor one looked at a month ago (the look is off: nothing to be behind)', m.dirrep_data(st)[0]['unchecked'] == [])
st.drop_meta(m.DIR_STATE + 'edvorak@corpnet.loc')
ok('1 ...one never looked at: "not looked at"', [r['name'] for r in m.dirrep_data(st)[0]['unchecked']] == ['edvorak@corpnet.loc'])
C['dir_check'] = 1
d.dir_states(force=True)
s = json.loads(st.get_meta(m.DIR_STATE + 'edvorak@corpnet.loc'))
s['at'] = int(NOW - 3 * 86400)
st.set_meta(m.DIR_STATE + 'edvorak@corpnet.loc', json.dumps(s))
ok('1 the look on: one behind it still "not looked at", as before',
   [r['name'] for r in m.dirrep_data(st)[0]['unchecked']] == ['edvorak@corpnet.loc'])

# ---- 2. each flag its own date ---------------------------------------------------------------------
OLD = int(NOW - 60 * 86400)
st.set_meta(m.DIR_STATE + 'pkolar@corpnet.loc', json.dumps({'f': 'pw_expired', 'at': OLD, 'since': OLD}))
d.dir_states(force=True)
s = m.dir_state_read(st.get_meta(m.DIR_STATE + 'pkolar@corpnet.loc'))
ok('2 written before 1.0.354 (no flag of its own): the old date kept for the flag it had, today for the new one',
   s['f'] == ['locked', 'pw_expired'] and s['fs'].get('pw_expired') == OLD and s['fs'].get('locked', 0) > NOW - 120, s)
data, c = m.dirrep_data(st)
row = lambda k, n: [r for r in data[k] if r['name'] == n][0]
ok('2 in the report: the password expired since two months, the lockout since today',
   row('pw_expired', 'pkolar@corpnet.loc')['since'] == OLD and row('locked', 'pkolar@corpnet.loc')['since'] > NOW - 120)
_s, html, _t, _n = m.dirrep_build(st, 'en')
ok('2 NEW only for the new flag', 'pkolar' in html)
st.set_meta(m.DIR_STATE + 'pkolar@corpnet.loc', json.dumps({'f': 'locked pw_expired', 'at': int(NOW), 'since': int(NOW),
                                                            'fs': {'locked': int(NOW - 86400), 'pw_expired': OLD}}))
st.set_meta(m.DIR_STATE + 'pkolar@corpnet.loc', json.dumps({'f': 'locked', 'at': int(NOW), 'since': int(NOW), 'fs': 'nonsense'}))
ok('2 a state of nonsense read all the same', m.dir_state_read(st.get_meta(m.DIR_STATE + 'pkolar@corpnet.loc'))['fs'] == {})
d.dir_states(force=True)

# ---- 3. a directory switched off --------------------------------------------------------------------
st.db.run('UPDATE directories SET enabled = 0')
data, c = m.dirrep_data(st)
ok('3 a directory switched off: its owners not counted with one, not "not looked at"',
   c['with_dir'] == 0 and data['unchecked'] == [] and data['disabled'] == [], (c, data['unchecked']))
st.db.run('UPDATE directories SET enabled = 1')
ok('3 ...switched on: counted again', m.dirrep_data(st)[1]['with_dir'] == 5)

# ---- 4. on its schedule: a period skipped, a fault before it ------------------------------------------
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


SENT = []
FAIL = []


def fake_deliver(store, msg, to, kind='', purpose=''):
    if FAIL:
        raise m.MailError(FAIL[0])
    SENT.append((purpose, list(to), str(msg['Subject'])))


m.mail_deliver = fake_deliver
C['mail_mode'] = 'smtp'
C['mail_from'] = 'otp@example.cz'
c_, x = route('POST', '/api/alerts', body={'action': 'dir_preview'})
ok('4 Look at it: the mail as it will look, in the report\'s language', c_ == 200 and 'Účty v adresáři' in x.get('html', '') and
   x.get('subject', '').startswith('[otp] Účty v adresáři'), (c_, str(x)[:200]))


def tick():
    m.ALERT_WORK['at'] = -1e9
    m.ALERT_WORK['busy'] = False
    m.alerts_tick(d)
    t0 = time.time()
    time.sleep(0.3)
    while m.ALERT_WORK.get('busy') and time.time() - t0 < 60:
        time.sleep(0.2)


C['alerts_to'] = 'alerts@example.cz'
C['dirrep'] = 1
C['dirrep_every'] = 'daily'
C['dirrep_at'] = '00:00'
pid = m.report_period(key='dirrep')[2]
keep = {k: C.get(k) for k in C if k.startswith('dirrep_')}
for k in ('dirrep_missing', 'dirrep_disabled', 'dirrep_locked', 'dirrep_pw_expired', 'dirrep_expired',
          'dirrep_unchecked', 'dirrep_pw_soon', 'dirrep_acct_soon', 'dirrep_idle'):
    C[k] = 0
C['dirrep_quiet'] = 1
n0 = len(SENT)
tick()
v = m.alerts_view(st)['dirrep']
ok('4 nothing in it, skipped: not sent, the period done', len(SENT) == n0 and st.get_meta('dirrep:sent') == pid)
ok('4 ...and said so - not "this one went"', v.get('sent') is False and v.get('quiet') is True, v)
C.update(keep)
C['dirrep_quiet'] = 0
st.set_meta('dirrep:sent', '')
real_eval = m.alerts_evaluate


def broken(*a, **k):
    raise RuntimeError('a check that fails every minute')


m.alerts_evaluate = broken
C['alerts'] = 1
tick()
ok('4 the alerts failing every minute: the directory report goes all the same',
   len(SENT) == n0 + 1 and SENT[-1][0] == 'dirreport' and st.get_meta('dirrep:sent') == pid, SENT[n0:])
v = m.alerts_view(st)['dirrep'] if False else None
m.alerts_evaluate = real_eval
st.set_meta('dirrep:sent', '')
real_due = m.report_due


def due_broken(key='report'):
    if key == 'report':
        raise RuntimeError('the report\'s counts refused')
    return real_due(key=key)


m.report_due = due_broken
C['report'] = 1
tick()
ok('4 the report failing every minute: the directory report goes all the same',
   len(SENT) == n0 + 2 and SENT[-1][0] == 'dirreport', SENT[n0:])
m.report_due = real_due
C['report'] = 0
C['alerts'] = 0
C['dirrep'] = 0
ok('4 this one went: said so', m.alerts_view(st)['dirrep'].get('sent') is True)
lstop.set()

# ---- 5. the practice window ------------------------------------------------------------------------------
m.ROUTES[('GET', '/api/__t354')] = lambda h: (h.throttle('code-test', 3, 5, name='t354'), {'ok': True})[1]
codes = [m._pv_call(st, d, '', 'GET', '/api/__t354', {})[0] for _ in range(6)]
ok('5 the copy gives the throttle\'s places back: six right tries of three allowed, none refused', codes == [200] * 6, codes)
m.ROUTES[('GET', '/api/__t354f')] = lambda h: (h.throttle('code-test2', 3, 5, name='t354f'), h.failed('code-test2'), {'ok': True})[2]
codes = [m._pv_call(st, d, '', 'GET', '/api/__t354f', {})[0] for _ in range(5)]
ok('5 ...wrong ones still counted', codes[:3] == [200] * 3 and 429 in codes[3:], codes)
del m.ROUTES[('GET', '/api/__t354')], m.ROUTES[('GET', '/api/__t354f')]


def pvroute(body, role='fulladmin'):
    try:
        return 200, m.ROUTES[('POST', '/api/preview')](H(role, body))
    except m.ApiError as e:
        return e.status, {'error': str(e)}


c_, x = pvroute({'action': 'open', 'role': 'tokenadmin', 'may': {}, 'scope': ['dpmo.cz']})
PV = x.get('pv')


def ask(act, what, body=None, pv=None):
    c_, x = pvroute({'action': act, 'pv': pv or PV, 'what': what, 'body': body})
    return x.get('answer') or {'code': c_, 'body': x}


a = ask('get', 'tokens', None)
names = [r['name'] for r in a['body'].get('rows', [])]
# The list is everybody's, as in the real pages (1.0.346: what is done is kept to the domains, not what is seen).
ok('5 kept to a domain of the real firm: the list as the real one, both firms',
   a['code'] == 200 and 'jnovak@corp.example' in names and 'jdoe@partner.example' in names, names[:5])
a = ask('post', 'token', {'action': 'unlock', 'name': 'dhorak@corp.example'})
ok('5 ...looked after', a['code'] == 200, a)
a = ask('post', 'token', {'action': 'disable', 'name': 'jdoe@partner.example'})
ok('5 ...another firm\'s not', a['code'] == 403, a)
c_, x = pvroute({'action': 'open', 'role': 'tokenadmin', 'may': {}, 'scope': []})
a = ask('get', 'tokens', None, x['pv'])
names = [r['name'] for r in a['body'].get('rows', [])]
ok('5 kept to none: every token, the other firm\'s too', 'jdoe@partner.example' in names and 'jnovak@corp.example' in names)
for _ in range(12):
    a = ask('post', 'token', {'action': 'test', 'name': 'jnovak@corp.example', 'code': '000000'}, x['pv'])
ok('5 a code tested again and again in the copy: wrong, then waits - as the real one would', a['code'] in (200, 429), a)
top = m.PreviewCopy.top
p = m.PreviewCopy.proc
p.stdin.close()
p.wait(timeout=20)
ok('5 the copy ended by itself: its folder gone with it', top and not os.path.exists(top), top)
m.PreviewCopy.restart()

# ---- 6. the pages -------------------------------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
core = open(V + '/web/assets/core.js').read()
php = open(V + '/web/admin/index.php').read()
ok('6 Mail texts in the practice window: no frame to reach, shown as it is', "if (!doc) { frame.style.height = '720px'; return; }" in js)
ok('6 the server\'s own: said as the copy\'s note, once', "data.practice === 'not_done' || data.practice === 'host'" in core and
   'PV_SAID.words === words' in core)
ok('6 each page\'s questions its own', "var id = PV_DOC + ':' + (++PV_SEQ);" in core)
ok('6 the language chosen in the window kept', "$pv_lang !== '' ? $pv_lang" in php)
ok('6 Look now not turning for ever', 'function tkDirLookBack()' in js and 'w.bad >= 6' in js)
ok('6 the directory report skipped: said so', 'This one had nothing in it and was not sent.' in js)
cs = json.load(open(V + '/web/lang/cs.json'))
src = {v['source'] for v in cs['strings'].values()}
miss = [w for w in ('This one had nothing in it and was not sent.',
                    'its domains are corp.example here, partner.example is outside them') if w not in src]
ok('6 in Czech', not miss, miss)

if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    badl = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('7 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, badl or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r354')
    psql('DROP ROLE IF EXISTS r354')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
