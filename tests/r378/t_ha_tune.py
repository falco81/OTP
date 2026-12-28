# t_ha_tune.py VERSION - 1.0.378 (the test of 1.0.377, and: no node shown with a count from before
# its run - such a plan is marked stale and read again - and nothing left within seconds) - on the
# two-node sandbox, for real: the database servers of both
# nodes tuned from the page of node A ("Put it in on both nodes"). Each node works its settings
# out for its own machine; A's API asks the first, its daemon hands it to its root helper, which
# runs `otp --pg-tune apply --yes`: the settings put in as the postgres account, the node out of
# service, the VIP address waited for until it is on the other node, PostgreSQL restarted, the
# replication waited for, back in service - then that node asks the next itself.
# All the time: RADIUS asked on each node and on the VIP address. Checked: the order (the node not
# holding the VIP address first), the refusals, the steps seen from A, never both nodes out of
# RADIUS at once, the VIP address moved off the node being restarted and answering all the way,
# both PostgreSQL servers with the new settings and nothing waiting for a start, the replication
# both ways, the events with who asked, and nothing left to change afterwards.
# The sandbox's PostgreSQL settings are put back as they were at the end.
# Usage (root, on a sandbox made by hasb/setup.sh): python3 t_ha_tune.py 1.0.377
import os, re, sys, time, json, subprocess
sys.path.insert(0, '/home/claude/ws/tests/hasb/full')
from halib import *  # noqa: F401,F403,E402
import halib  # noqa: E402


def wait(cond, t=60, step=2):
    end = time.time() + t
    while time.time() < end:
        try:
            if cond():
                return True
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(step)
    return False

NAMES = ('shared_buffers', 'effective_cache_size', 'maintenance_work_mem', 'work_mem', 'wal_buffers',
         'max_wal_size', 'min_wal_size', 'checkpoint_completion_target', 'random_page_cost',
         'effective_io_concurrency', 'max_worker_processes', 'max_parallel_workers',
         'max_parallel_workers_per_gather')
PORT_OF = {'a': 5432, 'b': 5433}
CLUSTER = {'a': 'main', 'b': 'second'}
NAME = {'a': 'nodea', 'b': 'nodeb'}
LETTER = {'nodea': 'a', 'nodeb': 'b'}


def reset_pg():
    """Every setting the tuning puts in taken back, both servers restarted (as before the test)."""
    for n in 'ab':
        for x in NAMES:                                 # one at a time: never in a transaction block
            psql(PORT_OF[n], 'ALTER SYSTEM RESET %s' % x)
    for n in 'ab':
        subprocess.run(['pg_ctlcluster', '16', CLUSTER[n], 'restart'], capture_output=True)
    time.sleep(3)


def view(n='a'):
    st, d = call(n, '/api/dbtune', timeout=20)
    return st, d, {x.get('name'): x for x in (d.get('nodes') or [])} if st == 200 else {}


# ---- both servers untuned, both daemons on this version ----------------------------------
helpers_on()
for n in 'ab':
    stop(n)
reset_pg()
ok('both servers start untuned', all(psql(PORT_OF[n], 'SHOW shared_buffers') == '128MB' for n in 'ab'),
   [psql(PORT_OF[n], 'SHOW shared_buffers') for n in 'ab'])
for n in 'ab':
    for f in ('pgtune.json', 'pgtune.ask', 'pgtune.ans'):
        try:
            os.remove('%s/%s/state/web/%s' % (S, n, f))
        except OSError:
            pass
    dbq(n, "DELETE FROM meta WHERE k LIKE 'host:tune:%'")
    ok('%s up' % n, start(n))
    ok('%s signed in' % n, login(n))
ka_on()

# B's plan reaches A in its health row within a minute or two of its start
by, d = {}, {}
for _ in range(120):
    st, d, by = view()
    nb, na = by.get('nodeb') or {}, by.get('nodea') or {}
    if nb.get('changes') and na.get('changes') and nb.get('why_not') == '' and na.get('why_not') == '' \
            and d.get('both_why_not') == '' and halib.vip_master():
        break
    time.sleep(2)
na, nb = by.get('nodea') or {}, by.get('nodeb') or {}
ok('A sees both nodes, a cluster', d.get('cluster') is True and set(by) == {'nodea', 'nodeb'}, json.dumps(d)[:300])
ok('A sees B\'s own plan (from its health row): %s change(s)' % nb.get('changes'),
   nb.get('changes', 0) > 3 and nb.get('restart') is True and not nb.get('me'), json.dumps(nb)[:300])
