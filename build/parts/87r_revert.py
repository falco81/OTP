# ---- a node put back to an older copy of its disk: a snapshot (1.0.360) -----------------------
# A virtual machine reverted to a snapshot, or put back from a disk backup (Veeam, Hyper-V
# checkpoints, VMware snapshots), comes back with a database older than what the other node
# already took from it. Replication cannot mend that: the other node's subscription goes on from
# where it was, so what this node writes next is partly skipped, and what the other wrote
# meanwhile partly never comes back. The two databases drift apart without an error anywhere.
#
# Told for certain, not guessed. Each node's heartbeat (every 15 s) carries a chain of its own:
#
#   tl    {g: the chain's name, s: how many beats, h: a hash, p: [[s, h], ...] the last 40}
#         h(s) = sha256(h(s-1) + 16 random bytes): a node put back to beat 100 writes another
#         101 than the one the other node already saw - and can never write it again.
#   seen  {node: {g, s, h}}   the other node's beat it took last, by this node's word
#   fork  {node: {g, ...}}    the other node went back, as this node saw it
#
# A node is told it went back when the other node's `seen` of it is further on than it is
# (beat 120 seen, it is at 104), or the same beat with another hash, or the other node says
# so (`fork`). Each node also checks the other: its chain may only go on (s up, and the beat
# seen last still in its list `p`). A verdict stands only when it holds 35 s and more - a copy
# put back on purpose rewrites the heartbeat rows too, and the node whose row was rewritten
# starts a new chain (a new g) at its next beat: the old verdict then no longer applies.
#
# Nothing of this runs but with two replicating nodes (ha_mode 'replicated'). It writes
# nothing but fields of the heartbeat. What is done about it: an event, the problems on top of
# every page, a mail of the alerts, healthz?check=all 'degraded', the card on Settings -> High
# availability with its Rebuild - and only when chosen (revert_mode 'aside', off by default),
# this node stepping aside until it is rebuilt, as long as the other node answers.
REVERT_LOCK = threading.Lock()          # one heartbeat written at a time: the chain stays a chain
REVERT_KEEP = 40                        # beats kept in p: 10 minutes at 15 s
REVERT_HOLD_S = 35.0                    # a verdict holds this long before it is said
REVERT_FAR_S = 60.0                     # the other node's row read in its own database
REVERT_WHY = ('this node was put back to an older copy of its disk (a snapshot or a disk '
              'backup) - rebuild it from the other node')
REVERT = {'loaded': False, 'g': '', 's': 0, 'h': '', 'p': [], 'wrote': None,
          'seen': {}, 'fork': {}, 'self': None, 'cand': {}, 'far': None, 'far_at': 0.0,
          'far_busy': False, 'aside_at': 0.0, 'aside': False, 'said': {}}


def revert_active():
    return CONFIG.get('ha_mode') == 'replicated' and bool(CONFIG.get('ha_peer'))


def _rv_new_g():
    return secrets.token_hex(6)


def _rv_tl_of(row):
    tl = (row or {}).get('tl') if isinstance(row, dict) else None
    if not isinstance(tl, dict) or not isinstance(tl.get('g'), str) or not tl.get('g'):
        return None
    try:
        s = int(tl.get('s'))
    except (TypeError, ValueError):
        return None
    if isinstance(tl.get('s'), bool) or s < 0 or not isinstance(tl.get('h'), str):
        return None
    p = []
    for x in tl.get('p') or []:
        if isinstance(x, (list, tuple)) and len(x) == 2 and isinstance(x[1], str):
            try:
                p.append((int(x[0]), x[1]))
            except (TypeError, ValueError):
                pass
    return {'g': tl['g'], 's': s, 'h': tl['h'], 'p': p}


def _rv_own_row(store):
    return _meta_json(store, 'node:' + node_name()) or {}


def _rv_restart(store, why, quiet=False):
    """A new chain: this node's row was written by somebody else (a rebuild, a copy put back),
    or a verdict was set aside by hand. What was seen of the other node and said about it goes
    with it."""
    REVERT.update(g=_rv_new_g(), s=0, h=secrets.token_hex(6), p=[], seen={}, fork={},
                  self=None, cand={}, far=None, far_at=0.0, aside=False)
    if not quiet:
        log('the heartbeat\'s chain started again: %s' % why)


