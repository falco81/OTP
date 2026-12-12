"""1.0.360: the heartbeats' chain that tells a node put back to a snapshot - its logic, two nodes
simulated in one process (each node's REVERT state swapped in and out; the heartbeat rows kept in a
dict as the two databases would hold them, replication done by hand).

Run: python3 t_chain.py VERSION"""
import copy, json, os, sys, tempfile, time

V = '/home/claude/build/out/otp-%s' % (sys.argv[1] if len(sys.argv) > 1 else '1.0.360')
R = []


def ok(w, c, more=''):
    R.append(bool(c))
    print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:400]))


tmp = tempfile.mkdtemp(prefix='otp-r360c-')
os.environ.update(OTP_STATE=tmp, OTP_CONFIG=tmp + '/config.json', OTP_LOGDIR=tmp, OTP_RUN=tmp + '/run',
                  OTP_STAY_ROOT='1')
json.dump({'db_engine': 'sqlite'}, open(tmp + '/config.json', 'w'))
sys.path.insert(0, V)
_argv, sys.argv = sys.argv, ['x']
import otp  # noqa: E402
sys.argv = _argv
otp.load_config(saved=None)

otp.CONFIG['ha_mode'] = 'replicated'
otp.CONFIG['ha_peer'] = '10.0.0.2'
otp.REVERT_HOLD_S = 0.0                      # verdicts at the second look (the hold is tested apart)
otp.REVERT_FAR_S = 10 ** 9                   # no far read (no peer database here)
otp.REVERT['far_at'] = time.monotonic()


class Db:
    """One node's database: meta rows only."""
    def __init__(self):
        self.meta = {}


class Store:
    def __init__(self, db):
        self.d = db
        self.events = []

    def get_meta(self, k, default=None):
        return self.d.meta.get(k, default)

    def set_meta(self, k, v):
        self.d.meta[k] = v

    def add_event(self, kind, words, level='info', who=None):
        self.events.append((kind, level, words))


DBS = {'a': Db(), 'b': Db()}
STORES = {'a': Store(DBS['a']), 'b': Store(DBS['b'])}
STATE = {'a': copy.deepcopy(otp.REVERT), 'b': copy.deepcopy(otp.REVERT)}
FRESH = copy.deepcopy(otp.REVERT)               # a daemon just started
CUR = ['a']


def nodes_of(n):
    def f(store):
        out = []
        for k, v in DBS[n].meta.items():
            if k.startswith('node:'):
                b = json.loads(v)
                b.update(name=k[5:], me=(k[5:] == n), alive=True, age=0)
                out.append(b)
        return out
    return f


def be(n):
    """Switch the process to node n."""
    if CUR[0] != n:
        STATE[CUR[0]] = otp.REVERT.copy()
    CUR[0] = n
    otp.REVERT.clear()
    otp.REVERT.update(STATE[n])
    otp.node_name = lambda n=n: n
    otp.this_node_name = lambda n=n: n
    otp.ha_nodes = nodes_of(n)


def beat(n):
    be(n)
    st = STORES[n]
    b = {'at': time.time(), 'version': otp.__version__}
    with otp.REVERT_LOCK:
        link = otp.revert_stamp(st, b)
        st.set_meta('node:' + n, json.dumps(b))
        otp.revert_stamped(link)
    otp.revert_check(st)
    STATE[n] = otp.REVERT.copy()


def repl(src, dst):
    """Replication: src's own heartbeat row onto dst."""
    k = 'node:' + src
    if k in DBS[src].meta:
        DBS[dst].meta[k] = DBS[src].meta[k]


def rounds(n=3, both=True):
    for _ in range(n):
        beat('a'); repl('a', 'b')
        beat('b'); repl('b', 'a')


def view(n):
    be(n)
    return otp.revert_view(STORES[n])


otp.revert_aside = lambda: False          # others_in_service needs the real database
# ---------------------------------------------------------------------------------------------
rounds(5)
va, vb = view('a'), view('b')
ok('two nodes beating and replicating: nothing found on either', not va['self'] and not vb['self']
   and not va['forks'] and not vb['forks'], (va, vb))
ok('each node keeps a chain that goes on (s counts the beats)', va['s'] == 5 and vb['s'] == 5, (va['s'], vb['s']))
ok('each checks the other: watching the other node', 'b' in va['watching'] and 'a' in vb['watching'])

# A daemon restart (no revert): the chain is read back from its own row and goes on.
be('b'); STATE['b'] = copy.deepcopy(otp.REVERT); STATE['b'].update(loaded=False, g='', s=0, h='', p=[], seen={}, fork={})
rounds(3)
va, vb = view('a'), view('b')
ok('a restart of the daemon: no verdict, the same chain goes on', not va['self'] and not vb['self']
   and not va['forks'] and not vb['forks'] and vb['s'] == 8, (va, vb))

