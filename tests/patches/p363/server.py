"""1.0.363: revert_mode left out of the list of the rest (its own card, as split_/clock_), and the heartbeat chain reads the other node's nested 'seen' and 'fork' with odict(), as the
rest of otp does since 1.0.251 - a value of the wrong kind is then read as nothing, in one place."""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = P / name
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, a[:70])
        s = s.replace(a, b)
    p.write_text(s)


edit('87r_revert.py', [
    ("    seen = (prow.get('seen') or {}).get(me) if isinstance(prow.get('seen'), dict) else None\n",
     "    seen = odict(prow.get('seen')).get(me)\n"),
    ("    fork = (prow.get('fork') or {}).get(me) if isinstance(prow.get('fork'), dict) else None\n",
     "    fork = odict(prow.get('fork')).get(me)\n"),
])
edit('80_daemon.py', [
    ("""            if key.startswith('split_') or key.startswith('clock_') or key == 'health_dir':""",
     """            if key.startswith('split_') or key.startswith('clock_') or key in ('health_dir', 'revert_mode'):"""),
    ("""                # were drawn under every pane, the card's rules (try the arbiter first) aside.
""",
     """                # were drawn under every pane, the card's rules (try the arbiter first) aside.
                # revert_mode too (1.0.363): its tiles are on the snapshots card, and as one of
                # the rest it was a bare list under every pane of Settings.
"""),
])
print('server 363 ok')
