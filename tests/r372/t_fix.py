"""t_fix.py VERSION - 1.0.372, round 1 of the bug hunt (in-process, SQLite): the owners looked at under
the realm's other suffixes; a search base the directory lacks an error; "Look now" ends with its own
look; a group not looked up never 'not a member'; the role read failing says 503 / refused; a broken
slot not cleared by a moment's worker; the snapshot check and an old copy of a heartbeat; a checksums
job killed by a restart; the upgrade's turn timed from its own start; the pages' fixes in place."""
import os, sys, json, time, tempfile, types
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.372'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r372-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'r372'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


SRC = open(V + '/otp.py', encoding='utf-8').read()
store = m.Storage(m.open_db())
store.db.make_tables()
m.sealing_key(make=True)

# 1. the owners under the realm's other suffixes (the look in the background, as RADIUS)
ok('1 the three looks in the background find the person as RADIUS does (other suffixes too)',
   SRC.count('entry = Authenticator.find_person(ad, name, lookup, realm)') == 3 and
   'entry = ad.find_user(name, lookup)' not in SRC)


class FakeAd(object):
    name = 'ad'

    def __init__(self, have):
        self.have = have
        self.asked = []

    def find_user(self, n, how):
        self.asked.append((n, how))
        return {'dn': 'CN=x'} if n.lower() in self.have else None


ad = FakeAd({'novak@dpmo.local'})
realm = {'name': 'dpmo', 'suffix': 'dpmo.cz', 'aliases': ['dpmo.local']}
ok('1 novak@dpmo.cz whose UPN is novak@dpmo.local: found', m.Authenticator.find_person(ad, 'novak@dpmo.cz', 'upn', realm))
ok('1 ...one not there under any: not found', not m.Authenticator.find_person(FakeAd(set()), 'x@dpmo.cz', 'upn', realm))

# 2. a search base the directory lacks: an error (scope 2), an entry by its DN: none (scope 0)
i = SRC.index('def _search(self, base, filter_ber')
body = SRC[i:SRC.index('\n    def ', i + 10)]
ok('2 noSuchObject under a search base raises, for an entry by its DN (scope 0) not',
   'code == LDAP_NO_SUCH_OBJECT and scope != 0' in body and 'is not in the directory' in body)

# 3. "Look now": a look asked for waits for the one running; only those counted
d = types.SimpleNamespace()
runs = []
cls = m.Daemon if hasattr(m, 'Daemon') else None
dmn = object.__new__(cls)
dmn.DIR_STATE_LOCK = m.threading.Lock()
dmn.DIR_STATE_DONE = [0]
dmn._dir_states = lambda by, quiet, force: runs.append(force) or {'checked': 1}
dmn.DIR_STATE_LOCK.acquire()
got = []
t = m.threading.Thread(target=lambda: got.append(cls.dir_states(dmn, force=True)))
t.start()
time.sleep(0.5)
ok('3 asked for while one runs: it waits (not given up)', t.is_alive() and not runs)
dmn.DIR_STATE_DONE[0] += 0
dmn.DIR_STATE_LOCK.release()
t.join(5)
ok('3 ...and runs after it, counted', runs == [True] and dmn.DIR_STATE_DONE[0] == 1, (runs, dmn.DIR_STATE_DONE))
cls.dir_states(dmn, force=False)
ok('3 the hour\'s own look is not counted (the page waits for its own)', runs == [True, False] and dmn.DIR_STATE_DONE[0] == 1)
dmn.DIR_STATE_LOCK.acquire()
ok('3 the hour\'s look, one running: given up at once', cls.dir_states(dmn, force=False) is None)
dmn.DIR_STATE_LOCK.release()

# 4. a group whose name could not be looked up: an error, never 'in none'
D1 = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})


def no_dns(name):
    raise m.LdapError('insufficient access', 50)


D1.group_dns = no_dns
D1.in_group = lambda e, g: False
try:
    D1.wanted_hit({'dn': 'CN=a'}, [{'group': 'VPN Users'}], True)
    ok('4 a group not looked up and in none else: raised', False)
except m.LdapError as e:
    ok('4 a group not looked up and in none else: raised (not "in none of the groups")', 'could not be looked up' in str(e), e)
D1.in_group = lambda e, g: g == 'CN=B,DC=corp,DC=loc'
ok('4 ...in another of the groups: that one, as before',
   D1.wanted_hit({'dn': 'CN=a'}, [{'group': 'VPN Users'}, {'group': 'CN=B,DC=corp,DC=loc'}], True) == {'group': 'CN=B,DC=corp,DC=loc'})


def gone_err(entry):
    raise m.LdapError('busy', 51)


m.CONFIG.update({'admin_group_full': 'OTP-Admins'})
D2 = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})
D2.group_dns = no_dns
D2.in_group = lambda e, g: False
got = m.admin_said_ok(D2, 'x', {'dn': 'CN=a'}, False)
ok('4 the role not read at a sign-in: refused, saying why (not a 500)', got.get('ok') is False and 'groups could not be read' in got.get('said', ''), got)

