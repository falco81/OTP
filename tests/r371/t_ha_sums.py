# t_ha_sums.py VERSION - 1.0.371 on the two-node sandbox, for real: the data checksums of node B
# switched on from the pages of node A. A's API asks; B's daemon takes the ask up and hands it
# to B's root helper, which runs `otp --pg-checksums on --yes` (B into maintenance, PostgreSQL
# 'second' stopped, pg_checksums --enable, started, replication waited for, back in service).
# Checked: the refusals before and during, the steps seen from A while it goes, PostgreSQL of B
# with checksums on afterwards, B back in service, the replication both ways, the events with
# who asked, and node A's PostgreSQL never touched.
# Usage (root, on a sandbox made by hasb/setup.sh): python3 t_ha_sums.py 1.0.371
import os, sys, time, json, subprocess
sys.path.insert(0, '/home/claude/ws/tests/hasb/full')
from halib import *  # noqa: F401,F403,E402

B_DIR = '/var/lib/postgresql/16/second'
TOOL = '/usr/lib/postgresql/16/bin/pg_checksums'


def sums_on(port):
    return psql(port, 'SHOW data_checksums')


# ---- B's PostgreSQL without checksums, both daemons on this version ----------------------
helpers_on()
for n in 'ab':
    stop(n)
a_before = sums_on(5432)
if sums_on(5433) == 'on':
    subprocess.run(['pg_ctlcluster', '16', 'second', 'stop'], check=True)
    subprocess.run(['runuser', '-u', 'postgres', '--', TOOL, '--disable', '-D', B_DIR], check=True,
                   capture_output=True)
    subprocess.run(['pg_ctlcluster', '16', 'second', 'start'], check=True)
ok('B starts without checksums', sums_on(5433) == 'off', sums_on(5433))
for n in 'ab':
    for f in ('pgsums.json', 'pgsums.ask', 'pgsums.ans'):
        try:
            os.remove('%s/%s/state/web/%s' % (S, n, f))
        except OSError:
            pass
    ok('%s up' % n, start(n))
    ok('%s signed in' % n, login(n))


def view():
    st, d = call('a', '/api/dbsums')
    return st, d, {x.get('name'): x for x in (d.get('checksums') or [])}


# B's health row says off within a minute or two of its start
nb = {}
for _ in range(120):
    st, d, by = view()
    nb = by.get('nodeb') or {}
    if nb and not nb.get('unknown') and nb.get('on') is False and nb.get('why_not') == '':
        break
    time.sleep(2)
ok('A sees B off and switchable', nb.get('on') is False and nb.get('why_not') == '', json.dumps(nb)[:300])
na = by.get('nodea') or {}
ok('A sees itself', na.get('me') is True and 'why_not' in na, json.dumps(na)[:200])

# ---- refusals ---------------------------------------------------------------------------
st, r = call('a', '/api/dbsums', {'action': 'on', 'node': 'nope'})
ok('an unknown node is refused (409)', st == 409, '%s %s' % (st, r))
st, r = call('a', '/api/dbsums', {'action': 'off', 'node': 'nodeb'})
ok('only "on" is asked for', st in (400, 409), '%s %s' % (st, r))
st, r = call('a', '/api/dbsums', {'action': 'on', 'node': 'nodeb'}, sess=False)
ok('without a session: refused', st in (401, 403), str(st))

# ---- asked from A, for B ----------------------------------------------------------------
t0 = time.time()
st, r = call('a', '/api/dbsums', {'action': 'on', 'node': 'nodeb'})
ok('asked from A (200)', st == 200 and 'nodeb' in (r.get('message') or ''), '%s %s' % (st, r))
st2, r2 = call('a', '/api/dbsums', {'action': 'on', 'node': 'nodeb'})
ok('asked twice: the second refused', st2 == 409, '%s %s' % (st2, r2))
seen_states, seen_marks, refused_a, job = set(), set(), None, {}
while time.time() - t0 < 300:
    st, d, by = view()
    if st == 200:
        job = (d.get('jobs') or {}).get('nodeb') or {}
        seen_states.add(job.get('state'))
        seen_marks.update(job.get('marks') or [])
        if refused_a is None and job.get('state') == 'running':
            sa, ra = call('a', '/api/dbsums', {'action': 'on', 'node': 'nodea'})
            refused_a = (sa, ra)
        if job.get('state') in ('done', 'failed'):
            break
    time.sleep(1)
took = time.time() - t0
ok('the job ends done', job.get('state') == 'done', json.dumps(job)[:600])
ok('A saw it running', 'running' in seen_states, str(seen_states))
ok('every step marked', {'maint', 'stopped', 'written', 'started', 'repl', 'back'} <= set(job.get('marks') or []) | seen_marks,
   str(sorted(seen_marks)))