# ---- b put back to a snapshot ----------------------------------------------------------------
snap_db = copy.deepcopy(DBS['b'].meta)
snap_state = copy.deepcopy(STATE['b'])
rounds(6)                                  # b goes on 6 beats; a has seen them all
DBS['b'].meta = snap_db                    # the VM reverted: its disk as it was ...
STATE['b'] = snap_state                    # ... and its memory too (a snapshot with memory)
STATE['b'].update(loaded=False)            # (or booted from it: read back from the row)
beat('b')                                  # b beats from the old point
va, vb = view('a'), view('b')
ok('b just put back, nothing came over yet: no verdict yet', not vb['self'])
repl('a', 'b')                             # a's newer row arrives at b (its seen of b: 14)
beat('b')
beat('b')
vb = view('b')
ok('b finds it went back (the other node had seen further on)', bool(vb['self']), vb)
ok('b: how far behind, in beats and time', vb['self'] and vb['self']['seen_s'] >= 12 and
   vb['self']['here_s'] < 14 and vb['self']['behind_s'] > 0, vb['self'])
ok('b: an event of level error written', any(e[1] == 'error' and 'put back to an older copy' in e[2]
                                             for e in STORES['b'].events), STORES['b'].events[-3:])
ok('b: the problem on top of every page', 'put back to an older copy of its disk' in (otp.revert_problem() or ''))
repl('b', 'a')                             # b's row (gone back) reaches a
beat('a'); beat('a')
va = view('a')
ok('a finds that b went back (its chain came back shorter)', 'b' in va['forks'], va)
ok('a: its problem says b went back', any('b went back' in x for x in otp.revert_peer_problems()))
rounds(1)                                  # the findings go into the rows at the next beats
rows = nodes_of('a')(None)
fr = otp.revert_from_rows(rows)
ok('from the rows alone (CLI, alerts): b put back', 'b' in fr and 'a' not in fr, fr)
ok('a itself: nothing found', not va['self'])

# ---- b rebuilt from a: over ----------------------------------------------------------------
be('b')
DBS['b'].meta = copy.deepcopy(DBS['a'].meta)   # the rebuild copies a's rows (a's copy of b's row)
otp.revert_reset('rebuilt from the other node')
STATE['b'] = otp.REVERT.copy()
rounds(3)
va, vb = view('a'), view('b')
ok('after the rebuild: b has a new chain, nothing found on b', not vb['self'], vb)
ok('after the rebuild: a takes b\'s new chain, its finding over', 'b' not in va['forks'], va)
ok('after the rebuild: from the rows, nothing', not otp.revert_from_rows(nodes_of('a')(None)))

# ---- the same beat with another hash (put back, then as many beats written again) ----------
snap_db = copy.deepcopy(DBS['b'].meta); snap_state = copy.deepcopy(STATE['b'])
rounds(2)
DBS['b'].meta = snap_db; STATE['b'] = snap_state
beat('b'); beat('b')                       # b writes again the 2 beats a saw - other hashes
repl('b', 'a'); beat('a'); beat('a')
va = view('a')
ok('same count, other hash: a finds b went back', 'b' in va['forks'], va)
repl('a', 'b'); beat('b'); beat('b')
vb = view('b')
ok('same count, other hash: b finds it too (told, or by the hash)', bool(vb['self']), vb)
be('b'); otp.revert_reset('rebuilt'); STATE['b'] = otp.REVERT.copy(); DBS['b'].meta = copy.deepcopy(DBS['a'].meta)
rounds(3)
ok('rebuilt again: clean', not view('b')['self'] and 'b' not in view('a')['forks'])

# ---- put back, then rebuilt by the command line: the daemon stopped, the rows copied over, the
# daemon started afresh and reading its own row back (1.0.362) -------------------------------
if hasattr(otp, 'revert_rebuilt'):
    snap_db = copy.deepcopy(DBS['b'].meta); snap_state = copy.deepcopy(STATE['b'])
    rounds(3)
    DBS['b'].meta = snap_db; STATE['b'] = copy.deepcopy(FRESH)     # put back and started
    for _ in range(3):
        beat('b'); repl('b', 'a'); beat('a'); repl('a', 'b')
    ok('put back once more: found on both', bool(view('b')['self']) and 'b' in view('a')['forks'],
       (view('a'), view('b')))

    class LocalB:
        def value(self, sql, args=()):
            return DBS['b'].meta.get(args[0])

        def run(self, sql, args=()):
            DBS['b'].meta[args[1]] = args[0]

    be('b')
    DBS['b'].meta = copy.deepcopy(DBS['a'].meta)                     # a's rows, its copy of b's too
    otp.revert_rebuilt(LocalB())
    STATE['b'] = copy.deepcopy(FRESH)                                # the daemon started again
    rounds(4)
    va, vb = view('a'), view('b')
    ok('rebuilt by the command line: b starts a new chain, nothing found on b', not vb['self'], vb)
    ok('rebuilt by the command line: a takes it, its finding over', 'b' not in va['forks'], va)
    ok('rebuilt by the command line: from the rows, nothing',
       not otp.revert_from_rows(nodes_of('a')(None)), otp.revert_from_rows(nodes_of('a')(None)))

