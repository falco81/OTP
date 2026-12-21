"""1.0.375 round 4: the portal - a code check run out (its 5 min over) no longer taken for one going
on: "Keep the one I have" and "Cancel" worked at the second press only, and a staged key was kept."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('90_api.py', [(
"""def _portal_cancel(h):
    s = portal_me(h)
    if odict(s.get('data')).get('verify') and odict(s.get('data')).get('may_replace'):""",
"""def _portal_cancel(h):
    s = portal_me(h)
    # A check whose time is over is none (1.0.375), as the page is told (portal_state): kept in
    # the session, it took the first press of "Keep the one I have" or "Cancel".
    ver = odict(odict(s.get('data')).get('verify'))
    if ver and fnum(ver.get('exp')) < time.time():
        portal_data_set(h, s, verify=None)
    if odict(s.get('data')).get('verify') and odict(s.get('data')).get('may_replace'):"""),
])
print('portal 375 ok')