ok('asked by the admin from A', job.get('by') == 'local (pages, on nodea)', job.get('by'))
ok('its lines kept', any('checksum' in x for x in job.get('lines') or []), str((job.get('lines') or [])[-3:]))
ok('while it ran, A itself was refused', refused_a is not None and refused_a[0] == 409,
   str(refused_a))
print('  took %.0f s' % took)

# ---- afterwards ------------------------------------------------------------------------
ok('PostgreSQL of B: checksums on', sums_on(5433) == 'on', sums_on(5433))
ok('PostgreSQL of A untouched', sums_on(5432) == a_before, '%s -> %s' % (a_before, sums_on(5432)))
mb = dbq('b', "SELECT v FROM meta WHERE k = 'maint:nodeb'")
ok('B back in service', not mb or '"on": false' in mb or mb in ('', 'null'), mb[:200])
good, t1 = False, time.time()
for _ in range(60):
    st_b, d_b, by_b = view()
    if (by_b.get('nodeb') or {}).get('on') is True:
        good = True
        break
    time.sleep(1)
print('  A saw B on %.0f s after the end' % (time.time() - t1))
ok('A sees B on', good)
time.sleep(3)
mark = 'sums-%d' % int(time.time())
dbq('a', "INSERT INTO meta (k, v) VALUES ('%s', '1')" % mark)
came = False
for _ in range(30):
    if dbq('b', "SELECT v FROM meta WHERE k = '%s'" % mark) == '1':
        came = True
        break
    time.sleep(1)
ok('a row written on A comes to B', came)
mark2 = mark + 'b'
dbq('b', "INSERT INTO meta (k, v) VALUES ('%s', '1')" % mark2)
back = False
for _ in range(30):
    if dbq('a', "SELECT v FROM meta WHERE k = '%s'" % mark2) == '1':
        back = True
        break
    time.sleep(1)
ok('a row written on B comes to A', back)
for m in (mark, mark2):
    dbq('a', "DELETE FROM meta WHERE k = '%s'" % m)
ev = dbq('a', "SELECT string_agg(coalesce(who, '') || ': ' || words, ' | ') FROM (SELECT who, words FROM events "
              "WHERE words LIKE '%checksums of nodeb%' ORDER BY id DESC LIMIT 5) x")
ok('event: asked for, from A', 'asked for the data checksums of nodeb' in ev, ev[:400])
ok('event: switched on, by the admin from the pages', 'local (pages, on nodea): local (pages, on nodea) switched the data checksums of nodeb on' in ev, ev[:400])
st, d, by = view()
ok('the switch on B is offered no more', (by.get('nodeb') or {}).get('why_not') == 'they are on already', json.dumps(by.get('nodeb'))[:200])
# ---- then A's own, from A's pages: this node's database goes away a moment ----------------
if a_before == 'on':
    subprocess.run(['pg_ctlcluster', '16', 'main', 'stop'], check=True)
    subprocess.run(['runuser', '-u', 'postgres', '--', TOOL, '--disable', '-D', '/var/lib/postgresql/16/main'],
                   check=True, capture_output=True)
    subprocess.run(['pg_ctlcluster', '16', 'main', 'start'], check=True)
    stop('a'); start('a'); login('a')
na = {}
for _ in range(120):
    st, d, by = view()
    na = by.get('nodea') or {}
    if na.get('on') is False and na.get('why_not') == '':
        break
    time.sleep(2)
ok('A offers its own switch', na.get('on') is False and na.get('why_not') == '', json.dumps(na)[:300])
t0 = time.time()
st, r = call('a', '/api/dbsums', {'action': 'on', 'node': 'nodea'})
ok('A asked for itself (200)', st == 200, '%s %s' % (st, r))
quiet, job = 0, {}
while time.time() - t0 < 300:
    st, d, by = view()
    if st != 200:
        quiet += 1                                      # the page's own database away a moment
        if st == 401:
            login('a')
    else:
        job = (d.get('jobs') or {}).get('nodea') or {}
        if job.get('state') in ('done', 'failed'):
            break
    time.sleep(1)
ok('A\'s own job ends done', job.get('state') == 'done', json.dumps(job)[:500])
print('  A answered nothing %d time(s) while its database was away; took %.0f s' % (quiet, time.time() - t0))
ok('PostgreSQL of A: checksums on', sums_on(5432) == 'on', sums_on(5432))
ok('A back in service', call('a', '/api/health', sess=False)[0] == 200)
# A's own as it was before
if a_before != 'on':
    subprocess.run(['pg_ctlcluster', '16', 'main', 'stop'], check=True)
    subprocess.run(['runuser', '-u', 'postgres', '--', TOOL, '--disable', '-D', '/var/lib/postgresql/16/main'],
                   check=True, capture_output=True)
    subprocess.run(['pg_ctlcluster', '16', 'main', 'start'], check=True)
    stop('a'); start('a')
done()
