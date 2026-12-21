import os
P = os.environ.get('PARTS', '/home/claude/build/parts')
def sub(fn, pairs):
    p = os.path.join(P, fn); s = open(p).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (fn, n, a[:80])
        s = s.replace(a, b)
    open(p, 'w').write(s)