def _rv_load(store):
    row = _rv_own_row(store)
    tl = _rv_tl_of(row)
    if tl:
        REVERT.update(g=tl['g'], s=tl['s'], h=tl['h'], p=list(tl['p'])[-REVERT_KEEP:])
        REVERT['wrote'] = (tl['g'], tl['s'], tl['h'])
        seen = row.get('seen') if isinstance(row.get('seen'), dict) else {}
        REVERT['seen'] = {k: v for k, v in seen.items()
                          if isinstance(v, dict) and isinstance(v.get('g'), str)}
        fork = row.get('fork') if isinstance(row.get('fork'), dict) else {}
        REVERT['fork'] = {k: v for k, v in fork.items()
                          if isinstance(v, dict) and isinstance(v.get('g'), str)}
        me = row.get('revert') if isinstance(row.get('revert'), dict) else None
        REVERT['self'] = me if me and me.get('g') == tl['g'] else None
    else:
        _rv_restart(store, 'first beat with a chain', quiet=True)
        REVERT['wrote'] = None
    REVERT['loaded'] = True


def revert_stamp(store, beat):
    """Into the heartbeat about to be written (under REVERT_LOCK, by heartbeat()): the next link
    of this node's chain, what it saw of the other node, what it found. Returns what to remember
    once the row is in."""
    if not revert_active():
        return None
    if not REVERT['loaded']:
        _rv_load(store)
    else:
        # Its row as the database holds it now: what this node wrote last, or somebody else's
        # (a rebuild copied the other node's copy of it over, a copy was put back).
        tl = _rv_tl_of(_rv_own_row(store))
        now_in = (tl['g'], tl['s'], tl['h']) if tl else None
        if REVERT['wrote'] is not None and now_in != REVERT['wrote']:
            _rv_restart(store, 'this node\'s heartbeat row was written by something else '
                               '(a rebuild, or a copy put back)')
    s = REVERT['s'] + 1
    h = hashlib.sha256((REVERT['h'] + secrets.token_hex(16)).encode()).hexdigest()[:12]
    p = (REVERT['p'] + [(s, h)])[-REVERT_KEEP:]
    beat['tl'] = {'g': REVERT['g'], 's': s, 'h': h, 'p': [list(x) for x in p]}
    beat['seen'] = dict(REVERT['seen'])
    beat['fork'] = dict(REVERT['fork'])
    if REVERT['self']:
        beat['revert'] = dict(REVERT['self'], aside=bool(REVERT['aside']))
    return (s, h, p)


def revert_stamped(got):
    """The heartbeat is in: the chain moves on."""
    if got:
        s, h, p = got
        REVERT.update(s=s, h=h, p=p, wrote=(REVERT['g'], s, h))


def _rv_far_fetch(peer):
    try:
        far = ha_peer_db()
        try:
            REVERT['far'] = (peer, json_obj(far.value('SELECT v FROM meta WHERE k = ?',
                                                      ('node:' + peer,))), time.monotonic())
        finally:
            far.close()
    except Exception:                                   # noqa: BLE001
        pass
    finally:
        REVERT['far_busy'] = False


def _rv_far(peer):
    """The other node's heartbeat as its own database holds it: newer than what replication
    brought, and there at all while replication is down. Read on a thread of its own, every
    minute at most - a database that does not answer holds nothing up."""
    if time.monotonic() - REVERT['far_at'] >= REVERT_FAR_S and not REVERT['far_busy']:
        REVERT['far_busy'] = True
        REVERT['far_at'] = time.monotonic()
        threading.Thread(target=_rv_far_fetch, args=(peer,), name='otp-revert-far',
                         daemon=True).start()
    got = REVERT['far']
    # Fresh only (read within two minutes): an old one would say what is no longer so.
    if got and got[0] == peer and isinstance(got[1], dict) and \
            time.monotonic() - got[2] < 2 * REVERT_FAR_S + 15:
        return got[1]
    return None


def _rv_hold(key, verdict, now):
    """A verdict said only once it held REVERT_HOLD_S: the same one (by its chain) all along."""
    was = REVERT['cand'].get(key)
    if not was or was['sig'] != verdict['sig']:
        REVERT['cand'][key] = {'sig': verdict['sig'], 'since': now, 'first': dict(verdict)}
        return False
    return now - was['since'] >= REVERT_HOLD_S


def _rv_first(key, v):
    """The verdict as it was first seen: how far behind is counted from there (the beats written
    while it held are not what is missing)."""
    was = REVERT['cand'].get(key) or {}
    return was.get('first') or v


