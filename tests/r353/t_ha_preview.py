# t_ha_preview.py VERSION - 1.0.353: the practice window on the two-node sandbox - opened on each node, the
# copy of each node its own (a token switched off in node a's copy is not off in node b's, nor in the real
# tokens of either), a window opened on node a read on node b (the same sealing key signs it), node a down -
# node b's window still answers; then node a back.
# Usage (root): python3 t_ha_preview.py VERSION
import sys, time
sys.path.insert(0, '/home/claude/work/hasb/full')
from halib import *  # noqa: F401,F403,E402

helpers_on()
for n in 'ab':
    if not running(n):
        start(n)
    up(n)
    login(n)
NAME = 'jnovak@corp.example'


def real(n):
    c, x = call(n, '/api/tokens?limit=1000')
    return c, sorted('%s:%s' % (r.get('name'), r.get('state')) for r in (x.get('rows') or []))


def opened(n, role='tokenadmin'):
    c, x = call(n, '/api/preview', {'action': 'open', 'role': role, 'may': None, 'scope': []})
    return c, x.get('pv')


def ask(n, pv, act, what, body=None):
    c, x = call(n, '/api/preview', {'action': act, 'pv': pv, 'what': what, 'body': body}, timeout=90)
    a = x.get('answer') or {}
    return c, a.get('code'), a.get('body') or {}


before = {n: real(n) for n in 'ab'}
ok('0 the real tokens read on both nodes', all(before[n][0] == 200 for n in 'ab'), before)
pv = {}
for n in 'ab':
    c, pv[n] = opened(n)
    ok('1 node %s: the window opened' % n, c == 200 and bool(pv[n]), c)
    c, k, b = ask(n, pv[n], 'get', 'whoami')
    ok('1 node %s: its copy signed in as helpdesk.demo' % n, c == 200 and k == 200 and
       (b.get('who') or {}).get('name') == 'helpdesk.demo', (c, k, str(b)[:200]))
    c, k, b = ask(n, pv[n], 'get', 'status')
    ok('1 node %s: its copy as a server that is well' % n, k == 200 and b.get('radius', {}).get('listening') and
       not [p for p in b.get('problems') or [] if 'realm' in p or 'listening' in p], str(b.get('problems'))[:300])
c, k, b = call('b', '/api/preview/boot?pv=' + pv['a'])[0], None, None
ok('2 a window opened on node a: its page made on node b too (one sealing key)', c == 200, c)
c, k, b = ask('b', pv['a'], 'get', 'whoami')
ok('2 ...and its questions answered there', k == 200 and (b.get('who') or {}).get('name') == 'helpdesk.demo', (c, k))
c, k, b = ask('a', pv['a'], 'post', 'token', {'action': 'disable', 'name': NAME})
ok('3 a token switched off in node a\'s copy', c == 200 and k == 200, (c, k, str(b)[:200]))
c, k, b = ask('a', pv['a'], 'get', 'token&name=' + NAME)
ok('3 ...off there', (b.get('token') or {}).get('state') == 'disabled', str(b)[:200])
c, k, b = ask('b', pv['b'], 'get', 'token&name=' + NAME)
ok('3 ...not in node b\'s copy (each node its own)', (b.get('token') or {}).get('state') != 'disabled', str(b)[:200])
c, k, b = ask('a', pv['a'], 'post', 'settings', {'changes': {'site_name': 'HackedHA'}})
ok('3 a setting in the copy: not done', b.get('practice') == 'not_done', str(b)[:200])
time.sleep(3)
for n in 'ab':
    ok('3 node %s: the real tokens as they were' % n, real(n) == before[n])
    c, x = call(n, '/api/settings')
    ok('3 node %s: the real settings as they were' % n, 'HackedHA' not in json.dumps(x))
stop('a')
c, k, b = ask('b', pv['b'], 'get', 'tokens&limit=100')
ok('4 node a down: node b\'s window still answers', c == 200 and k == 200 and len(b.get('rows') or []) >= 20, (c, k))
c, pv2 = opened('b', 'readonly')
c, k, b = ask('b', pv2, 'get', 'whoami')
ok('4 ...and opens for the other role', (b.get('who') or {}).get('name') == 'auditor.demo', (c, k))
start('a')
ok('5 node a back', up('a') and login('a'))
done()
