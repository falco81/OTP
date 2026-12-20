"""1.0.372 round 1: the checksums card - the size said in its step, the time of an ask its own."""
P = '/home/claude/build/parts/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('87h_host.py', [
    ("""        if sums_asks(store, n):
            r = {'state': 'asked', 'at': time.time()}""",
     """        asks = sums_asks(store, n)
        if asks:
            a = asks[0]
            # the ask's own time and who asked: the page counts from it (was: now, so 0 s)
            r = {'state': 'asked', 'at': fnum(a.get('at')) or time.time(), 'by': a.get('by'),
                 'from': a.get('from')}"""),
    ("""                                            'said', 'size', 'at')}""",
     """                                            'said', 'size', 'size_words', 'at')}"""),
])
print('host 372 ok')