def _rv_self_check(peer, prow, now):
    """Whether THIS node went back: by the other node's word of it."""
    me = node_name()
    seen = odict(prow.get('seen')).get(me)
    fork = odict(prow.get('fork')).get(me)
    g, s = REVERT['g'], REVERT['s']
    if isinstance(fork, dict) and fork.get('g') == g:
        return {'how': 'told', 'sig': 'told:%s' % g, 'by': peer,
                'seen_s': int(fnum(fork.get('from_s'))), 'here_s': s}
    if not isinstance(seen, dict) or seen.get('g') != g:
        return None
    try:
        ss = int(seen.get('s'))
    except (TypeError, ValueError):
        return None
    if ss > s:
        return {'how': 'behind', 'sig': 'behind:%s' % g, 'by': peer, 'seen_s': ss,
                'here_s': s}
    mine = dict(REVERT['p'])
    if ss in mine and isinstance(seen.get('h'), str) and mine[ss] != seen['h']:
        return {'how': 'other', 'sig': 'other:%s' % g, 'by': peer, 'seen_s': ss,
                'here_s': s}
    return None


def _rv_peer_check(peer, ptl, now, at=0.0):
    """Whether the OTHER node went back, by what this node saw of it before. Returns a fork
    verdict, or None; moves `seen` on when the chain goes on as it should. `at`: when it wrote
    that beat - one not newer than the beat seen is an old copy (replication behind, its own
    database not reached), never a fork (1.0.372)."""
    seen = REVERT['seen'].get(peer)
    if not isinstance(seen, dict) or seen.get('g') != ptl['g']:
        REVERT['seen'][peer] = {'g': ptl['g'], 's': ptl['s'], 'h': ptl['h'], 'at': at}
        REVERT['fork'].pop(peer, None)          # a new chain there: rebuilt, or set aside
        return None
    if at and fnum(seen.get('at')) and at <= fnum(seen.get('at')):
        return None
    ss = int(fnum(seen.get('s')))
    if ptl['s'] == ss:
        bad = ptl['h'] != seen.get('h')
    elif ptl['s'] < ss:
        bad = True
    else:
        mine = dict(ptl['p'])
        bad = ss in mine and mine[ss] != seen.get('h')
    if bad:
        return {'sig': 'fork:%s:%d' % (ptl['g'], ss), 'from_s': ss,
                'to_s': ptl['s']}
    REVERT['seen'][peer] = {'g': ptl['g'], 's': ptl['s'], 'h': ptl['h'], 'at': at}
    return None


def revert_check(store, daemon=None):
    """After each heartbeat: this node and the other one, checked."""
    if not revert_active() or HA_REBUILDING.is_set() or not REVERT['loaded']:
        return
    with REVERT_LOCK:
        _revert_check(store)
    REVERT['aside'] = bool(revert_aside())


def _revert_check(store):
    now = time.time()
    me = node_name()
    try:
        peers = [n for n in ha_nodes(store) if not n.get('me') and n.get('name') != me]
    except Exception:                                   # noqa: BLE001
        return
    for n in peers:
        peer = n['name']
        rows = [n]
        far = _rv_far(peer)
        if far is not None:
            rows.append(far)
        # The other node's newest word: its row in its own database when that one has a chain
        # of another name (replication has not brought the new one yet), else the further one.
        best = None
        for r in rows:
            t = _rv_tl_of(r)
            # the newest by its own beat's time (1.0.372): a copy kept a minute could be taken
            # for the newer of two chains, and its count behind for a fork
            if t and (best is None or fnum(r.get('at')) > fnum(best[0].get('at')) or
                      (fnum(r.get('at')) == fnum(best[0].get('at')) and t['s'] > best[1]['s'])):
                best = (r, t)
        if best is None:
            continue                                    # a version before 1.0.360 there
        prow, ptl = best
        # This node.
        if REVERT['self'] is None:
            v = _rv_self_check(peer, prow, now)
            if v is None:
                REVERT['cand'].pop('self', None)
            elif _rv_hold('self', v, now):
                first = _rv_first('self', v)
                v = dict(v, here_s=min(v['here_s'], first.get('here_s', v['here_s'])),
                         seen_s=max(v['seen_s'], first.get('seen_s', v['seen_s'])))
                REVERT['self'] = {'g': REVERT['g'], 'at': now, 'how': v['how'], 'by': peer,
                                  'seen_s': v['seen_s'], 'here_s': v['here_s'],
                                  'behind_s': max(0, v['seen_s'] - v['here_s']) * HEARTBEAT_S}
                REVERT['cand'].pop('self', None)
                _rv_said(store, 'self', REVERT['self'])
        # The other node.
        f = REVERT['fork'].get(peer)
        if f and f.get('g') != ptl['g']:
            REVERT['fork'].pop(peer, None)              # rebuilt since, or set aside there
            f = None
        if not f:
            v = _rv_peer_check(peer, ptl, now, fnum(prow.get('at')))
            key = 'peer:' + peer
            if v is None:
                REVERT['cand'].pop(key, None)
            elif _rv_hold(key, v, now):
                REVERT['fork'][peer] = {'g': ptl['g'], 'at': now, 'from_s': v['from_s'],
                                        'to_s': v['to_s']}
                REVERT['cand'].pop(key, None)
                _rv_said(store, 'peer', dict(REVERT['fork'][peer], node=peer))


