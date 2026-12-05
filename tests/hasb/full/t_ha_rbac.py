# t_ha_rbac.py VERSION - Settings - Roles (1.0.345, 1.0.346) on the two-node sandbox: set on node a, in force on
# node b within seconds for a token administrator signed in there (a switch off refused, a key given allowed, a
# domain not its own refused, a piece of a token not seen not sent); node a down - node b still refuses; set back
# as it comes from node b, in force on node a; the change written down as an event both nodes show.
# Usage (root): python3 t_ha_rbac.py VERSION
import os, sys, time, json, secrets
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from halib import *  # noqa: F401,F403,E402

helpers_on()
for n in 'ab':
    if not running(n):
        start(n)
    up(n)
    login(n)
ACC = 'harbac-tok'
PW = 'Ha-' + secrets.token_urlsafe(18) + '-9z'
T1, T2 = 'harbac1@ha.test', 'harbac2@other.test'


def as_tok(n, path, body=None):
    """The API asked as the token administrator signed in on node n."""
    keep = SESS.get(n)
    SESS[n] = TSESS.get(n)
    try:
        return call(n, path, body)
    finally:
        SESS[n] = keep


def until(fn, secs=30):
    end = time.time() + secs
    while time.time() < end:
        try:
            if fn():
                return True
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(0.5)
    return False


TSESS = {}
call('a', '/api/users', {'action': 'delete', 'name': ACC})
for t in (T1, T2):
    call('a', '/api/token', {'action': 'delete', 'name': t})
c, x = call('a', '/api/users', {'action': 'add', 'name': ACC, 'role': 'tokenadmin', 'password': PW, 'must_change': 0})
ok('0 a token administrator made on node a', c == 200, (c, x))
for t in (T1, T2):
    c, x = call('a', '/api/token', {'action': 'enroll', 'name': t})
    ok('0 a token %s' % t, c == 200, (c, str(x)[:200]))
call('a', '/api/token', {'action': 'note', 'name': T1, 'note': 'ha note'})
call('a', '/api/rbac', {'action': 'reset'})


def tlogin(n):
    for _ in range(20):
        c, x = call(n, '/api/auth/login', {'name': ACC, 'password': PW}, sess=False)
        if c == 200 and x.get('token'):
            TSESS[n] = x['token']
            return True
        time.sleep(1)
    return False


ok('0 signed in on both nodes', tlogin('a') and tlogin('b'))
c, x = as_tok('b', '/api/token', {'action': 'disable', 'name': T1})
ok('0 as it comes: switched off on node b', c == 200, (c, x))
as_tok('b', '/api/token', {'action': 'enable', 'name': T1})
c, x = as_tok('b', '/api/token', {'action': 'show', 'name': T1})
ok('0 as it comes: the QR code a full administrator\'s', c == 403, (c, x))

# ---- 1 set on node a, in force on node b -----------------------------------------------------------
c, x = call('a', '/api/rbac', {'action': 'save', 'roles': {'tokenadmin': {'tok.switch': False, 'tok.qr': True, 'view.note': False}},
                               'scope': {'tokenadmin': ['ha.test']}})
ok('1 saved on node a', c == 200 and 'both nodes' in x.get('message', ''), (c, x))
t0 = time.time()
ok('1 node b reads the same', until(lambda: call('b', '/api/rbac')[1]['roles']['tokenadmin']['tok.qr'] is True
                                    and call('b', '/api/rbac')[1]['scope']['tokenadmin'] == ['ha.test']))
ok('1 node b refuses what is switched off (within 15 s)', until(lambda: as_tok('b', '/api/token', {'action': 'disable', 'name': T1})[0] == 403, 15),
   time.time() - t0)
c, x = as_tok('b', '/api/token', {'action': 'show', 'name': T1})
ok('1 node b: the key given', c == 200 and x.get('made'), (c, str(x)[:200]))
c, x = as_tok('b', '/api/token', {'action': 'show', 'name': T2})
ok('1 node b: not of its domain', c == 403 and 'ha.test' in str(x), (c, x))
c, x = as_tok('b', '/api/token?name=' + T1)
ok('1 node b: the note not sent', c == 200 and x['token']['note'] == '' and 'view.note' in x['hidden'], (c, str(x)[:300]))
c, x = as_tok('b', '/api/auth/whoami')
may = ((x.get('who') or x.get('account') or x).get('may') or {}) if isinstance(x, dict) else {}
ok('1 node b tells the page', may.get('tok.switch') is False and may.get('tok.qr') is True, (c, str(x)[:300]))
c, x = as_tok('a', '/api/token', {'action': 'disable', 'name': T1})
ok('1 node a refuses it too', c == 403, (c, x))
c, x = call('b', '/api/token', {'action': 'disable', 'name': T1})
ok('1 a full administrator on node b: never narrowed', c == 200, (c, x))
call('b', '/api/token', {'action': 'enable', 'name': T1})

# ---- 2 node a down ---------------------------------------------------------------------------------
stop('a')
ok('2 node a down', not running('a'))
c, x = as_tok('b', '/api/token', {'action': 'disable', 'name': T1})
ok('2 node b alone still refuses', c == 403, (c, x))
c, x = as_tok('b', '/api/token', {'action': 'show', 'name': T1})
ok('2 node b alone: the key given still', c == 200, (c, str(x)[:120]))
start('a')
login('a')
ok('2 node a back', running('a') and tlogin('a'))

# ---- 3 set back as it comes from node b -------------------------------------------------------------
c, x = call('b', '/api/rbac', {'action': 'reset'})
ok('3 set as it comes on node b', c == 200, (c, x))
ok('3 node a: switched off allowed again (within 15 s)', until(lambda: as_tok('a', '/api/token', {'action': 'disable', 'name': T1})[0] == 200, 15))
as_tok('a', '/api/token', {'action': 'enable', 'name': T1})
c, x = as_tok('a', '/api/token', {'action': 'show', 'name': T1})
ok('3 node a: the key a full administrator\'s again', c == 403, (c, x))
c, x = call('a', '/api/events?q=roles&limit=20')
ok('3 the change of node b written down, seen on node a', c == 200 and any('changed what the roles may' in (e.get('words') or '')
                                                                        for e in x.get('rows') or x.get('events') or []), (c, str(x)[:300]))

# ---- tidy ------------------------------------------------------------------------------------------
for t in (T1, T2):
    call('a', '/api/token', {'action': 'delete', 'name': t})
call('a', '/api/users', {'action': 'delete', 'name': ACC})
call('a', '/api/rbac', {'action': 'reset'})
done()
