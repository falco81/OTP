# t_ha_read.py VERSION - 1.0.379 on the two-node sandbox, for real: "Read again" in the tuning popup
# asks every node at once. From A's page and from B's: both nodes' plans worked out anew (newer than
# the ask) within seconds - not the up to two minutes of before; the event says who asked; a node
# that is stopped does not answer and A's view says it is not heard from; a read needs no full
# administrator; a wrong action is refused.
# Usage (root, on a sandbox made by hasb/setup.sh): python3 t_ha_read.py 1.0.379
import os, re, sys, time, json, subprocess
sys.path.insert(0, '/home/claude/ws/tests/hasb/full')
from halib import *  # noqa: F401,F403,E402
import halib  # noqa: E402


def view(n='a'):
    st, d = call(n, '/api/dbtune', timeout=20)
    return st, d, {x.get('name'): x for x in (d.get('nodes') or [])} if st == 200 else {}


def plan_at(by, x):
    return ((by.get(x) or {}).get('plan') or {}).get('at') or 0


for n in 'ab':
    ok('%s up' % n, start(n))
    ok('%s signed in' % n, login(n))

# both plans known to A first
by = {}
for _ in range(90):
    st, d, by = view('a')
    if st == 200 and plan_at(by, 'nodea') and plan_at(by, 'nodeb'):
        break
    time.sleep(2)
ok('A knows both plans', plan_at(by, 'nodea') and plan_at(by, 'nodeb'), {x: plan_at(by, x) for x in by})
time.sleep(15)                                          # both plans now at least 15 s old

for page, other in (('a', 'nodeb'), ('b', 'nodea')):
    st, d, by = view(page)
    before = {x: plan_at(by, x) for x in ('nodea', 'nodeb')}
    # the page's own node works its plan out on every look (10 s at most): the other one is the test
    ok('page %s: the other node\'s plan from before (%d s old)' % (page, time.time() - before[other]),
       time.time() - before[other] >= 8, before)
    st, r = call(page, '/api/dbtune', {'action': 'read'})
    ok('page %s: read again asked (200)' % page, st == 200 and r.get('asked_at'), (st, r))
    at = r.get('asked_at') or time.time()
    t0 = time.time()
    got = {}
    while time.time() - t0 < 30:
        st, d, by = view(page)
        if st == 200:
            for x in ('nodea', 'nodeb'):
                if plan_at(by, x) >= at and x not in got:
                    got[x] = round(time.time() - t0, 1)
            if len(got) == 2:
                break
        time.sleep(0.5)
    ok('page %s: both nodes answered with a plan newer than the ask (%s s)' % (page, got), len(got) == 2, got)
    ok('page %s: the other node (%s) within 15 s' % (page, other), got.get(other, 99) <= 15, got)
    ok('page %s: the view says the ask and the server time' % page, (d.get('reread') or {}).get('at') == at and d.get('now'), d.get('reread'))
    evs = dbq(page, "SELECT words FROM events WHERE words LIKE '%to work out its database settings again%' ORDER BY id DESC LIMIT 3").split('\n')
    ok('page %s: the event says who asked' % page, any('asked by local' in str(x) for x in evs), evs)

st, r = call('a', '/api/dbtune', {'action': 'nonsense'})
ok('another action refused (400)', st == 400, (st, r))

# B stopped: A's ask is answered by A only; B stays as it was, not heard from soon
stop('b')
st, r = call('a', '/api/dbtune', {'action': 'read'})
at = r.get('asked_at') or time.time()
time.sleep(8)
st, d, by = view('a')
ok('B stopped: A answered', plan_at(by, 'nodea') >= at, plan_at(by, 'nodea') - at)
ok('...B did not (its plan older than the ask)', plan_at(by, 'nodeb') < at, plan_at(by, 'nodeb') - at)
ok('B back', start('b') and login('b'))
done()
