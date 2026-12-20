"""1.0.370: the other node named in what ha_repl_state says (applied after repl.py)."""
import pathlib
P = pathlib.Path('/home/claude/build/parts/87_ha.py')
s = P.read_text()
a = '    stalled = []\n    try:\n        now_m = time.monotonic()\n        broken = repl_broken_known(store)'
b = '    stalled = []\n    # The other node by its name in what is said (1.0.370): "rebuild 192.168.42.33" reads worse.\n    try:\n        out[\'peer_name\'] = next((n[\'name\'] for n in ha_nodes(store) if not n.get(\'me\')), \'\') or out[\'peer\']\n    except Exception:                                   # noqa: BLE001\n        out[\'peer_name\'] = out[\'peer\']\n    try:\n        now_m = time.monotonic()\n        broken = repl_broken_known(store)'
assert s.count(a) == 1
s = s.replace(a, b)
i = s.index(b); j = s.index("    out['stalled'] = stalled", i)
s = s[:i + len(b)] + s[i + len(b):j].replace("out['peer'] or 'the other node'", "out['peer_name'] or 'the other node'") + s[j:]
P.write_text(s)
print('peername ok')
