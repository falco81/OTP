"""1.0.372 round 1: HA - a broken slot stays broken while the other node's worker comes and goes (no
'broken / goes again' every few minutes); what comes in counted stalled while broken, running or
not; the snapshot check never takes an old copy of the other node's heartbeat for a fork; a
checksums job killed by a restart ends as failed (it held the cluster 'busy' for good); a single
server is not left in maintenance by a failed --pg-checksums on; an ask the root helper never got
ends as failed; a rebuild ask too old is answered; an upgrade's turn counted stuck from its own
start."""
P = '/home/claude/build/parts/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('87_ha.py', [
    ("""    rows = store.db.rows("SELECT slot_name AS name, active, wal_status FROM pg_replication_slots \"""",
     """    rows = store.db.rows("SELECT slot_name AS name, active, wal_status, "
                         "confirmed_flush_lsn::text AS flushed FROM pg_replication_slots \""""),
    ("""        if r.get('active'):
            REPL_IDLE.pop(nm, None)
            if nm in REPL_BROKEN:
                repl_broken_clear(store, nm, 'taken again')
            continue""",
     """        if r.get('active'):
            REPL_IDLE.pop(nm, None)
            # A broken slot is taken a moment every few seconds - the other node's worker tries
            # again and fails at the same record (1.0.372): well only once it moved on from there.
            if nm in REPL_BROKEN and str(r.get('flushed') or '') != \\
                    str(REPL_BROKEN[nm].get('flushed') or ''):
                repl_broken_clear(store, nm, 'taken again')
            continue"""),
    ("""        if err and REPL_BROKEN_RE.search(err):
            repl_broken_set(store, nm, scrub_secret(err), peer_name)""",
     """        if err and REPL_BROKEN_RE.search(err):
            repl_broken_set(store, nm, scrub_secret(err), peer_name, r.get('flushed'))"""),
    ("""def repl_broken_set(store, slot, why, peer_name):
    first = slot not in REPL_BROKEN
    REPL_BROKEN[slot] = {'slot': slot, 'at': (REPL_BROKEN.get(slot) or {}).get('at') or time.time(),
                         'seen': time.time(), 'why': str(why)[:400], 'publisher': node_name(),
                         'subscriber': peer_name}""",
     """def repl_broken_set(store, slot, why, peer_name, flushed=None):
    first = slot not in REPL_BROKEN
    was = REPL_BROKEN.get(slot) or {}
    REPL_BROKEN[slot] = {'slot': slot, 'at': was.get('at') or time.time(),
                         'seen': time.time(), 'why': str(why)[:400], 'publisher': node_name(),
                         'subscriber': peer_name,
                         # where the other node stood when it was found: taken past it is well
                         'flushed': was.get('flushed') if was else (flushed or '')}"""),
    ("""            if broken.get(nm):
                x['broken'] = broken[nm]
            if not (x.get('enabled') and x.get('running')):""",
     """            if broken.get(nm):
                x['broken'] = broken[nm]
            # broken, it is stalled though its worker runs a moment every few seconds (1.0.372)
            if broken.get(nm) or not (x.get('enabled') and x.get('running')):"""),
    ("""        if r.get('pid'):
            REPL_IDLE.pop(k, None)
            REPL_BROKEN_FAR.pop(r['name'], None)
        else:""",
     """        if r.get('pid'):
            REPL_IDLE.pop(k, None)
            if r['name'] in REPL_BROKEN_FAR:
                # the worker is up a moment between its failures (1.0.372): what the other node
                # says is read again, not dropped because a pid was there this second
                down.append(r['name'])
        else:"""),
    ("""    far = ha_peer_db()
    try:
        for r in far.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
            row = json_obj(r.get('v')) or {}""",
     """    far = ha_peer_db()
    try:
        far_rows = far.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'")
        for nm in down:
            REPL_BROKEN_FAR.pop(nm, None)               # as the other node says it now
        for r in far_rows:
            row = json_obj(r.get('v')) or {}"""),
    ("""        if time.time() - fnum(ask.get('at')) > REBUILD_ASK_S:
            continue
        rep = ha_repl_state(store)""",
     """        if time.time() - fnum(ask.get('at')) > REBUILD_ASK_S:
            # answered all the same (1.0.372): the page said "asked" for an hour
            _rebuild_tell(ident, dict(base, state='failed', at=time.time(),
                                      words='the ask came too late (the clocks of the nodes differ by '
                                            'minutes?) - ask again, or on %s: otp --ha-resync --yes' % me))
            continue
        rep = ha_repl_state(store)"""),
])

