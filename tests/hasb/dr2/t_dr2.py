# t_dr2.py VERSION - a backup put back on a cluster that is running: a cluster of two, a backup made on node b to
# the destination (a folder), then changes on both nodes (a token added on a, one taken away on b); the backup put
# back on node a from the page's road (POST /api/rbackup restore) while node b goes on. Then on both nodes: the
# tokens as the backup had them, RADIUS letting the backup's tokens in and not the one added after it, replication
# both ways without errors, new tokens made on either node reaching the other, the administrator signing in on both.
# A new sandbox of its own (setup.sh); the sandbox remembered before is put back.
# Usage (root): python3 t_dr2.py VERSION
import os, sys, json, time, subprocess, glob
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dr'))
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.347'
sys.argv = [sys.argv[0], VER]
import importlib.util
# the helpers of t_dr.py without running it: its top part only
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dr', 't_dr.py')).read()
head = src.split('\ntry:\n    helpers_restart(VER)')[0]
g = {'__name__': 't_dr_helpers'}
exec(compile(head, 't_dr.py', 'exec'), g)
for k in ('ok', 'sh', 'otp_', 'py', 'daemons_stop', 'helpers_restart', 'start', 'api', 'up', 'login', 'until', 'totp',
          'radius', 'make_cluster', 'ha_setup', 'R', 'H', 'V', 'ADMIN_PW', 'SECRET', 'BKPW'):
    globals()[k] = g[k]
OLD = open(H + '/current').read().strip()
S = '/tmp/drl%s' % time.strftime('%H%M%S')
g['S1'] = S


def names(n):
    got = py(n, 'print(json.dumps(sorted(r["name"] for r in st.db.rows("SELECT name FROM tokens"))))')
    try:
        return json.loads(got or 'null')
    except ValueError:
        return None


def enroll(n, u):
    return py(n, 'print(otp.Tokens(st).enroll(%r, "test")["secret"])' % u)


def sub_errors():
    """apply and sync errors of every subscription of the sandbox's two databases"""
    out = {}
    for n, port in (('a', 5432), ('b', 5433)):
        db = json.load(open('%s/%s/config.json' % (S, n))).get('db_name') or ''
        r = subprocess.run(['runuser', '-u', 'postgres', '--', 'psql', '-p', str(port), '-d', db, '-XAtq', '-c',
                            'SELECT COALESCE(SUM(apply_error_count + sync_error_count), 0) FROM pg_stat_subscription_stats'],
                           capture_output=True, text=True)
        out[n] = r.stdout.strip() or r.stderr.strip()[:200]
    return out


def repl_ok(n, sess):
    c, x = api(n, S, '/api/ha', None, sess)
    rp = x.get('replication') if c == 200 else None
    return rp, json.dumps(rp, default=str)[:600]


