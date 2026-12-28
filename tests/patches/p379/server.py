"""1.0.379: Read again in the tuning popup asks every node at once to work its settings out anew -
each says when it last did. python3 server.py /home/claude/build/parts"""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def sub(f, a, b, n=1):
    p = P / f
    s = p.read_text()
    c = s.count(a)
    assert c == n, (f, c, a[:80])
    p.write_text(s.replace(a, b))


sub('87h_host.py', """TUNE_PUB = {'at': -1e12, 'v': None}""",
"""TUNE_PUB = {'at': -1e12, 'v': None}
TUNE_REREAD = {'seen': 0.0}         # the last "read again" this node took up (1.0.379)""")
sub('87h_host.py', """def tune_stamp(store):""", """def tune_reread_ask(store, by):
    \"\"\"Read again (1.0.379): every node works its settings out anew - this one now, the others when
    their daemon sees the ask (within a few seconds) - and says them in its health row.\"\"\"
    t = time.time()
    store.set_meta('host:tune:reread', json.dumps({'at': t, 'by': str(by)[:100], 'from': node_name()}))
    TUNE_REREAD['seen'] = t
    TUNE_PUB['at'] = -1e12
    tune_publish(store)
    ALERT_WORK['at'] = -1e12                            # its health row says it now
    return t


def tune_reread_take(store):
    \"\"\"An ask to read again, from the page of either node, taken up here.\"\"\"
    a = _meta_json(store, 'host:tune:reread') or {}
    at = fnum(a.get('at'))
    if at > TUNE_REREAD['seen']:
        TUNE_REREAD['seen'] = at
        if time.time() - at < 120:
            TUNE_PUB['at'] = -1e12
            ALERT_WORK['at'] = -1e12


def tune_stamp(store):""")
sub('87h_host.py', """    store = daemon.store
    if TUNE_JOB['busy'] or store.db.engine != 'postgres':
        return
    me = node_name()
    row = tune_row(store, me)""", """    store = daemon.store
    if TUNE_JOB['busy'] or store.db.engine != 'postgres':
        return
    try:
        tune_reread_take(store)
    except Exception:                                   # noqa: BLE001
        pass
    me = node_name()
    row = tune_row(store, me)""")
sub('87h_host.py', """            'jobs': jobs, 'order': order, 'both_why_not': both, 'vip_node': vip,""",
"""            'jobs': jobs, 'order': order, 'both_why_not': both, 'vip_node': vip, 'now': time.time(),
            'reread': _meta_json(store, 'host:tune:reread') or {},""")
sub('90_api.py', """    s = h.me('fulladmin')
    b = h.body()
    if str(b.get('action') or '') != 'apply':
        raise ApiError(400, 'apply only')
    name = str(b.get('node') or node_name())[:100]""", """    b = h.body()
    if str(b.get('action') or '') == 'read':
        # Read again (1.0.379): only reading - whoever sees the popup may ask it; said in the events.
        s = h.me()
        if h.store.db.engine != 'postgres':
            raise ApiError(409, 'the file on this machine has no server to tune')
        t = tune_reread_ask(h.store, s['name'])
        h.store.add_event('settings', 'every node asked by %s to work out its database settings again'
                          % s['name'], 'info', who=s['name'])
        return {'asked_at': t, 'message': 'every node asked to read its settings again'}
    s = h.me('fulladmin')
    if str(b.get('action') or '') != 'apply':
        raise ApiError(400, 'apply or read only')
    name = str(b.get('node') or node_name())[:100]""")
print('server 379 ok')