# ---- a copy put back on purpose: its rows rewritten - not a snapshot -----------------------
copy_a = copy.deepcopy(DBS['a'].meta)
rounds(4)
be('a')
DBS['a'].meta.update({k: v for k, v in copy_a.items() if k.startswith('node:')})


class FakeDb:
    def rows(self, sql, args=()):
        return [{'k': k, 'v': v} for k, v in DBS['a'].meta.items() if k.startswith('node:')]


STORES['a'].db = FakeDb()
otp.in_cluster = lambda store=None: True
otp.revert_after_restore(STORES['a'], 'a copy put back by test')
STATE['a'] = otp.REVERT.copy()
for k in ('node:a', 'node:b'):
    DBS['b'].meta[k] = DBS['a'].meta[k]    # the restore's rows go over to b too
rounds(4)
va, vb = view('a'), view('b')
ok('a copy put back on purpose: not taken for a snapshot on either node', not va['self'] and not vb['self']
   and not va['forks'] and not vb['forks'], (va, vb))

# ---- the row rewritten under a running daemon (a rebuild by the command line): a new chain -
g0 = view('a')['g']
be('a')
DBS['a'].meta['node:a'] = DBS['b'].meta['node:a']   # b's copy of a's row - one beat behind?
rounds(1)
beat('a')
rows_a = json.loads(DBS['a'].meta['node:a'])
ok('a row written by something else: the node starts a new chain', view('a')['g'] != g0 or
   rows_a['tl']['g'] == g0, (g0, view('a')['g']))
rounds(3)
ok('... and no verdict anywhere', not view('a')['self'] and not view('b')['self'] and not view('a')['forks']
   and not view('b')['forks'])

# ---- set aside by hand ----------------------------------------------------------------------
snap_db = copy.deepcopy(DBS['b'].meta); snap_state = copy.deepcopy(STATE['b'])
rounds(4)
DBS['b'].meta = snap_db; STATE['b'] = snap_state; STATE['b'].update(loaded=False)
beat('b'); repl('a', 'b'); beat('b'); beat('b')
ok('put back again: found', bool(view('b')['self']))
be('b')
otp.heartbeat = lambda store, daemon=None: None
otp.revert_set_aside(STORES['b'], 'falco')
STATE['b'] = otp.REVERT.copy()
ok('set aside: an event says who', any('falco set aside' in e[2] for e in STORES['b'].events))
rounds(4)
ok('set aside: b clean, and a takes b\'s new chain', not view('b')['self'] and 'b' not in view('a')['forks'])

# ---- a node of a version before 1.0.360: nothing checked, nothing said ----------------------
old = json.loads(DBS['a'].meta['node:b'])
for k in ('tl', 'seen', 'fork', 'revert'):
    old.pop(k, None)
DBS['a'].meta['node:b'] = json.dumps(old)
beat('a'); beat('a')
va = view('a')
ok('the other node of an older version: no verdict, its chain unknown', not va['self'] and not va['forks']
   and va.get('chains', {}).get('b') is False, va)

# ---- replication paused one way for 50 beats, then resumed: nothing is found -----------------
rounds(2)
for _ in range(50):
    beat('a'); repl('a', 'b'); beat('b')        # b -> a stopped
repl('b', 'a'); rounds(3)
for _ in range(50):
    beat('a'); beat('b'); repl('b', 'a')        # a -> b stopped
repl('a', 'b'); rounds(3)
for _ in range(7):
    beat('a'); beat('b')                        # both ways stopped, then a burst
rounds(3)
va, vb = view('a'), view('b')
ok('replication paused (one way, the other, both) and resumed: no verdict', not va['self'] and not vb['self']
   and not va['forks'] and not vb['forks'] and not va['checking'] and not vb['checking'], (va, vb))

# ---- the hold: a verdict is said only once it lasted --------------------------------------
otp.REVERT_HOLD_S = 3600.0
rounds(3)
snap_db = copy.deepcopy(DBS['b'].meta); snap_state = copy.deepcopy(STATE['b'])
rounds(3)
DBS['b'].meta = snap_db; STATE['b'] = snap_state; STATE['b'].update(loaded=False)
beat('b'); repl('a', 'b'); beat('b'); beat('b')
vb = view('b')
ok('with a hold of an hour: not said yet, but being checked', not vb['self'] and 'self' in vb['checking'], vb)

# ---- one node / one shared database: nothing at all ---------------------------------------
otp.CONFIG['ha_mode'] = ''
b = {}
ok('one node: no chain written into the heartbeat', otp.revert_stamp(STORES['a'], b) is None and 'tl' not in b)
ok('one node: the view says off', otp.revert_view(STORES['a']) == {'on': False})
otp.CONFIG['ha_mode'] = 'shared'
ok('one shared database: off too', otp.revert_stamp(STORES['a'], {}) is None)

print('ALL %d / %d' % (sum(R), len(R)))