def _rv_said(store, who, v):
    try:
        if who == 'self':
            words = ('%s was put back to an older copy of its disk (a snapshot or a disk backup): '
                     '%s already had its heartbeat %d, this node remembers only %d - at least %s '
                     'of what was written here is not on it, and the two databases now drift apart. '
                     'Rebuild %s from %s: Settings -> High availability.'
                     % (node_name(), v['by'], v['seen_s'], v['here_s'],
                        _rv_dur(v['behind_s']), node_name(), v['by']))
        else:
            words = ('%s went back to an older copy of its disk (a snapshot or a disk backup): '
                     'its heartbeat came back as %d after %d had been seen here. Rebuild %s from '
                     '%s: Settings -> High availability, on %s.'
                     % (v['node'], v['to_s'], v['from_s'], v['node'], node_name(), v['node']))
        store.add_event('ha', words, 'error')
    except Exception as e:                              # noqa: BLE001
        log('the revert of a node could not be written down: %s' % e, 'warn')
    log('snapshot: ' + (who == 'self' and 'this node went back' or 'the other node went back'),
        'error')


def _rv_dur(s):
    s = int(max(0, s))
    if s < 90:
        return '%d s' % s
    if s < 5400:
        return '%d min' % round(s / 60)
    if s < 172800:
        return '%.1f h' % (s / 3600)
    return '%d days' % round(s / 86400)


def revert_mode():
    m = str(CONFIG.get('revert_mode') or 'warn')
    return m if m in ('warn', 'aside') else 'warn'


REVERT_OTHERS = {'at': 0.0, 'n': 0}


def revert_aside():
    """Stepped aside for having gone back: only when chosen, only while the other node answers
    (asked every 5 s at most - this is asked for every RADIUS packet)."""
    if not REVERT['self'] or revert_mode() != 'aside' or not revert_active():
        return False
    now = time.monotonic()
    if now - REVERT_OTHERS['at'] > 5:
        REVERT_OTHERS['at'] = now
        try:
            store = HA_STORE.get('store')
            REVERT_OTHERS['n'] = len(others_in_service(store)) if store is not None else 0
        except Exception:                               # noqa: BLE001
            pass
    return REVERT_OTHERS['n'] > 0


def revert_reset(why, by=''):
    """A new chain: this node was rebuilt from the other, or what was found was set aside by
    hand. The other node starts over with it at its next look."""
    with REVERT_LOCK:
        was = REVERT['self']
        _rv_restart(None, why, quiet=True)
        # Taken as loaded with nothing to compare: the row in the database (the other node's copy
        # of it after a rebuild) is not read back over the new chain.
        REVERT.update(loaded=True, wrote=None)
    log('the heartbeat\'s chain started again: %s' % why)
    return was


def revert_rebuilt(local):
    """After a rebuild (1.0.362): this node's heartbeat row is the other node's copy of it, with
    the chain of before and what was found about it. Those taken out of it, so that this node
    starts a new chain also when its daemon starts afresh - the command line's rebuild stops it."""
    k = 'node:%s' % node_name()
    beat = json_obj(local.value('SELECT v FROM meta WHERE k = ?', (k,)) or '')
    if isinstance(beat, dict) and any(x in beat for x in ('tl', 'seen', 'fork', 'revert')):
        for x in ('tl', 'seen', 'fork', 'revert'):
            beat.pop(x, None)
        local.run('UPDATE meta SET v = ? WHERE k = ?', (json.dumps(beat), k))


def revert_set_aside(store, by, daemon=None):
    """Settings -> High availability -> It was not put back: the verdict set aside, a new chain
    (both nodes start again from here). Written down."""
    was = revert_reset('set aside by %s' % by, by)
    fork_was = dict(REVERT['fork'])
    store.add_event('ha', '%s set aside that %s was put back to an older copy of its disk%s - '
                          'the nodes check each other again from now on'
                    % (by, node_name(), '' if was else ' (nothing was found)'), 'warn', who=by)
    try:
        heartbeat(store, daemon)
    except Exception:                                   # noqa: BLE001
        pass
    return {'was': was, 'forks': fork_was}


