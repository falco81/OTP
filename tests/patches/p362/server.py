"""1.0.362: a node rebuilt from the other starts a new heartbeat chain for good. Its own heartbeat
row came over from the other node with the rest - with the chain of before and what was found about
it - and the daemon read it back at its next start (the command line's rebuild stops it): the node
took itself again for one put back to a snapshot, and the other node went on saying so."""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = P / name
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, a[:70])
        s = s.replace(a, b)
    p.write_text(s)


edit('87r_revert.py', [("""def revert_set_aside(store, by, daemon=None):""", '''def revert_rebuilt(local):
    """After a rebuild (1.0.362): this node's heartbeat row is the other node's copy of it, with
    the chain of before and what was found about it. Those taken out of it, so that this node
    starts a new chain also when its daemon starts afresh - the command line's rebuild stops it."""
    k = 'node:%s' % node_name()
    beat = json_obj(local.value('SELECT v FROM meta WHERE k = ?', (k,)) or '')
    if isinstance(beat, dict) and any(x in beat for x in ('tl', 'seen', 'fork', 'revert')):
        for x in ('tl', 'seen', 'fork', 'revert'):
            beat.pop(x, None)
        local.run('UPDATE meta SET v = ? WHERE k = ?', (json.dumps(beat), k))


def revert_set_aside(store, by, daemon=None):''')])

edit('87_ha.py', [("""        if done:
            try:
                revert_reset('rebuilt from the other node')     # 1.0.360
            except Exception:                           # noqa: BLE001
                pass
""", """        if done:
            try:
                revert_rebuilt(local)                           # 1.0.362
            except Exception as e:                      # noqa: BLE001
                log('the heartbeat\\'s chain after the rebuild: %s' % e, 'warn')
            try:
                revert_reset('rebuilt from the other node')     # 1.0.360
            except Exception:                           # noqa: BLE001
                pass
""")])
print('server 362 ok')