# 5. a broken slot: cleared only when taken past where it stood
i = SRC.index('def repl_slot_probe(')
body = SRC[i:SRC.index('\ndef ', i + 10)]
ok('5 a moment\'s worker on a broken slot does not clear it (taken past where it stood)',
   "REPL_BROKEN[nm].get('flushed')" in body and 'confirmed_flush_lsn::text AS flushed' in body)
m.REPL_BROKEN.clear()
m.repl_broken_set(store, 'otp_from_1', 'invalid record length', 'b', '2/338BEA00')
m.repl_broken_set(store, 'otp_from_1', 'invalid record length', 'b', '2/FFFFFFFF')
ok('5 ...where it stood kept from when it was found', m.REPL_BROKEN['otp_from_1']['flushed'] == '2/338BEA00', m.REPL_BROKEN)
m.REPL_BROKEN.clear()
i = SRC.index('def ha_repl_state(')
body = SRC[i:SRC.index('\ndef ', i + 10)]
ok('5 what comes in counted stalled while broken, its worker up or not',
   "if broken.get(nm) or not (x.get('enabled') and x.get('running')):" in body)

# 6. the snapshot check: an old copy of the other node's beat is no fork
m.REVERT['seen'].clear()
m.REVERT['fork'].clear()
tl = lambda s: {'g': 'G1', 's': s, 'h': 'h%d' % s, 'p': []}
ok('6 the chain seen', m._rv_peer_check('b', tl(100), time.time(), 1000.0) is None)
ok('6 an older copy (count behind, written before): not a fork', m._rv_peer_check('b', tl(90), time.time(), 900.0) is None)
v = m._rv_peer_check('b', tl(90), time.time(), 1100.0)
ok('6 count behind in a beat written after: a fork, as before', v and v.get('from_s') == 100, v)
ok('6 the newest of the two rows by its beat\'s time', "fnum(r.get('at')) > fnum(best[0].get('at'))" in SRC)

# 7. a checksums job killed by a restart: failed, the cluster not busy for good
m.sums_put(store, {'state': 'running', 'job': 'j1', 'began': m.boot_time() - 60, 'marks': []})
class _Pg(object):
    # sums_tick is PostgreSQL's alone: the store seen as one, its own database underneath
    def __init__(self, real):
        self._r = real
        self.engine = 'postgres'

    def __getattr__(self, k):
        return getattr(self._r, k)


class _St(object):
    def __init__(self, real):
        self._r = real
        self.db = _Pg(real.db)

    def __getattr__(self, k):
        return getattr(self._r, k)


m.sums_tick(types.SimpleNamespace(store=_St(store)))
row = m.sums_row(store, m.node_name())
ok('7 ...ended as failed, saying so', row.get('state') == 'failed' and 'without a word' in row.get('said', ''), row)
ok('7 ...not busy', m.sums_busy(store) == '')
m.sums_put(store, {'state': 'running', 'job': 'j2', 'began': time.time() - 7 * 3600, 'marks': []})
ok('7 running 7 h (killed without a restart): not busy', m.sums_busy(store) == '')
m.sums_put(store, {'state': 'running', 'job': 'j3', 'began': time.time() - 60, 'marks': []})
ok('7 running a minute: busy, as before', m.sums_busy(store) == m.node_name())
store.drop_meta('host:sums:node:' + m.node_name())
m.sums_put(store, {'state': 'done', 'size': 5, 'size_words': '35.0 MB', 'ended': time.time()})
got = m.sums_jobs(store).get(m.node_name()) or {}
ok('7 the size said in its step', got.get('size_words') == '35.0 MB', got)

# 8. an upgrade's turn timed from when it came
now = time.time()
store.set_meta('upgrade:plan', json.dumps({'id': 'p1', 'order': ['a', 'b'], 'at': now - 900, 'by': 't'}))
store.set_meta('upgrade:node:a', json.dumps({'id': 'p1', 'state': 'done', 'at': now - 30}))
plan = m.upgrade_plan(store)
ok('8 the second node\'s turn came 30 s ago: not "stuck"', not plan.get('stuck'), plan.get('stuck'))
store.set_meta('upgrade:node:a', json.dumps({'id': 'p1', 'state': 'done', 'at': now - 600}))
was = m.upgrade_stuck_why
m.upgrade_stuck_why = lambda s, n: 'x'
plan = m.upgrade_plan(store)
m.upgrade_stuck_why = was
ok('8 ...10 min ago: said, counted from then', plan.get('stuck') and 550 < plan['stuck']['for_s'] < 700, plan.get('stuck'))

# 9. the pages
js = open(V + '/web/assets/admin.js', encoding='utf-8').read()
core = open(V + '/web/assets/core.js', encoding='utf-8').read()
ok('9 the checksums card asked again only while its pane is open', "if (paneLive('db')) loadDbSums();" in js)
ok('9 ...one answer lost: what was shown stays', "if (DS.d) { dsAgain(10000); return; }" in js)
ok('9 the window closed during "Start again": no error', "if (!PVW) return;                     /* the window closed meanwhile" in js)
ok('9 Clear lit by a time range too', "tp.addEventListener('tpchange', paint)" in js and "dispatchEvent(new Event('tpchange'))" in core)
ok('9 "Look now" never waits for ever', 'Date.now() - w.from > 1800000' in js)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
