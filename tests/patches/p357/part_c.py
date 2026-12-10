"""1.0.357 (server, PARTS) part C: the backup and the dump made from the pages say who made them."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = PARTS / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit('90_api.py', [
("""        out = make_backup(h.store, 'by %s' % s['name'])
""",
 """        out = make_backup(h.store, 'by %s' % s['name'], by=s['name'])      # who= (1.0.357)
"""),
("""            out = make_dump(h.store, 'by-hand')
""",
 """            out = make_dump(h.store, 'by-hand', by=s['name'])                # who= (1.0.357)
"""),
])
