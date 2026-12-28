"""1.0.378: the tuning popup reads every node again after a run; wal_buffers follows shared_buffers.
Applied to build/parts (python3 server.py /home/claude/build/parts)."""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def sub(f, a, b, n=1):
    p = P / f
    s = p.read_text()
    c = s.count(a)
    assert c == n, (f, c, a[:80])
    p.write_text(s.replace(a, b))


# 1. A node's plan worked out again as soon as its PostgreSQL started anew or was tuned - not up to
#    two minutes later (the CLI or the root helper tuned it, not this daemon).
sub('87h_host.py', """    if store.db.engine != 'postgres':
        return None
    now = time.time()
    if TUNE_PUB['v'] is not None and now - TUNE_PUB['at'] < most:
        return TUNE_PUB['v']
    out = {'at': now, 'version': __version__, 'why_not_here': tune_local_why(store)}""",
"""    if store.db.engine != 'postgres':
        return None
    now = time.time()
    stamp = tune_stamp(store)
    if TUNE_PUB['v'] is not None and now - TUNE_PUB['at'] < most and \\
            stamp == TUNE_PUB.get('stamp'):
        return TUNE_PUB['v']
    out = {'at': now, 'version': __version__, 'why_not_here': tune_local_why(store)}""")
sub('87h_host.py', """    TUNE_PUB.update(at=now, v=out)
    return out
""", """    TUNE_PUB.update(at=now, v=out, stamp=stamp)
    return out


def tune_stamp(store):
    \"\"\"What says the plan of this node may have changed (1.0.378): when its PostgreSQL started, and
    the last tuning written down.\"\"\"
    try:
        started = str(store.db.value('SELECT pg_postmaster_start_time()') or '')
    except Exception:                                   # noqa: BLE001
        started = ''
    return '%s|%s' % (started, store.get_meta('tune_last:' + node_name()) or '')


def tune_stale(p, job, now=None):
    \"\"\"A node's plan older than the end of its run (1.0.378): the popup reads it again, for at most
    ten minutes after the run.\"\"\"
    now = time.time() if now is None else now
    ended = fnum((job or {}).get('ended'))
    if not p or (job or {}).get('state') not in ('done', 'failed') or not ended:
        return False
    return fnum(p.get('at')) < ended and now - ended < 600
""")
sub('87h_host.py', """    me = node_name()
    alive = host_alive(store)
    vip = tune_vip_node(store)
    nodes = []
    for n in host_nodes(store):
        p = tune_plan_of(store, n)
        ch, restart = tune_needs(p)
        nodes.append({'name': n, 'me': n == me, 'alive': bool(alive.get(n)),
                      'maint': bool((maintenance_row(store, n) or {}).get('on')),
                      'vip': n == vip, 'plan': p or None, 'unknown': not p,
                      'changes': len(ch), 'restart': restart,
                      'why_not': tune_why_not(store, n, p)})""",
"""    me = node_name()
    alive = host_alive(store)
    vip = tune_vip_node(store)
    jobs = tune_jobs(store)
    nodes = []
    for n in host_nodes(store):
        p = tune_plan_of(store, n)
        ch, restart = tune_needs(p)
        nodes.append({'name': n, 'me': n == me, 'alive': bool(alive.get(n)),
                      'maint': bool((maintenance_row(store, n) or {}).get('on')),
                      'vip': n == vip, 'plan': p or None, 'unknown': not p,
                      'changes': len(ch), 'restart': restart,
                      'stale': tune_stale(p, jobs.get(n)),
                      'why_not': tune_why_not(store, n, p)})""")
sub('87h_host.py', """            'jobs': tune_jobs(store), 'order': order, 'both_why_not': both, 'vip_node': vip,""",
"""            'jobs': jobs, 'order': order, 'both_why_not': both, 'vip_node': vip,""")

# 2. wal_buffers left to PostgreSQL (-1) is a 32nd of shared_buffers, at most 16MB: lowered
#    shared_buffers lowers it too at the restart - written with it, not found at the next look.
sub('80_daemon.py', """        if n in pending and n in put and tune_same(db.engine, put[n], v):
            row.update(change=False, waiting=True)
        rows.append(row)
    out['rows'] = out['items'] = rows""",
"""        if n in pending and n in put and tune_same(db.engine, put[n], v):
            row.update(change=False, waiting=True)
        rows.append(row)
    if db.engine == 'postgres':
        tune_wal_follows(db, rows)
    out['rows'] = out['items'] = rows""")
sub('80_daemon.py', """def tune_apply(store, typed, admin_user, admin_password, by):""",
"""def tune_wal_auto(shared):
    \"\"\"What PostgreSQL makes of wal_buffers = -1 for this shared_buffers: a 32nd, 64kB to 16MB.\"\"\"
    m = re.match(r'^(\\d+(?:\\.\\d+)?)\\s*(kB|MB|GB|TB)\\Z', str(shared).strip(), re.I)
    if not m:
        return ''
    kb = float(m.group(1)) * {'kb': 1, 'mb': 1024, 'gb': 1048576, 'tb': 1073741824}[m.group(2).lower()]
    return '%dkB' % int(min(max(kb / 32, 64), 16384))


def tune_wal_follows(db, rows):
    \"\"\"wal_buffers written with a changed shared_buffers when PostgreSQL works it out itself (1.0.378):
    else the restart for shared_buffers changed wal_buffers too, and a second run was needed.\"\"\"
    by = {r['name']: r for r in rows}
    sb, wb = by.get('shared_buffers'), by.get('wal_buffers')
    if not sb or not wb or wb.get('change') or wb.get('waiting'):
        return
    if not (sb.get('change') or sb.get('waiting')):
        return
    try:
        src = str(db.value("SELECT source FROM pg_settings WHERE name = 'wal_buffers'") or '')
    except Exception:                                   # noqa: BLE001
        return
    if src == 'configuration file':
        return                                          # set by hand or by us: it stays
    after = tune_wal_auto(sb.get('want'))
    if after and not tune_same('postgres', after, wb.get('want')):
        wb.update(change=True, same=False, follows='shared_buffers')


def tune_apply(store, typed, admin_user, admin_password, by):""")
# the published rows carry it (the page says why)
sub('87h_host.py', """                rows=[{k: r.get(k) for k in ('name', 'now', 'want', 'why', 'restart', 'takes',
                                                'change', 'pending', 'waiting')}""",
"""                rows=[{k: r.get(k) for k in ('name', 'now', 'want', 'why', 'restart', 'takes',
                                                'change', 'pending', 'waiting', 'follows')}""")
print('server 378 ok')
