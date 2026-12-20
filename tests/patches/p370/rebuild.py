"""1.0.370: the other node rebuilt from this one's pages (asked straight in its database, taken
there only when what comes in does not go); what the other node found read from its database when
replication from it does not come; the data checksums of each node; the command line says it all."""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts')


def sub(fn, a, b, n=1):
    p = os.path.join(P, fn)
    s = open(p).read()
    assert s.count(a) == n, '%s: %d x %r' % (fn, s.count(a), a[:80])
    s = s.replace(a, b)
    open(p, 'w').write(s)


# own health row read too by a process that does not look itself (the command line)
sub('87_ha.py', """        me = node_name()
        for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
            if r['k'] == 'host:health:' + me:
                continue""", """        me = node_name()
        for nm, b in REPL_BROKEN_FAR.items():
            if nm not in out and time.time() - fnum(b.get('read_at')) < 900:
                out[nm] = dict(b)
        for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
            if r['k'] == 'host:health:' + me and REPL_PROBE['last']:
                continue                # the daemon: its own word is REPL_BROKEN, fresher""")

sub('87_ha.py', """    for nm in [k for k in REPL_BROKEN if k not in names]:
        repl_broken_clear(store, nm, 'the slot is gone (made afresh)')
    return REPL_BROKEN
""", """    for nm in [k for k in REPL_BROKEN if k not in names]:
        repl_broken_clear(store, nm, 'the slot is gone (made afresh)')
    try:
        repl_far_look(store)
    except Exception:                                   # noqa: BLE001
        pass
    return REPL_BROKEN


REPL_BROKEN_FAR = {}              # subscription: what the other node found, read from its database
REPL_FAR = {'at': -1e12}


def repl_far_look(store, force=False):
    \"\"\"What comes in does not go for REPL_IDLE_GRACE_S (1.0.370): the other node's health row read
    from its own database - replication from it is what does not bring it - every 2 min at most.\"\"\"
    inc = store.db.rows('SELECT s.subname AS name, st.pid AS pid FROM pg_subscription s '
                        'LEFT JOIN pg_stat_subscription st ON st.subid = s.oid AND st.relid IS NULL '
                        'WHERE s.subdbid = (SELECT oid FROM pg_database WHERE datname = current_database())')
    now_m = time.monotonic()
    down = []
    for r in inc:
        k = 'in:' + r['name']
        if r.get('pid'):
            REPL_IDLE.pop(k, None)
            REPL_BROKEN_FAR.pop(r['name'], None)
        else:
            REPL_IDLE.setdefault(k, now_m)
            if force or now_m - REPL_IDLE[k] >= REPL_IDLE_GRACE_S:
                down.append(r['name'])
    if not down or (not force and now_m - REPL_FAR['at'] < 120):
        return REPL_BROKEN_FAR
    REPL_FAR['at'] = now_m
    far = ha_peer_db()
    try:
        for r in far.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
            row = json_obj(r.get('v')) or {}
            for nm, b in (odict(row.get('repl_broken')) or {}).items():
                if nm in down and isinstance(b, dict):
                    REPL_BROKEN_FAR[nm] = dict(b, read_at=time.time())
    finally:
        far.close()
    for nm in list(REPL_BROKEN_FAR):
        if nm not in down:
            REPL_BROKEN_FAR.pop(nm, None)
    return REPL_BROKEN_FAR


# ---- the other node rebuilt from this one's pages (1.0.370) ------------------------------------
REBUILD_ASK_S = 180


def ha_rebuild_ask(store, by):
    \"\"\"The other node asked to rebuild itself from this one: written straight into its database -
    the very replication that would bring it may be what does not go. It is taken there only when
    what comes into it does not go (ha_rebuild_serve).\"\"\"
    if CONFIG.get('ha_mode') != 'replicated':
        raise ValueError('this node does not replicate')
    others = [n for n in ha_nodes(store) if not n.get('me')]
    if not others:
        raise ValueError('there is no other node to rebuild')
    peer = others[0]['name']
    if not others[0].get('alive'):
        raise ValueError('%s has not been heard from - it cannot rebuild itself now; when it is back, '
                         'or on it: otp --ha-resync --yes' % peer)
    ident = '%d-%s' % (int(time.time()), secrets.token_hex(4))
    ask = {'by': str(by)[:100], 'from': node_name(), 'at': time.time(), 'ident': ident}
    far = ha_peer_db()
    try:
        far.run('INSERT INTO meta (k, v) VALUES (?, ?)',
                ('ha:rebuild:ask:%s:%s' % (peer, ident), json.dumps(ask)))
    finally:
        far.close()
    said = {'ident': ident, 'node': peer, 'state': 'asked', 'at': time.time(), 'by': by,
            'words': 'asked - %s takes it up within a few seconds' % peer}
    store.set_meta('ha:rebuild:said:' + ident, json.dumps(said))
    store.add_event('ha', '%s asked %s to rebuild itself from %s' % (by, peer, node_name()), 'warn', who=by)
    return said


def ha_rebuild_said(store):
    \"\"\"The latest rebuild this node asked of the other, the last hour (for the pages).\"\"\"
    best = None
    try:
        for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 16) = 'ha:rebuild:said:'"):
            one = json_obj(r.get('v')) or {}
            if time.time() - fnum(one.get('at')) > 3600:
                continue
            if best is None or fnum(one.get('asked_at') or one.get('at')) > fnum(best.get('asked_at') or best.get('at')):
                best = one
    except Exception:                                   # noqa: BLE001
        return None
    return best


def _rebuild_tell(ident, said):
    \"\"\"How the rebuild goes, written into the asking node's database (it is the other node).\"\"\"
    try:
        far = ha_peer_db()
    except Exception:                                   # noqa: BLE001
        return
    try:
        far.upsert('meta', 'k', {'k': 'ha:rebuild:said:' + ident, 'v': json.dumps(said, default=str)})
    except Exception:                                   # noqa: BLE001
        pass
    finally:
        try:
            far.close()
        except Exception:                               # noqa: BLE001
            pass


def ha_rebuild_serve(daemon):
    \"\"\"A rebuild the other node asked of this one: taken once, fresh, and only when what comes in
    here does not go - a node that takes the other's rows as it should is not emptied on a word
    from the other's database.\"\"\"
    store = daemon.store
    me = node_name()
    lo = 'ha:rebuild:ask:%s:' % me
    rows = [r for r in store.db.rows('SELECT k, v FROM meta WHERE substr(k, 1, %d) = ?' % len(lo), (lo,))
            if r['k'].startswith(lo)]
    for r in rows:
        store.drop_meta(r['k'])
        ask = json_obj(r.get('v')) or {}
        ident = str(ask.get('ident') or r['k'].rsplit(':', 1)[1])[:40]
        base = {'ident': ident, 'node': me, 'by': ask.get('by'), 'asked_at': fnum(ask.get('at'))}
        if time.time() - fnum(ask.get('at')) > REBUILD_ASK_S:
            continue
        rep = ha_repl_state(store)
        inc = rep.get('incoming') or []
        flowing = inc and all(x.get('enabled') and x.get('running') and not x.get('broken') for x in inc)
        if flowing:
            _rebuild_tell(ident, dict(base, state='refused', at=time.time(),
                                      words='%s takes the rows of %s as it should - not rebuilt on a word '
                                            'from there. If it is meant, rebuild it on its own pages.'
                                            % (me, ask.get('from') or 'the other node')))
            store.add_event('ha', 'a rebuild of %s asked by %s on %s was not done: what comes in from it '
                                  'goes as it should' % (me, ask.get('by'), ask.get('from')), 'warn')
            continue
        who = '%s on %s' % (ask.get('by') or '?', ask.get('from') or 'the other node')
        try:
            ha_resync_job(store, who)
        except ValueError as e:
            _rebuild_tell(ident, dict(base, state='failed', at=time.time(), words=str(e)[:300]))
            continue
        _rebuild_tell(ident, dict(base, state='running', at=time.time(), words='begun on %s' % me))

        def follow(ident=ident, base=base):
            last = None
            while True:
                time.sleep(2)
                j = dict(DB_JOB)
                said = dict(base, at=time.time(),
                            state='running' if j.get('running') else ('failed' if j.get('error') else 'done'),
                            done=int(j.get('done') or 0), whole=int(j.get('whole') or 0),
                            words=str(j.get('error') or j.get('says') or '')[:300])
                if said != last:
                    _rebuild_tell(ident, said)
                    last = said
                if not j.get('running'):
                    return
        threading.Thread(target=follow, name='rebuild-tell', daemon=True).start()


# ---- the data checksums of PostgreSQL (1.0.370) ------------------------------------------------
PG_SUMS = {'at': -1e12, 'v': None}


def pg_checksums_state(store):
    \"\"\"Whether this node's PostgreSQL checks each page it reads against a checksum: a page the
    storage changed under it is said as an error instead of read as it is. Every 10 min at most.\"\"\"
    if store.db.engine != 'postgres':
        return None
    if time.monotonic() - PG_SUMS['at'] < 600 and PG_SUMS['v']:
        return PG_SUMS['v']
    on = str(store.db.value('SHOW data_checksums') or '').strip().lower() == 'on'
    try:
        size = int(store.db.value('SELECT pg_database_size(current_database())') or 0)
    except Exception:                                   # noqa: BLE001
        size = 0
    try:
        fails = int(store.db.value('SELECT COALESCE(checksum_failures, 0) FROM pg_stat_database '
                                   'WHERE datname = current_database()') or 0)
    except Exception:                                   # noqa: BLE001
        fails = 0
    PG_SUMS.update(at=time.monotonic(), v={'on': on, 'size': size, 'failures': fails,
                                           'here': not db_agent_here(), 'at': time.time()})
    return PG_SUMS['v']
""")
print('rebuild 370 ok')