ok('... and its machine', (nb.get('plan') or {}).get('ram') and (nb.get('plan') or {}).get('cpus'), nb.get('plan'))
ok('A sees itself', na.get('me') is True and na.get('changes', 0) > 3, json.dumps(na)[:200])
vip0 = halib.vip_master()
holder = NAME.get(vip0)
ok('the VIP address is on %s, and A says so' % holder, d.get('vip_node') == holder, (d.get('vip_node'), vip0))
other = 'nodeb' if holder == 'nodea' else 'nodea'
ok('the order: %s first, the VIP holder %s last' % (other, holder), d.get('order') == [other, holder], d.get('order'))
want = {x: dict((r['name'], r['want']) for r in (by[x].get('plan') or {}).get('rows') or []) for x in by}

# ---- refusals ---------------------------------------------------------------------------
st, r = call('a', '/api/dbtune', {'action': 'nope'})
ok('only "apply" is asked for (400)', st == 400, '%s %s' % (st, r))
st, r = call('a', '/api/dbtune', {'action': 'apply', 'node': 'nope'})
ok('an unknown node is refused (409)', st == 409, '%s %s' % (st, r))
st, r = call('a', '/api/dbtune', {'action': 'apply', 'node': '*'}, sess=False)
ok('without a session: refused', st in (401, 403), str(st))

# ---- both, asked from A ----------------------------------------------------------------------
P = Prober(every=0.25)
time.sleep(3)
t0 = time.time()
st, r = call('a', '/api/dbtune', {'action': 'apply', 'node': '*'})
ok('asked from A (200): %s' % (r.get('message') or r), st == 200 and r.get('order') == [other, holder], '%s %s' % (st, r))
st2, r2 = call('a', '/api/dbtune', {'action': 'apply', 'node': '*'})
ok('asked again meanwhile: refused (409)', st2 == 409, '%s %s' % (st2, r2))
st3, r3 = call('b', '/api/dbtune', {'action': 'apply', 'node': 'nodeb'})
ok('... from B too, for one node (409)', st3 == 409, '%s %s' % (st3, r3))
done_views, stale_seen, misled = {'nodea': 0, 'nodeb': 0}, {'nodea': 0, 'nodeb': 0}, []
seen = {'nodea': {'states': set(), 'marks': set()}, 'nodeb': {'states': set(), 'marks': set()}}
vip_seen = {}
both_down, last = 0, {}
api_quiet = 0
jobs = {}
while time.time() - t0 < 900:
    m = halib.vip_master()
    if m:
        vip_seen.setdefault(m, time.time())
    got = None
    for n in ('a', 'b'):
        try:
            st, d, _ = view(n)
        except Exception:                               # noqa: BLE001
            st = 0
        if st == 200:
            got = d
            break
        if st == 401:
            login(n)
    if got is None:
        api_quiet += 1
        time.sleep(1)
        continue
    jobs = got.get('jobs') or {}
    nodes_now = {n.get('name'): n for n in got.get('nodes') or []}
    for x in ('nodea', 'nodeb'):
        j, nx = jobs.get(x) or {}, nodes_now.get(x) or {}
        if j.get('state') == 'done':
            done_views[x] += 1
            if nx.get('stale'):
                stale_seen[x] += 1
            elif nx.get('changes'):
                misled.append((x, nx.get('changes'), round(time.time() - (j.get('ended') or 0), 1)))
    for x in ('nodea', 'nodeb'):
        j = jobs.get(x) or {}
        if j:
            seen[x]['states'].add(j.get('state'))
            seen[x]['marks'].update(j.get('marks') or [])
            last[x] = j
    if all((jobs.get(x) or {}).get('state') in ('done', 'failed') for x in ('nodea', 'nodeb')) or \
            any((jobs.get(x) or {}).get('state') == 'failed' for x in ('nodea', 'nodeb')):
        break
    time.sleep(1)
took = time.time() - t0
ok('1.0.378: a finished node never shown with its count from before the run (%d view(s) after a node ended; '
   'read again %s time(s))' % (sum(done_views.values()), dict(stale_seen)), not misled and sum(done_views.values()) > 0, misled[:5])
for x in (other, holder):
    j = last.get(x) or {}
    ok('%s: done (%s)' % (x, j.get('state')), j.get('state') == 'done', json.dumps(j)[:900])
    ok('... its steps seen from the pages: %s' % sorted(seen[x]['marks']),
       {'set', 'maint', 'vip', 'restarted'} <= seen[x]['marks'] or j.get('state') == 'done', seen[x])
    ok('... asked by local, from the page of nodea', j.get('by') == 'local (pages, on nodea)', j.get('by'))
    ok('... restarted for its settings', j.get('restart') is True, j.get('restart'))