sub('87r_revert.py', [
    ("""        best = None
        for r in rows:
            t = _rv_tl_of(r)
            if t and (best is None or t['g'] != best[1]['g'] or t['s'] > best[1]['s']):
                best = (r, t)""",
     """        best = None
        for r in rows:
            t = _rv_tl_of(r)
            # the newest by its own beat's time (1.0.372): a copy kept a minute could be taken
            # for the newer of two chains, and its count behind for a fork
            if t and (best is None or fnum(r.get('at')) > fnum(best[0].get('at')) or
                      (fnum(r.get('at')) == fnum(best[0].get('at')) and t['s'] > best[1]['s'])):
                best = (r, t)"""),
    ("""            v = _rv_peer_check(peer, ptl, now)""",
     """            v = _rv_peer_check(peer, ptl, now, fnum(prow.get('at')))"""),
    ("""def _rv_peer_check(peer, ptl, now):
    \"\"\"Whether the OTHER node went back, by what this node saw of it before. Returns a fork
    verdict, or None; moves `seen` on when the chain goes on as it should.\"\"\"
    seen = REVERT['seen'].get(peer)
    if not isinstance(seen, dict) or seen.get('g') != ptl['g']:
        REVERT['seen'][peer] = {'g': ptl['g'], 's': ptl['s'], 'h': ptl['h']}
        REVERT['fork'].pop(peer, None)          # a new chain there: rebuilt, or set aside
        return None
    ss = int(fnum(seen.get('s')))""",
     """def _rv_peer_check(peer, ptl, now, at=0.0):
    \"\"\"Whether the OTHER node went back, by what this node saw of it before. Returns a fork
    verdict, or None; moves `seen` on when the chain goes on as it should. `at`: when it wrote
    that beat - one not newer than the beat seen is an old copy (replication behind, its own
    database not reached), never a fork (1.0.372).\"\"\"
    seen = REVERT['seen'].get(peer)
    if not isinstance(seen, dict) or seen.get('g') != ptl['g']:
        REVERT['seen'][peer] = {'g': ptl['g'], 's': ptl['s'], 'h': ptl['h'], 'at': at}
        REVERT['fork'].pop(peer, None)          # a new chain there: rebuilt, or set aside
        return None
    if at and fnum(seen.get('at')) and at <= fnum(seen.get('at')):
        return None
    ss = int(fnum(seen.get('s')))"""),
    ("""    if bad:
        return {'sig': 'fork:%s:%d' % (ptl['g'], ss), 'from_s': ss,
                'to_s': ptl['s']}
    REVERT['seen'][peer] = {'g': ptl['g'], 's': ptl['s'], 'h': ptl['h']}""",
     """    if bad:
        return {'sig': 'fork:%s:%d' % (ptl['g'], ss), 'from_s': ss,
                'to_s': ptl['s']}
    REVERT['seen'][peer] = {'g': ptl['g'], 's': ptl['s'], 'h': ptl['h'], 'at': at}"""),
])

sub('87h_host.py', [
    ("""        if r.get('state') == 'running' and time.time() - fnum(r.get('at')) < 1800:""",
     """        # from its start, not its last word (1.0.372): a job killed went on saying 'running'
        if r.get('state') == 'running' and time.time() - fnum(r.get('began') or r.get('at')) < SUMS_MAX_S:"""),
    ("""SUMS_ASK_S = 600""",
     """SUMS_ASK_S = 600
SUMS_MAX_S = 6 * 3600              # a job never runs longer (the helper's own cap)"""),
    ("""        got = _sums_read()
        if got.get('id') != row.get('job'):""",
     """        got = _sums_read()
        began = fnum(row.get('began'))
        if began and (began < boot_time() or time.time() - began > SUMS_MAX_S):
            # its unit cannot outlive a restart, nor run this long (1.0.372): it held the cluster
            # 'busy' (no upgrade, no update) and the node in maintenance for good
            sums_put(store, row, state='failed', ended=time.time(),
                     said='the work on %s ended without a word (the machine restarted, or it was '
                          'stopped) - %s may still be in maintenance: otp --pg-checksums, then '
                          'otp --maintenance off' % (me, me))
            store.add_event('settings', 'the data checksums of %s: the work ended without a word '
                                        '(restarted or stopped)' % me, 'bad')
            return
        if got.get('id') != row.get('job'):"""),
    ("""        except ValueError as e:
            sums_put(store, dict(base, state='failed', ended=time.time(), said=str(e)[:400]))
            store.add_event('settings', 'the data checksums of %s could not be switched on: %s' % (me, e), 'bad')""",
     """        except (ValueError, OSError) as e:
            # OSError too (1.0.372): the helper's folder not there, and the same ask went out
            # again every few seconds for ten minutes
            sums_put(store, dict(base, state='failed', ended=time.time(), said=str(e)[:400]))
            store.add_event('settings', 'the data checksums of %s could not be switched on: %s' % (me, e), 'bad')"""),
])

sub('95_cli.py', [
    ("""        print(pal.bad_line('the data checksums are not on: %s' % (failed or 'PostgreSQL says off')))
        print(pal.dim('  %s stays in maintenance - put right, then: otp --maintenance off' % node_name()))
        return 1""",
     """        print(pal.bad_line('the data checksums are not on: %s' % (failed or 'PostgreSQL says off')))
        if not ha and not was_maint:
            # A single server (1.0.372): its database answers as it did - left in maintenance,
            # nobody's RADIUS would be answered at all.
            maintenance_set(store, False, by=who)
            print(pal.dim('  %s is back in service as it was (the checksums still off)' % node_name()))
            return 1
        print(pal.dim('  %s stays in maintenance - put right, then: otp --maintenance off' % node_name()))
        return 1"""),
])

sub('88_upgrade.py', [
    ("""            turn = next((s for s in plan['steps'] if s.get('state') != 'done'), None)
            if turn and turn.get('state') in ('waiting', 'none', None) and not turn.get('said') and \\
                    time.time() - fnum(plan.get('at')) > UPGRADE_STUCK_S:""",
     """            turn = next((s for s in plan['steps'] if s.get('state') != 'done'), None)
            # from when its turn came (1.0.372): from the plan's start, the second node was
            # 'stuck' the moment the first was done
            since = max([fnum(plan.get('at'))] + [fnum(s.get('at')) for s in plan['steps']
                                                   if s.get('state') == 'done'])
            if turn and turn.get('state') in ('waiting', 'none', None) and not turn.get('said') and \\
                    time.time() - since > UPGRADE_STUCK_S:"""),
    ("""                plan['stuck'] = {'node': turn['name'], 'why': why,
                                 'for_s': int(time.time() - fnum(plan.get('at')))}""",
     """                plan['stuck'] = {'node': turn['name'], 'why': why,
                                 'for_s': int(time.time() - since)}"""),
])
print('ha 372 ok')