try:
    helpers_restart(VER)
    daemons_stop()
    print('== 1. a cluster of two')
    open(H + '/current', 'w').write('')
    make_cluster(S)
    open(H + '/current', 'w').write(S)
    ha_setup(S)
    helpers_restart(VER)
    for n in 'ab':
        start(n)
    ok('both nodes up', up('a', S) and up('b', S))
    seed = r'''
st.add_account('local', 'fulladmin', %(pw)r, must_change=0)
st.client_save({'name': 'lo', 'address': '127.0.0.0/8', 'secret': %(sec)r, 'enabled': 1})
st.realm_save({'name': 'local', 'suffix': '', 'lookup': 'none', 'auth_mode': 'otp'})
tk = otp.Tokens(st)
print(json.dumps({u: tk.enroll(u, 'test')['secret'] for u in ('anna', 'bob', 'cyril')}))
''' % {'pw': ADMIN_PW, 'sec': SECRET}
    KEYS = json.loads(py('a', seed) or '{}')
    ok('three tokens, an administrator, a client made on node a', len(KEYS) == 3, KEYS)
    Sa = login('a', S)
    ok('the administrator signs in on node a', bool(Sa))
    os.makedirs(S + '/dest', exist_ok=True)
    os.chmod(S + '/dest', 0o777)
    c, x = api('a', S, '/api/settings', {'settings': {'rbackup_password': BKPW, 'site_name': 'before'}}, Sa)
    c2, x2 = api('a', S, '/api/rbackup', {'action': 'save', 'target': {'name': 'f', 'kind': 'folder', 'path': S + '/dest',
                                                                       'enabled': 1, 'keep': 5}}, Sa)
    ok('a destination for the backups and their password', c == 200 and c2 == 200, (x, x2))
    ok('node b holds the three tokens', until(lambda: names('b') == ['anna', 'bob', 'cyril'], 60), names('b'))
    ERR0 = sub_errors()
    print('subscription errors before:', ERR0)
    for n in 'ab':
        ok('before: bob let in on node %s' % n, until(lambda: radius(S, n, 'bob', totp(KEYS['bob'])) == 'accept', 70))

    print('== 2. a backup made on node b; then changes on both nodes')
    r = otp_('b', '--rbackup-now', timeout=900)
    files = sorted(glob.glob(S + '/dest/otp-backup-*.tar.gz.enc'))
    ok('the backup of node b at the destination', r.returncode == 0 and files and 'nodeb' in os.path.basename(files[-1]),
       (files, r.stdout[-400:], r.stderr[-400:]))
    BUNDLE = os.path.basename(files[-1]) if files else ''
    EVE = enroll('a', 'eve')
    ok('after it: eve made on node a', bool(EVE))
    py('b', 'st.token_drop("bob"); print("ok")')
    c, x = api('a', S, '/api/settings', {'settings': {'site_name': 'after'}}, Sa)
    ok('after it: bob taken away on node b, a setting changed', c == 200 and
       until(lambda: names('a') == ['anna', 'cyril', 'eve'] and names('b') == ['anna', 'cyril', 'eve'], 60),
       (names('a'), names('b')))
    ok('after it: eve let in on node b', until(lambda: radius(S, 'b', 'eve', totp(EVE)) == 'accept', 70))

    print('== 3. the backup put back on node a, node b running')
    tid = next((t.get('id') for t in api('a', S, '/api/rbackup', None, Sa)[1].get('targets') or [] if t.get('name') == 'f'), None)
    c, x = api('a', S, '/api/rbackup', {'action': 'restore', 'id': tid, 'name': BUNDLE}, Sa)
    ok('put back: begun', c == 200, x)

    def job_done():
        c, x = api('a', S, '/api/ha', None, Sa)
        j = (x or {}).get('job') or {}
        return j if c == 200 and j and not j.get('running') and j.get('ended') else None
    j = until(job_done, 600)
    ok('put back: ended without an error', j and not j.get('error'), j)
    want = ['anna', 'bob', 'cyril']
    for n in 'ab':
        ok('node %s: the tokens as the backup had them (bob back, eve gone)' % n, until(lambda: names(n) == want, 120), names(n))
    Sa = login('a', S) or Sa
    Sb = login('b', S)
    ok('the administrator signs in on both nodes', bool(Sa) and bool(Sb))
    site = lambda n: py(n, 'print(st.settings_saved().get("site_name"))')
    for n in 'ab':
        ok('node %s: the setting as the backup had it' % n, until(lambda: site(n) == 'before', 90), site(n))
    for n in 'ab':
        for u in ('anna', 'bob'):
            ok('node %s: %s let in by RADIUS' % (n, u), until(lambda: radius(S, n, u, totp(KEYS[u])) == 'accept', 70))
        ok('node %s: eve (made after the backup) not let in' % n, radius(S, n, 'eve', totp(EVE)) != 'accept')

    print('== 4. the cluster goes on: new tokens on both nodes, replication')
    FRED, GINA = enroll('b', 'fred'), enroll('a', 'gina')
    ok('fred made on node b, gina on node a', bool(FRED) and bool(GINA))
    want = ['anna', 'bob', 'cyril', 'fred', 'gina']
    for n in 'ab':
        ok('node %s: both new tokens there' % n, until(lambda: names(n) == want, 90), names(n))
    ok('fred let in on node a', until(lambda: radius(S, 'a', 'fred', totp(FRED)) == 'accept', 70))
    ok('gina let in on node b', until(lambda: radius(S, 'b', 'gina', totp(GINA)) == 'accept', 70))
    time.sleep(5)
    ERR1 = sub_errors()
    ok('replication: no new errors of a subscription on either database', ERR1 == ERR0, (ERR0, ERR1))
    for n in 'ab':
        rp, said = repl_ok(n, Sa if n == 'a' else Sb)
        ok('node %s: replication said healthy, both ways running' % n, isinstance(rp, dict) and rp.get('healthy') is True and not rp.get('lost')
           and all(x.get('running') and not x.get('apply_errors') for x in rp.get('incoming') or [{}])
           and all(x.get('active') for x in rp.get('outgoing') or [{}]), said)
    ev = py('b', 'print(st.db.value("SELECT COUNT(*) FROM events WHERE words LIKE \'%put back the backup%\'"))')
    ok('node b: the event of the backup put back there too', ev not in ('', '0'), ev)
finally:
    daemons_stop()
    open(H + '/current', 'w').write(OLD)
    helpers_restart(os.environ.get('OTP_BACK_VER') or VER)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
