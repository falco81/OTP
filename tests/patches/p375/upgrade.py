"""1.0.375 round 4: the rolling upgrade waits for the other node to answer - not in maintenance
was not enough: stepped aside by itself (its clock, the nodes apart, a snapshot) it answered
nobody, and this one left service too."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('88_upgrade.py', [(
"""            alive = n.get('alive') or _peer_alive_there(n['name'])
            if not alive or maintenance_row(store, n['name']).get('on'):""",
"""            alive = n.get('alive') or _peer_alive_there(n['name'])
            # ...and not stepped aside by itself (1.0.375): back from its own upgrade but aside
            # for its clock, the nodes apart or a snapshot, it answered nobody - and this one
            # left service too, RADIUS silent for the whole install.
            if not alive or maintenance_row(store, n['name']).get('on') or \\
                    node_stepped_aside(store, n['name']):"""),
])
print('upgrade 375 ok')
