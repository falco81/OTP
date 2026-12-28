# peek.py VERSION - A's /api/dbtune, short (a look while developing 1.0.377)
import sys, json, time
sys.path.insert(0, '/home/claude/ws/tests/hasb/full')
from halib import *  # noqa
for n in 'ab':
    up(n)
    login(n)
st, d = call('a', '/api/dbtune')
print(st)
print(json.dumps({k: d.get(k) for k in ('cluster', 'order', 'both_why_not', 'vip_node', 'busy', 'jobs')}, indent=1)[:1500])
for n in d.get('nodes') or []:
    p = n.get('plan') or {}
    print(n['name'], 'me' if n['me'] else '', 'vip' if n['vip'] else '', 'changes=%s restart=%s why_not=%r' % (n['changes'], n['restart'], n['why_not']), 'ram=%s cpus=%s at=%s' % (p.get('ram'), p.get('cpus'), int(time.time() - (p.get('at') or 0))))