def revert_forget_peer(store, peer, by):
    """What this node found about the OTHER node, set aside (it was rebuilt by other means)."""
    with REVERT_LOCK:
        REVERT['fork'].pop(peer, None)
        REVERT['seen'].pop(peer, None)
        REVERT['cand'].pop('peer:' + peer, None)
    store.add_event('ha', '%s set aside that %s went back to an older copy of its disk'
                    % (by, peer), 'warn', who=by)


def revert_view(store):
    """For the pages, the problems and the alerts: this node and what it found."""
    if not revert_active():
        return {'on': False}
    me = REVERT['self']
    out = {'on': True, 'node': node_name(), 'mode': revert_mode(), 'g': REVERT['g'],
           's': REVERT['s'], 'loaded': REVERT['loaded'], 'aside': bool(REVERT['aside']),
           'self': dict(me, behind_words=_rv_dur(me.get('behind_s'))) if me else None,
           'forks': {k: dict(v) for k, v in REVERT['fork'].items()},
           'watching': {k: {'s': v.get('s')} for k, v in REVERT['seen'].items()},
           'checking': sorted(k for k in REVERT['cand'])}
    # What the other node says of itself (its own `revert`) and of this one (its `fork`).
    try:
        for n in ha_nodes(store):
            if n.get('me'):
                continue
            r = n.get('revert') if isinstance(n.get('revert'), dict) else None
            t = _rv_tl_of(n)
            if r and t and r.get('g') == t['g']:
                out.setdefault('others', {})[n['name']] = {
                    'at': r.get('at'), 'by': r.get('by'), 'seen_s': r.get('seen_s'),
                    'here_s': r.get('here_s'), 'behind_s': r.get('behind_s'),
                    'behind_words': _rv_dur(r.get('behind_s')), 'aside': bool(r.get('aside'))}
            out.setdefault('chains', {})[n['name']] = bool(t)
    except Exception:                                   # noqa: BLE001
        pass
    return out


def revert_problem():
    """The words for the problems on top of every page, on this node."""
    me = REVERT['self'] if revert_active() else None
    if not me:
        return ''
    return ('this node was put back to an older copy of its disk (a snapshot or a disk backup): '
            'at least %s of what was written here is missing and the nodes drift apart - rebuild '
            'it from %s: Settings → High availability%s'
            % (_rv_dur(me.get('behind_s')), me.get('by') or 'the other node',
               ' (stepped aside meanwhile)' if REVERT['aside'] else ''))


def revert_peer_problems():
    if not revert_active():
        return []
    return ['%s went back to an older copy of its disk (a snapshot or a disk backup) - rebuild '
            'it from this node: on %s, Settings → High availability' % (k, k)
            for k in sorted(REVERT['fork'])]


def revert_from_rows(rows):
    """From the heartbeat rows alone (the command line, the alerts): {node: what is known} for
    every node put back to a snapshot - by its own word, or by the other node's."""
    out = {}
    tls = {}
    for r in rows or []:
        if isinstance(r, dict) and r.get('name'):
            t = _rv_tl_of(r)
            if t:
                tls[r['name']] = t
    for r in rows or []:
        if not isinstance(r, dict) or not r.get('name') or r['name'] not in tls:
            continue
        me = r.get('revert') if isinstance(r.get('revert'), dict) else None
        if me and me.get('g') == tls[r['name']]['g']:
            out[r['name']] = {'by': me.get('by') or '', 'behind_s': fnum(me.get('behind_s')),
                              'at': fnum(me.get('at')), 'aside': bool(me.get('aside'))}
        fork = r.get('fork') if isinstance(r.get('fork'), dict) else {}
        for other, f in fork.items():
            if isinstance(f, dict) and other in tls and f.get('g') == tls[other]['g'] and \
                    other not in out:
                out[other] = {'by': r['name'], 'behind_s': max(0.0, (fnum(f.get('from_s')) -
                                                                     fnum(f.get('to_s')))) *
                              HEARTBEAT_S, 'at': fnum(f.get('at')), 'aside': False}
    return out


def revert_after_restore(store, why):
    """A copy put back holds heartbeat rows of the time it was made: their chains are taken
    out (the nodes start new ones at their next beat), so neither node takes the copy for a
    snapshot. This node's own chain starts again too."""
    if not in_cluster(store):
        return
    try:
        for r in store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'node:%'"):
            beat = json_obj(r['v'])
            if isinstance(beat, dict) and any(k in beat for k in ('tl', 'seen', 'fork', 'revert')):
                for k in ('tl', 'seen', 'fork', 'revert'):
                    beat.pop(k, None)
                store.set_meta(r['k'], json.dumps(beat))
    except Exception as e:                              # noqa: BLE001
        log('the heartbeats\' chains after a copy put back: %s' % e, 'warn')
    revert_reset(why)
