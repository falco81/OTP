"""t_fix.py - 1.0.344: tokens done at once, the trash, ready-made filters, the owners' accounts in
the directory, the looks written down; the command line's trash; the pages' pieces in place.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, time, atexit, base64
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.344'
V = os.environ.get('T_OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r344_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
PG = os.environ.get('T_DB') == 'postgres'


def psql(sql):
    return subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', '5432', '-XAtqc', sql],
                          capture_output=True, text=True).stdout.strip()


if PG:
    # The same once more on PostgreSQL: the filters' SQL as a cluster runs it.
    for sql in ('DROP DATABASE IF EXISTS r344', 'DROP ROLE IF EXISTS r344',
                "CREATE ROLE r344 LOGIN PASSWORD 'r344-test-pw'", 'CREATE DATABASE r344 OWNER r344'):
        psql(sql)
    json.dump({'db_engine': 'postgres', 'db_host': '127.0.0.1', 'db_port': 5432, 'db_name': 'r344',
               'db_user': 'r344', 'db_password': 'r344-test-pw', 'node_name': 'fx344', 'api_port': 29965},
              open(D + '/config.json', 'w'))
else:
    json.dump({'db_engine': 'sqlite', 'node_name': 'fx344', 'api_port': 29964}, open(D + '/config.json', 'w'))
ENV = dict(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
os.environ.update(ENV)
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
tk = d.tokens

ok('0 settings: the trash 30 days, the accounts every 4 h',
   m.CONFIG.get('token_trash_days') == 30 and m.CONFIG.get('dir_check_hours') == 4,
   (m.CONFIG.get('token_trash_days'), m.CONFIG.get('dir_check_hours')))
ok('0 settings on the Tokens pane', 'token_trash_days' in m.PANES['tokens'] and 'dir_check_hours' in m.PANES['tokens'])

ROLE = {'readonly': 0, 'tokenadmin': 1, 'fulladmin': 2}


class H(object):
    """The request as the routes see it, without HTTP."""
    def __init__(self, role, body=None, args=None):
        self.role, self._body, self.args = role, body or {}, args or {}
        self.store, self.d = st, d
        self._token_locks = []

    def me(self, role='readonly'):
        if ROLE[self.role] < ROLE[role]:
            raise m.ApiError(403, 'not yours')
        return {'name': 'adm-' + self.role, 'role': self.role}

    def body(self):
        return self._body

    def arg(self, k, default=''):
        return self.args.get(k, default)

    def num(self, k, default=0, lo=None, hi=None):
        return int(self.args.get(k, default))

    def client_ip(self):
        return '127.0.0.1'


def route(method, path, role='fulladmin', body=None, args=None):
    try:
        return 200, m.ROUTES[(method, path)](H(role, body, args))
    except m.ApiError as e:
        return e.status, {'error': str(e)}


KEY = {}
for n in ('alice@fnol.loc', 'bob@fnol.loc', 'carol@fnol.loc', 'dave@fnol.loc', 'eve@other.cz'):
    g = tk.enroll(n, 'test', pending=(n == 'dave@fnol.loc'))
    KEY[n] = g
    if n != 'dave@fnol.loc':
        k = g['secret']
        tk.check(n, m.totp(base64.b32decode(k + '=' * (-len(k) % 8)), time.time()), how='test')

ok('0 the routes are there', all(r in m.ROUTES for r in (('POST', '/api/tokens/bulk'), ('GET', '/api/tokens/trash'),
                                                          ('POST', '/api/tokens/trash'), ('GET', '/api/tokens/picks'))))

# ---- many at once -----------------------------------------------------------------------------
c, x = route('POST', '/api/tokens/bulk', body={'action': 'disable', 'names': ['alice@fnol.loc', 'bob@fnol.loc', 'nobody@fnol.loc']})
ok('1 switched off: two, one with no token left be', c == 200 and sorted(x['done']) == ['alice@fnol.loc', 'bob@fnol.loc']
   and [s['name'] for s in x['skipped']] == ['nobody@fnol.loc'], x)
ok('1 ...switched off indeed', st.token('alice@fnol.loc')['state'] == 'disabled' and st.token('bob@fnol.loc')['state'] == 'disabled')
ev = [r['words'] for r in st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 4")]
ok('1 each its own event, and one for all', any('switched off 2 token(s) at once' in w for w in ev)
   and any('switched the token of alice@fnol.loc off' in w for w in ev), ev)
c, x = route('POST', '/api/tokens/bulk', body={'action': 'disable', 'names': ['alice@fnol.loc']})
ok('1 switched off again: left as it was', x['done'] == [] and x['skipped'][0]['why'] == 'it is switched off already', x)
c, x = route('POST', '/api/tokens/bulk', role='tokenadmin', body={'action': 'enable', 'names': ['alice@fnol.loc', 'bob@fnol.loc', 'carol@fnol.loc']})
ok('1 switched on by a token administrator; one in use left be', sorted(x['done']) == ['alice@fnol.loc', 'bob@fnol.loc']
   and st.token('alice@fnol.loc')['state'] == 'active', x)
c, x = route('POST', '/api/tokens/bulk', role='readonly', body={'action': 'disable', 'names': ['alice@fnol.loc']})
ok('1 a reader: refused', c == 403, (c, x))
c, x = route('POST', '/api/tokens/bulk', body={'action': 'format_disk', 'names': ['alice@fnol.loc']})
ok('1 no such thing', c == 400, (c, x))
c, x = route('POST', '/api/tokens/bulk', body={'action': 'note', 'how': 'set', 'note': 'VPN 2026', 'names': ['alice@fnol.loc', 'bob@fnol.loc']})
c, x = route('POST', '/api/tokens/bulk', body={'action': 'note', 'how': 'add', 'note': 'checked', 'names': ['alice@fnol.loc', 'carol@fnol.loc']})
ok('1 the note set, then added to', st.token('alice@fnol.loc')['note'] == 'VPN 2026 · checked'
   and st.token('bob@fnol.loc')['note'] == 'VPN 2026' and st.token('carol@fnol.loc')['note'] == 'checked',
   [st.token(n)['note'] for n in ('alice@fnol.loc', 'bob@fnol.loc', 'carol@fnol.loc')])
c, x = route('POST', '/api/tokens/bulk', body={'action': 'window', 'window': 3, 'names': ['alice@fnol.loc']})
c2, x2 = route('POST', '/api/tokens/bulk', body={'action': 'window', 'window': 99, 'names': ['alice@fnol.loc']})
ok('1 the clock drift; out of range refused', st.token('alice@fnol.loc')['window_steps'] == 3 and c2 == 400, (x, c2))
c, x = route('POST', '/api/tokens/bulk', body={'action': 'lang', 'value': 'en', 'names': ['alice@fnol.loc']})
c2, x2 = route('POST', '/api/tokens/bulk', body={'action': 'mail_fmt', 'value': 'text', 'names': ['alice@fnol.loc']})
ok('1 the language; the mail form of an app token left be', st.token('alice@fnol.loc')['lang'] == 'en'
   and x2['done'] == [] and x2['skipped'][0]['why'] == 'its codes do not come by mail', (x, x2))
c, x = route('POST', '/api/tokens/bulk', body={'action': 'disable', 'names': 'alice@fnol.loc'})
ok('1 names not a list: refused', c == 400, (c, x))

# ---- taken away into the trash -----------------------------------------------------------------
before = dict(st.token('alice@fnol.loc'))
c, x = route('POST', '/api/tokens/bulk', role='tokenadmin', body={'action': 'delete', 'names': ['alice@fnol.loc', 'dave@fnol.loc']})
ok('2 a token administrator takes away the waiting one, not the one in use',
   x['done'] == ['dave@fnol.loc'] and x['failed'][0]['name'] == 'alice@fnol.loc' and st.token('alice@fnol.loc'), x)
c, x = route('POST', '/api/tokens/bulk', body={'action': 'delete', 'names': ['alice@fnol.loc', 'bob@fnol.loc']})
ok('2 a full administrator takes both away', sorted(x['done']) == ['alice@fnol.loc', 'bob@fnol.loc']
   and not st.token('alice@fnol.loc') and not st.token('bob@fnol.loc'), x)
c, x = route('GET', '/api/tokens/trash', role='readonly')
names = sorted(r['name'] for r in x['rows'])
ok('2 the trash holds the three, with who and until when', names == ['alice@fnol.loc', 'bob@fnol.loc', 'dave@fnol.loc']
   and all(r['by'].startswith('adm-') and r['ends'] > time.time() + 29 * 86400 for r in x['rows']) and x['days'] == 30, x)
ok('2 the trash never shows a key', 'secret' not in json.dumps(x['rows']) and before['secret'][:20] not in json.dumps(x), '')
c, x = route('GET', '/api/tokens/trash', args={'q': 'bob'})
ok('2 the trash searched', [r['name'] for r in x['rows']] == ['bob@fnol.loc'], x)
ev = [r['words'] for r in st.db.rows("SELECT words FROM events ORDER BY id DESC LIMIT 6")]
ok('2 written: in the trash for 30 days', any('took away the token of alice@fnol.loc - in the trash for 30 day(s)' in w for w in ev), ev)

keys = {r['name']: r['key'] for r in route('GET', '/api/tokens/trash')[1]['rows']}
c, x = route('POST', '/api/tokens/trash', role='tokenadmin', body={'action': 'restore', 'keys': [keys['alice@fnol.loc'], keys['dave@fnol.loc']]})
ok('3 a token administrator puts back the waiting one only', x['names'] == ['dave@fnol.loc'] and len(x['failed']) == 1
   and st.token('dave@fnol.loc')['state'] == 'pending' and not st.token('alice@fnol.loc'), x)
c, x = route('POST', '/api/tokens/trash', body={'action': 'restore', 'keys': [keys['alice@fnol.loc']]})
back = st.token('alice@fnol.loc')
same = all(back.get(k) == before.get(k) for k in ('secret', 'scratch', 'scratch_sealed', 'state', 'last_step', 'note',
                                                   'window_steps', 'lang', 'created', 'created_by'))
ok('3 put back as it was: the same key, codes, state, last step', x['names'] == ['alice@fnol.loc'] and same,
   {k: (back.get(k), before.get(k)) for k in ('state', 'last_step', 'note')})
k0 = KEY['alice@fnol.loc']['secret']
good, said, _ = tk.check('alice@fnol.loc', m.totp(base64.b32decode(k0 + '=' * (-len(k0) % 8)), time.time() + 30), how='test', dry=True)
ok('3 ...and its old key signs in', good, said)
ok('3 ...and is no longer in the trash', 'alice@fnol.loc' not in [r['name'] for r in route('GET', '/api/tokens/trash')[1]['rows']])
tk.enroll('bob@fnol.loc', 'test')
c, x = route('POST', '/api/tokens/trash', body={'action': 'restore', 'keys': [keys['bob@fnol.loc']]})
ok('3 a name with a token again: left in the trash', x['done'] == [] and 'has a token again' in x['failed'][0]['why'], x)
c, x = route('POST', '/api/tokens/trash', role='tokenadmin', body={'action': 'purge', 'keys': [keys['bob@fnol.loc']]})
ok('4 deleting for good: not a token administrator\'s', c == 403, (c, x))
c, x = route('POST', '/api/tokens/trash', body={'action': 'purge', 'keys': [keys['bob@fnol.loc']]})
ok('4 deleted for good', x['done'] == [keys['bob@fnol.loc']] and not route('GET', '/api/tokens/trash')[1]['rows'], x)
c, x = route('POST', '/api/tokens/trash', body={'action': 'restore', 'keys': ['meta:other']})
ok('4 only keys of the trash', c == 400, (c, x))
# A row written into the trash by hand, with a key otp did not seal, is never put back.
st.set_meta('trash:1:forged', json.dumps({'name': 'mallory@fnol.loc', 'row': {'name': 'mallory@fnol.loc', 'secret': 'JBSWY3DPEHPK3PXP', 'state': 'active'},
                                         'at': time.time(), 'ends': time.time() + 9999, 'by': 'x'}))
c, x = route('POST', '/api/tokens/trash', body={'action': 'restore', 'keys': ['trash:1:forged']})
ok('4 a key otp did not seal: not put back', x['done'] == [] and not st.token('mallory@fnol.loc'), x)
# The days over: gone for good when tidied.
e = json.loads(st.get_meta('trash:1:forged'))
e['ends'] = time.time() - 1
st.set_meta('trash:1:forged', json.dumps(e))
ok('4 its days over: tidied away', m.token_trash_tidy(st) == 1 and st.get_meta('trash:1:forged') is None)
m.CONFIG['token_trash_days'] = 0
c, x = route('POST', '/api/tokens/bulk', body={'action': 'delete', 'names': ['carol@fnol.loc']})
ok('4 the trash switched off: taken away for good, as before', x['done'] == ['carol@fnol.loc']
   and not route('GET', '/api/tokens/trash')[1]['rows'], x)
m.CONFIG['token_trash_days'] = 30
c, x = route('POST', '/api/tokens/trash', body={'action': 'empty'})
ok('4 the trash emptied (nothing in it)', c == 200, (c, x))

# ---- the owners' accounts in the directory, and the ready-made filters -------------------------
class FakeAD(object):
    name = 'ad1'
    broken = False
    asked = 0

    def find_user(self, name, lookup):
        FakeAD.asked += 1
        if self.broken:
            raise OSError('not reached')
        return {'alice@fnol.loc': {'display': 'Alice', 'disabled': True},
                'bob@fnol.loc': {'display': 'Bob', 'locked': True, 'pw_expired': True},
                'dave@fnol.loc': {'display': 'Dave', 'expires': time.time() - 86400}}.get(name)


tk.enroll('frank@fnol.loc', 'test')
st.realm_for = lambda n: {'directory': 'ad1', 'lookup': 'upn'} if n.endswith('@fnol.loc') else None
ad = FakeAD()
d.dirs = {'ad1': ad}
t0 = time.time()
got = d.dir_states(force=True)
took = time.time() - t0
ok('5 looked at: four, one with no directory', got['checked'] == 4 and got['no_directory'] == 1 and got['problems'] == 4, got)
ok('5 gently: 10 a second at most', took >= 0.35, took)
flags = {n: m.dir_state_read(st.get_meta(m.DIR_STATE + n))['f'] for n in ('alice@fnol.loc', 'bob@fnol.loc', 'dave@fnol.loc', 'frank@fnol.loc')}
ok('5 the flags', flags == {'alice@fnol.loc': ['disabled'], 'bob@fnol.loc': ['locked', 'pw_expired'],
                             'dave@fnol.loc': ['expired'], 'frank@fnol.loc': ['missing']}, flags)
FakeAD.asked = 0
got = d.dir_states()
ok('5 again within the hours: nobody asked', FakeAD.asked == 0 and got['fresh'] == 4, (FakeAD.asked, got))
ad.broken = True
got = d.dir_states(force=True)
ok('5 a directory not reached: what was known stays', got['trouble'] == 4 and
   m.dir_state_read(st.get_meta(m.DIR_STATE + 'frank@fnol.loc'))['f'] == ['missing'], got)
ad.broken = False
m.CONFIG['dir_check_hours'] = 0
FakeAD.asked = 0
d.dir_states()
ok('5 switched off (0 h): nobody asked', FakeAD.asked == 0)
m.CONFIG['dir_check_hours'] = 4


def pick(p, q=''):
    c, x = route('GET', '/api/tokens', role='readonly', args={'pick': p, 'q': q, 'names_only': '1'})
    return sorted(r['name'] for r in x.get('names', [])) if c == 200 else (c, x)


ok('6 gone from the directory', pick('dir_missing') == ['frank@fnol.loc'], pick('dir_missing'))
ok('6 account switched off', pick('dir_disabled') == ['alice@fnol.loc'], pick('dir_disabled'))
ok('6 locked out, password expired', pick('dir_locked') == ['bob@fnol.loc'] and pick('dir_pw_expired') == ['bob@fnol.loc'])
ok('6 account expired', pick('dir_expired') == ['dave@fnol.loc'], pick('dir_expired'))
ok('6 anything wrong; not looked at', pick('dir_any') == ['alice@fnol.loc', 'bob@fnol.loc', 'dave@fnol.loc', 'frank@fnol.loc']
   and pick('dir_none') == ['eve@other.cz'], (pick('dir_any'), pick('dir_none')))
ok('6 with a search', pick('dir_any', 'bob') == ['bob@fnol.loc'] and pick('dir_missing', 'realm:other.cz') == [],
   (pick('dir_any', 'bob'), pick('dir_missing', 'realm:other.cz')))
ok('6 never used; a new key waits none', 'dave@fnol.loc' in pick('never') and pick('staged') == [], pick('never'))
ok('6 no such filter: refused', pick('nonsense')[0] == 400)
c, x = route('GET', '/api/tokens', role='readonly', args={'pick': 'dir_disabled'})
ok('6 the list carries the flags', c == 200 and x['rows'][0]['dir']['f'] == ['disabled'], x.get('rows'))
c, x = route('GET', '/api/tokens/picks', role='readonly')
ok('6 the counts of the filters', c == 200 and x['counts']['dir_any'] == 4 and x['counts']['dir_missing'] == 1
   and x['trash_days'] == 30 and x['dir_every'] == 4, x)
c, x = route('GET', '/api/token', role='readonly', args={'name': 'bob@fnol.loc'})
ok('6 a token\'s window carries its flags', x['token']['dir']['f'] == ['locked', 'pw_expired'], x.get('token'))
ev = st.db.value("SELECT COUNT(*) FROM events WHERE words LIKE '%opened the token of bob@fnol.loc%'")
route('GET', '/api/token', role='readonly', args={'name': 'bob@fnol.loc'})
ev2 = st.db.value("SELECT COUNT(*) FROM events WHERE words LIKE '%opened the token of bob@fnol.loc%'")
# Every look written down (1.0.357, for the SIEM) - once in ten minutes before.
ok('7 opening a token written down, each time', ev == 1 and ev2 == 2, (ev, ev2))
# a token taken away: its state goes at the next look
route('POST', '/api/tokens/bulk', body={'action': 'delete', 'names': ['frank@fnol.loc']})
d.dir_states(force=True)
ok('7 the state of a token gone is dropped', st.get_meta(m.DIR_STATE + 'frank@fnol.loc') is None)

# ---- the command line ---------------------------------------------------------------------------
env = dict(os.environ, OTP_STAY_ROOT='1')
st.save_setting('token_trash_days', 30, 'test')


def cli(*a):
    p = subprocess.run([sys.executable, V + '/otp.py'] + list(a), env=env, capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


rc, out = cli('--delete-token', 'eve@other.cz', '--yes')
ok('8 --delete-token: into the trash', rc == 0 and 'otp --restore-token' in out and not st.token('eve@other.cz'), out)
rc, out = cli('--trash')
ok('8 --trash lists it', rc == 0 and 'eve@other.cz' in out and 'frank@fnol.loc' in out, out)
rc, out = cli('--restore-token', 'eve@other.cz')
ok('8 --restore-token puts it back', rc == 0 and st.token('eve@other.cz'), out)
rc, out = cli('--restore-token', 'nobody@x.cz')
ok('8 --restore-token of one not there: said', rc != 0 and 'not in the trash' in out, out)
rc, out = cli('--delete-token', 'eve@other.cz', '--for-good', '--yes')
ok('8 --for-good: not into the trash', rc == 0 and 'eve@other.cz' not in cli('--trash')[1], out)

# ---- the pages' pieces in place -----------------------------------------------------------------
js = open(V + '/web/assets/admin.js').read()
php = open(V + '/web/admin/index.php').read()
css = open(V + '/web/assets/otp.css').read()
ok('9 the pages: menu, choosing, the trash, the filters', all(f in js for f in ('function tkMenu(', 'function tkBulk(', 'function tkTrash(',
                                                                                 'function tkDrawPicks(', 'tkRowWire(tr, r);', 'tkAfterDraw(host, d);')))
ok('9 the roads of the pages', all(f in php for f in ("'tokens-bulk' => '/api/tokens/bulk'", "'tokens-trash-do' => '/api/tokens/trash'",
                                                      "'tokens-picks' => '/api/tokens/picks'", "'tokens-trash' => '/api/tokens/trash'")))
ok('9 its look', '.tk-menu{' in css and '.tk-selbar{' in css)
cs = json.load(open(V + '/web/lang/cs.json'))
src = {v['source'] for v in cs['strings'].values()}
ok('9 in Czech', 'Ready-made filters' in src and 'Gone from the directory' in src and 'Trash' in src)
if not PG and 'online' in subprocess.run(['pg_lsclusters'], capture_output=True, text=True).stdout.split('main', 1)[-1].split('\n')[0]:
    p = subprocess.run([sys.executable, os.path.abspath(__file__), VER], env=dict(os.environ, T_DB='postgres'),
                       capture_output=True, text=True, timeout=900)
    last = [l for l in p.stdout.splitlines() if l.startswith('ALL ')]
    bad = [l for l in p.stdout.splitlines() if l.startswith('FAIL')]
    ok('10 the same on PostgreSQL: %s' % (last[-1] if last else '?'), p.returncode == 0, bad or p.stdout[-800:] + p.stderr[-800:])
if PG:
    psql('DROP DATABASE IF EXISTS r344')
    psql('DROP ROLE IF EXISTS r344')
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
