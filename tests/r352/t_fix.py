"""t_fix.py - 1.0.352: the directory report (the token owners' accounts), its settings, schedule, mail and
pages; the password's expiry read from the directory; the look at the accounts switched off; Look now
turning.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, atexit, threading
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.352'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:500]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r352_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    for sql in ('DROP DATABASE IF EXISTS r352', 'DROP ROLE IF EXISTS r352',
                "CREATE ROLE r352 LOGIN PASSWORD 'r352-test-pw'", 'CREATE DATABASE r352 OWNER r352'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r352',
               'db_user': 'r352', 'db_password': 'r352-test-pw', 'node_name': 'fx352', 'api_port': 29967},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx352', 'api_port': 29966}, open(D + '/config.json', 'w'))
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

# ---- 0. the settings: off, as before; where and how shown; checked -----------------------------
KEYS = ('dirrep', 'dirrep_to', 'dirrep_every', 'dirrep_day', 'dirrep_at', 'dirrep_missing', 'dirrep_disabled',
        'dirrep_locked', 'dirrep_pw_expired', 'dirrep_expired', 'dirrep_pw_soon', 'dirrep_acct_soon',
        'dirrep_idle', 'dirrep_unchecked', 'dirrep_quiet')
ok('0 the report off until switched on; the look at the accounts on, every 4 h',
   C.get('dirrep') == 0 and C.get('dir_check') == 1 and C.get('dir_check_hours') == 4 and
   C.get('dirrep_every') == 'weekly' and C.get('dirrep_at') == '07:45' and C.get('dirrep_pw_soon') == 14,
   {k: C.get(k) for k in KEYS})
ok('0 on the pane of the alerts, in order after the report', [k for k in m.PANES['alerts'] if k in KEYS] == list(KEYS)
   and m.PANES['alerts'].index('dirrep') > m.PANES['alerts'].index('report_at'))
ok('0 the switch of the look on the Tokens pane, before its hours',
   m.PANES['tokens'].index('dir_check') + 1 == m.PANES['tokens'].index('dir_check_hours'))
ok('0 each with its label and help', all(k in m.NAMES and k in m.SAYS for k in KEYS + ('dir_check',)),
   [k for k in KEYS + ('dir_check',) if k not in m.NAMES or k not in m.SAYS])


def bad(key, value):
    try:
        m.check_setting(key, value)
        return False
    except Exception:                                   # noqa: BLE001
        return True


ok('0 checked: a wrong address, a wrong time, too many days, a choice not there',
   bad('dirrep_to', 'not-an-address') and bad('dirrep_at', '25:00') and bad('dirrep_pw_soon', 91)
   and bad('dirrep_every', 'yearly') and not bad('dirrep_to', 'a@example.cz, b@example.cz')
   and not bad('dirrep_at', '06:05'))

# ---- 1. the directory: the password's expiry read --------------------------------------------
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


def state(n):
    return m.dir_state_read(st.get_meta(m.DIR_STATE + n))


ok('2 the flags as before', state('pkolar@corpnet.loc')['f'] == ['locked', 'pw_expired'] and
   state('gone@corpnet.cz')['f'] == ['disabled'] and state('ghost@corpnet.loc')['f'] == ['missing'] and
   state('jnovak@corpnet.loc')['f'] == [], {n: (state(n) or {}).get('f') for n in names})
ok('2 the expiries kept with them', abs(state('jnovak@corpnet.loc')['pwx'] - (NOW + 5 * 86400)) < 120 and
   abs(state('jnovak@corpnet.loc')['ax'] - (NOW + 10 * 86400)) < 120 and state('ghost@corpnet.loc')['pwx'] == 0,
   state('jnovak@corpnet.loc'))
# carol: looked at long ago (the directory did not answer since)
s = json.loads(st.get_meta(m.DIR_STATE + 'edvorak@corpnet.loc'))
s['at'] = int(NOW - 3 * 86400)
st.set_meta(m.DIR_STATE + 'edvorak@corpnet.loc', json.dumps(s))
# gone: switched off a month ago (not new); pkolar new
s = json.loads(st.get_meta(m.DIR_STATE + 'gone@corpnet.cz'))
s['since'] = int(NOW - 30 * 86400)
# each flag's own date too (1.0.354: the report reads that one, when the state has it)
s['fs'] = {f: s['since'] for f in (s.get('fs') or {})}
st.set_meta(m.DIR_STATE + 'gone@corpnet.cz', json.dumps(s))

# ---- 3. what the report holds ---------------------------------------------------------------
data, c = m.dirrep_data(st)
names_of = lambda k: sorted(r['name'] for r in data[k])
ok('3 gone from the directory', names_of('missing') == ['ghost@corpnet.loc'], names_of('missing'))
ok('3 switched off, locked out, the password expired', names_of('disabled') == ['gone@corpnet.cz'] and
   names_of('locked') == ['pkolar@corpnet.loc'] and names_of('pw_expired') == ['pkolar@corpnet.loc'],
   (names_of('disabled'), names_of('locked'), names_of('pw_expired')))
ok('3 the password and the account expiring soon (14 days)', names_of('pw_soon') == ['jnovak@corpnet.loc'] and
   names_of('acct_soon') == ['jnovak@corpnet.loc'], (names_of('pw_soon'), names_of('acct_soon')))
ok('3 not used for 90 days, or never - with a directory or not', names_of('idle') == ['edvorak@corpnet.loc', 'eve@other.cz'],
   names_of('idle'))
ok('3 not looked at lately', names_of('unchecked') == ['edvorak@corpnet.loc'], names_of('unchecked'))
ok('3 the counts', c['tokens'] == 6 and c['with_dir'] == 5 and c['no_dir'] == 1 and c['wrong'] == 3 and c['well'] == 2, c)
C['dirrep_pw_soon'] = 3
ok('3 expiring within 3 days: nobody', m.dirrep_data(st)[0]['pw_soon'] == [])
C['dirrep_pw_soon'] = 14

subj, html, text, n = m.dirrep_build(st, 'en')
ok('3 the mail: every part, the counts, NEW for the new one only', all(w in html for w in (
    'Gone from the directory - the token is still here', 'Account switched off', 'Locked out in the directory',
    'Password expired', 'Account expired', 'Password expires soon', 'Account expires soon', 'Tokens not used',
    'Accounts not looked at', 'Petr Kolář', 'ghost@corpnet.loc'))
   and html.count('>NEW</span>') == 3 and n == 6, (n, html.count('>NEW</span>')))
ok('3 its subject', subj.startswith('[otp] Accounts in the directory: 6 in the report, 2 new'), subj)
ok('3 the text beside it', 'ghost@corpnet.loc' in text and 'Gone from the directory' in text, text[:300])
subj_cs, html_cs, _t, _n = m.dirrep_build(st, 'cs')
ok('3 in Czech', 'Zmizeli z adresáře' in html_cs and 'v reportu' in subj_cs and 'NOVĚ' in html_cs, subj_cs)
for k in ('dirrep_missing', 'dirrep_locked'):
    C[k] = 0
C['dirrep_idle'] = 0
_s, html2, _t, n2 = m.dirrep_build(st, 'en')
ok('3 a part switched off is not in it', 'Gone from the directory - the token is still here' not in html2 and
   'Locked out in the directory' not in html2 and 'Tokens not used' not in html2 and 'Password expired' in html2, n2)
for k in ('dirrep_missing', 'dirrep_locked'):
    C[k] = 1
C['dirrep_idle'] = 90
st.add_event('tokens', 'x <script>alert(1)</script>', 'info')
st.db.run("UPDATE tokens SET display = ? WHERE name = ?", ('<b>x</b>&', 'ghost@corpnet.loc'))
_s, html3, _t, _n = m.dirrep_build(st, 'en')
ok('3 what the names say is written as text', '<b>x</b>&' not in html3 and '&lt;b&gt;x&lt;/b&gt;&amp;' in html3)

# ---- 4. on the pages: looked at, sent now; who may ------------------------------------------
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
ok('4 ...not sent', SENT == [])
ok('4 a token administrator may not', route('POST', '/api/alerts', role='tokenadmin', body={'action': 'dir_preview'})[0] == 403)
c_, x = route('POST', '/api/alerts', body={'action': 'dir_report'})
ok('4 Send it now with no address: refused, said why', c_ == 400 and 'no address' in x.get('error', ''), x)
C['alerts_to'] = 'alerts@example.cz'
ok('4 its addresses: the alerts\' when none of its own nor the report\'s', m._alerts_to('dirrep_to') == ['alerts@example.cz'])
C['report_to'] = 'report@example.cz'
ok('4 ...the report\'s before them', m._alerts_to('dirrep_to') == ['report@example.cz'])
C['dirrep_to'] = 'ad-team@example.cz, helpdesk@example.cz'
ok('4 ...its own first', m._alerts_to('dirrep_to') == ['ad-team@example.cz', 'helpdesk@example.cz'])
c_, x = route('POST', '/api/alerts', body={'action': 'dir_report'})
ok('4 Send it now: sent to its own', c_ == 200 and SENT and SENT[-1][0] == 'dirreport' and
   SENT[-1][1] == ['ad-team@example.cz', 'helpdesk@example.cz'] and 'went to' in x.get('message', ''), (c_, x.get('message'), SENT))
ev = [r['words'] for r in st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 3")]
ok('4 written down', any('adm-fulladmin sent the directory report to ad-team@example.cz' in w for w in ev), ev)
ok('4 in the list of the mails sent', any(e.get('kind') == 'dirreport' for e in x.get('log', [])))
ok('4 the pane says how it is', x.get('dirrep', {}).get('on') is False and x.get('dirrep', {}).get('look_h') == 4 and
   x.get('dirrep_to') == ['ad-team@example.cz', 'helpdesk@example.cz'], x.get('dirrep'))

# ---- 5. on its schedule: once a period, by the node that sends; given back when it did not go ---
C['dirrep'] = 1
C['dirrep_every'] = 'daily'
C['dirrep_at'] = '00:00'
ok('5 due, its own period', m.report_due(key='dirrep') and m.report_period(key='dirrep')[2].startswith('daily:'))
C['report_every'] = 'monthly'
ok('5 the report\'s own period untouched', m.report_period()[2].startswith('monthly:'))
C['report_every'] = 'weekly'


def tick():
    m.ALERT_WORK['at'] = -1e9
    m.ALERT_WORK['busy'] = False
    m.alerts_tick(d)
    t0 = time.time()
    time.sleep(0.3)
    while m.ALERT_WORK.get('busy') and time.time() - t0 < 60:
        time.sleep(0.2)


n0 = len(SENT)
tick()
pid = m.report_period(key='dirrep')[2]
ok('5 sent on its schedule', len(SENT) == n0 + 1 and SENT[-1][0] == 'dirreport' and st.get_meta('dirrep:sent') == pid,
   (SENT[n0:], st.get_meta('dirrep:sent')))
tick()
ok('5 once a period', len(SENT) == n0 + 1)
ok('5 one node of two: the period claimed once', not m.claim_once(st, 'dirrep:sent', pid))
st.set_meta('dirrep:sent', '')
FAIL.append('refused for good: 550 no such mailbox')
tick()
ok('5 not gone: the period given back', st.get_meta('dirrep:sent') == '' and len(SENT) == n0 + 1, st.get_meta('dirrep:sent'))
FAIL.clear()
tick()
ok('5 ...not tried again at once (30 min)', len(SENT) == n0 + 1)
m.ALERT_WORK['dirrep_fail'] = -1e9
tick()
ok('5 ...then sent', len(SENT) == n0 + 2 and st.get_meta('dirrep:sent') == pid)
for k in ('dirrep_missing', 'dirrep_disabled', 'dirrep_locked', 'dirrep_pw_expired', 'dirrep_expired', 'dirrep_unchecked'):
    C[k] = 0
for k in ('dirrep_pw_soon', 'dirrep_acct_soon', 'dirrep_idle'):
    C[k] = 0
C['dirrep_quiet'] = 1
e = m.dirrep_send(st, scheduled=True)
ok('5 nothing in it, not sent when all is well: not sent', e.get('skipped') and len(SENT) == n0 + 2, e)
e = m.dirrep_send(st, by='adm')
ok('5 ...by hand it goes, saying so', e.get('ok') and len(SENT) == n0 + 3)
C['dirrep_quiet'] = 0
_s, html4, _t, _n = m.dirrep_build(st, 'en')
ok('5 no part on: said so', 'No part of the report is switched on' in html4)
C['dirrep'] = 0
st.set_meta('dirrep:sent', '')
tick()
ok('5 switched off: not sent', len(SENT) == n0 + 3)

# ---- 6. the look at the accounts switched off ----------------------------------------------
C['dir_check'] = 0
ok('6 off: no look by itself', m.dir_check_every() == 0)
asked = []
orig = ad.find_user
ad.find_user = lambda *a: asked.append(a) or orig(*a)
d.dir_states()
ok('6 ...nobody asked', asked == [])
got = d.dir_states(force=True)
ok('6 Look now still looks', len(asked) == 5 and got['checked'] == 5, got)
c_, x = route('GET', '/api/tokens/picks', role='readonly')
ok('6 the Tokens page says off', c_ == 200 and x.get('dir_every') == 0, x.get('dir_every'))
C['dirrep_missing'] = 1
_s, html5, _t, _n = m.dirrep_build(st, 'en')
ok('6 the report says the look is off', 'The look at the accounts is off' in html5)
C['dir_check'] = 1
C['dir_check_hours'] = 0
ok('6 0 hours is off as before', m.dir_check_every() == 0)
C['dir_check_hours'] = 4
ok('6 on, 4 h', m.dir_check_every() == 4 * 3600 and route('GET', '/api/tokens/picks')[1].get('dir_every') == 4)
lstop.set()

# ---- 7. the pages and the words --------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
css = open(V + '/web/assets/otp.css').read()
ok('7 the card of the report: the directory report, looked at and sent', all(f in js for f in (
    "'The directory report'", "alPreview('', 'dir_preview', dp)", "alAct('dir_report', {}, ds)",
    "dirreport: ['directory report', 'info']")))
ok('7 Look now turns until done, then all drawn again', all(f in js for f in (
    "look.classList.add('spin')", 'function tkDirWatch(', "if (d.dir_busy) w.seen = true;", "often.href = '#settings/tokens'")))
ok('7 its look', '.tk-pg-btn.spin svg{animation:turn 1s linear infinite}' in css and '.al-sub{' in css)
cs = json.load(open(V + '/web/lang/cs.json'))
src = {v['source'] for v in cs['strings'].values()}
miss = [w for w in ('The directory report', 'A directory report by mail', 'Tokens not used for (days)',
                    "Look at the owners' accounts in the directory by itself", 'It goes every week.',
                    "The owners' accounts were looked at", 'directory report') if w not in src]
ok('7 in Czech', not miss, miss)
ok('7 its guide', os.path.exists(V + '/docs/directory-report.md'))

if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    badl = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('8 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, badl or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r352')
    psql('DROP ROLE IF EXISTS r352')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
