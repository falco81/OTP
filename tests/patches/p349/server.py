"""1.0.349 (server, PARTS): Status-Server answered again - 1.0.348 asked the database through an attribute
the RADIUS server does not have, so every Status-Server went unanswered and a balancer or a FTD/UAG
keepalive took the node for dead."""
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


edit('70_radius_server.py', [
("""        try:
            self.store.db.value('SELECT 1')
            good = True
        except Exception:                               # noqa: BLE001
            good = False
        self._status_db = (now, good)
        return good""",
 """        # The RADIUS server reaches the store through its daemon (1.0.349): self.store is not
        # there, and the AttributeError was taken for a database gone - no Status-Server answered.
        store = getattr(getattr(self, 'd', None), 'store', None)
        if store is None:
            return True
        try:
            store.db.value('SELECT 1')
            good = True
        except Exception:                               # noqa: BLE001
            good = False
        self._status_db = (now, good)
        return good"""),
])
print('p349 server ok')