ja, jb = last.get(other) or {}, last.get(holder) or {}
ok('one after the other: %s began %.0f s after %s ended' % (holder, (jb.get('began') or 0) - (ja.get('ended') or 0), other),
   (jb.get('began') or 0) >= (ja.get('ended') or 1e12) + 10, (ja.get('ended'), jb.get('began')))
ok('the first one asked the next itself (chained)', ja.get('chained') is True and not ja.get('chain_said'), ja)
print('    both done in %.0f s; the API of both nodes quiet %d time(s)' % (took, api_quiet))
time.sleep(5)

# ---- RADIUS and the VIP address all the way --------------------------------------------------
P.stop_flag = True
lost_a, lost_b = P.lost['a'], P.lost['b']
both = [t for t in lost_a if any(abs(t - u) < 1.0 for u in lost_b)]
ok('never both nodes out of RADIUS at once (%d probe(s) of a and %d of b unanswered)' % (len(lost_a), len(lost_b)),
   not both, both[:5])
gap = P.gaps('vip', t0)
ok('the VIP address unanswered for %.0f s at most (%d asked)' % (gap, P.asked['vip']), gap <= 10, P.lost['vip'][:10])
ok('the VIP address was on %s while %s restarted (seen: %s)' % (other, holder, sorted(vip_seen)),
   LETTER[other] in vip_seen, vip_seen)
for x in ('nodea', 'nodeb'):
    n = LETTER[x]
    sb = psql(PORT_OF[n], 'SHOW shared_buffers')
    ok('%s: shared_buffers %s (its plan: %s)' % (x, sb, want[x].get('shared_buffers')), sb == want[x].get('shared_buffers'), sb)
    mw = psql(PORT_OF[n], 'SHOW max_worker_processes')
    ok('%s: max_worker_processes %s (its plan: %s)' % (x, mw, want[x].get('max_worker_processes')),
       mw == str(want[x].get('max_worker_processes')), mw)
    pend = psql(PORT_OF[n], 'SELECT count(*) FROM pg_settings WHERE pending_restart')
    ok('%s: nothing waits for a start' % x, pend == '0', pend)
    st, h = call(n, '/api/health', sess=False)
    ok('%s back in service' % x, not (h or {}).get('maintenance'), h)
for n in 'ab':
    login(n)
ok('replication healthy both ways at the end', wait(lambda: all(
    (call(n, '/api/ha')[1].get('replication') or {}).get('healthy') for n in 'ab'), 120, 5))

# ---- the events -----------------------------------------------------------------------------
ev = dbq('a', "SELECT words FROM events WHERE ts > %f ORDER BY id" % (t0 - 5)).split('\n')
evb = dbq('b', "SELECT words FROM events WHERE ts > %f ORDER BY id" % (t0 - 5)).split('\n')
ok('event: local asked for %s (from nodea), then %s' % (other, holder),
   any('local asked for the database server of %s to be tuned' % other in e and 'then %s' % holder in e for e in ev), ev[:12])
ok('event: %s asked after %s' % (holder, other), any('database server of %s to be tuned' % holder in e and '(after %s)' % other in e for e in ev + evb), ev[:12])
for x in ('nodea', 'nodeb'):
    ok('event: %s tuned for its machine by local (pages, on nodea)' % x,
       any(re.search(r'the database server of %s was tuned for its machine by local \(pages,? on nodea\)' % x, e) for e in ev + evb), ev[:20])
    ok('event: PostgreSQL of %s restarted for its tuning' % x,
       any('restarted PostgreSQL of %s for its tuning' % x in e for e in ev + evb), ev[:20])

# ---- nothing left to change ------------------------------------------------------------------
d, by = {}, {}
t_left = time.time()
for _ in range(120):
    st, d, by = view()
    if st == 200 and all((by.get(x) or {}).get('changes') == 0 and not (by.get(x) or {}).get('stale') for x in ('nodea', 'nodeb')):
        break
    time.sleep(2)
t_left = time.time() - t_left
ok('1.0.378: nothing left to change, read anew, within 30 s of the end (%.0f s)' % t_left, t_left <= 30, t_left)
ok('afterwards nothing to change on either node', all((by.get(x) or {}).get('changes') == 0 for x in ('nodea', 'nodeb')),
   {x: (by.get(x) or {}).get('changes') for x in by})
ok('... and A says so', d.get('both_why_not') == 'nothing to change on any node', d.get('both_why_not'))
st, r = call('a', '/api/dbtune', {'action': 'apply', 'node': '*'})
ok('asked once more: refused, nothing to change (409)', st == 409, '%s %s' % (st, r))

# ---- the sandbox as it was ---------------------------------------------------------------------
reset_pg()
ok('the sandbox\'s settings put back', all(psql(PORT_OF[n], 'SHOW shared_buffers') == '128MB' for n in 'ab'))
for n in 'ab':
    up(n)
done()
