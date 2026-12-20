"""1.0.370 (from a real cluster): replication from otp1 to otp2 stopped for a day and nothing said
so. Each restart of otp2's subscription met a hole in otp1's write-ahead log (its storage lost a
write it had confirmed, at a planned shutdown of every machine), so it ended at once and was tried
again every 5 s; otp1 saw only "not taken", which did not count as unhealthy - no alert, and the
upgrade was let start and waited for good.

- ha_repl_state: what goes out and is not taken for 3 min counts (healthy False, 'stalled');
  each slot says how long it has not been taken.
- A slot not taken that long, the other node alive: its first change read (peeked, nothing moved)
  every 10 min. PostgreSQL's own refusal - the log missing or unreadable where the slot stands -
  makes it 'broken': said in the state, the health row, an event once, the alert.
- The rebuild's check of the other node's subscription is made from where it can be: this node's
  own database over 127.0.0.1 (the other node's address was tried from this node itself, which
  pg_hba.conf rightly refuses - the rebuild ended half done).
- A node may ask the other to rebuild itself (the pages of one node, the other broken): written
  straight into the other's database, taken only when its own replication coming in does not run.
"""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts')


def sub(fn, a, b, n=1):
    p = os.path.join(P, fn)
    s = open(p).read()
    assert s.count(a) == n, '%s: %d x %r' % (fn, s.count(a), a[:80])
    s = s.replace(a, b)
    open(p, 'w').write(s)


# ---- the state ------------------------------------------------------------------------------
sub('87_ha.py', """    healthy = bool(out['incoming']) and all(x['enabled'] and x['running'] for x in
                                            out['incoming']) and bool(out['outgoing']) and \\
        all(x['wal_status'] not in ('lost',) for x in out['outgoing'])
    out['healthy'] = healthy
    out['lost'] = any(x.get('wal_status') == 'lost' for x in out['outgoing'])
    return out
""", '''    healthy = bool(out['incoming']) and all(x['enabled'] and x['running'] for x in
                                            out['incoming']) and bool(out['outgoing']) and \\
        all(x['wal_status'] not in ('lost',) for x in out['outgoing'])
    # What goes out and is not taken (1.0.370): counted after a grace - the other node restarting is
    # not it - and a slot PostgreSQL itself cannot read from is broken, whatever the rest says.
    stalled = []
    try:
        now_m = time.monotonic()
        broken = repl_broken_known(store)
        for x in out['outgoing']:
            nm = x.get('name') or ''
            if x.get('active'):
                REPL_IDLE.pop(nm, None)
            elif not out.get('trouble'):
                REPL_IDLE.setdefault(nm, now_m)
            x['idle_s'] = int(now_m - REPL_IDLE[nm]) if nm in REPL_IDLE else 0
            if broken.get(nm):
                x['broken'] = broken[nm]
                stalled.append({'dir': 'out', 'name': nm, 'broken': True,
                                'words': 'what this node writes cannot be read for %s: %s'
                                         % (out['peer'] or 'the other node', broken[nm].get('why') or '')})
            elif x['idle_s'] >= REPL_IDLE_GRACE_S:
                stalled.append({'dir': 'out', 'name': nm,
                                'words': '%s has not taken what this node writes for %s'
                                         % (out['peer'] or 'the other node', human_span(x['idle_s']))})
        for x in out['incoming']:
            nm = x.get('name') or ''
            if broken.get(nm):
                x['broken'] = broken[nm]
            if not (x.get('enabled') and x.get('running')):
                stalled.append({'dir': 'in', 'name': nm, 'broken': bool(broken.get(nm)),
                                'words': ('what %s writes does not come here: %s' % (
                                    out['peer'] or 'the other node', broken[nm].get('why') or ''))
                                if broken.get(nm) else
                                ('what %s writes does not come here (%s)' % (
                                    out['peer'] or 'the other node',
                                    'paused' if not x.get('enabled') else 'not running'))})
    except Exception:                                   # noqa: BLE001
        pass
    out['stalled'] = stalled
    out['broken'] = [x for x in stalled if x.get('broken')]
    out['healthy'] = healthy and not stalled
    out['lost'] = any(x.get('wal_status') == 'lost' for x in out['outgoing'])
    return out


# ---- a slot not taken, and one PostgreSQL cannot read from (1.0.370) ------------------------------
REPL_IDLE = {}                    # slot: when it was first seen not taken (monotonic), this process
REPL_IDLE_GRACE_S = int(os.environ.get('OTP_REPL_IDLE_GRACE_S') or 180)
REPL_PROBE_EVERY_S = int(os.environ.get('OTP_REPL_PROBE_EVERY_S') or 600)
REPL_PROBE = {'at': {}, 'last': 0.0}
REPL_BROKEN = {}                  # slot: {'slot', 'at', 'why', 'publisher', 'subscriber'} - found here
# What PostgreSQL says when the write-ahead log a slot stands in is gone or cannot be read: nothing
# but a rebuild of the node that takes from it ends it.
REPL_BROKEN_RE = re.compile(
    r'could not find record (?:while sending logically-decoded data|for logical decoding)|invalid record length at|'
    r'invalid magic number|incorrect resource manager data checksum|invalid resource manager ID|'
    r'record with incorrect prev-link|unexpected pageaddr|contrecord is requested|'
    r'requested WAL segment \\S+ has already been removed|could not read from (?:log segment|file)|'
    r'can no longer get changes from replication slot|cannot read from logical replication slot',
    re.I)


def repl_broken_known(store=None):
    """The broken slots known here: found by this node (its own slots), or said by the other node in
    its health row (1.0.370) - the subscription here takes from a slot there."""
    out = {k: dict(v) for k, v in REPL_BROKEN.items()}
    if store is None:
        return out
    try:
        me = node_name()
        for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
            if r['k'] == 'host:health:' + me:
                continue
            row = json_obj(r.get('v')) or {}
            for nm, b in (odict(row.get('repl_broken')) or {}).items():
                if isinstance(b, dict) and nm not in out:
                    out[nm] = dict(b)
    except Exception:                                   # noqa: BLE001
        pass
    return out


def repl_slot_probe(store, force=False):
    """This node's slots looked at, every minute at most (the daemon's loop): one not taken for
    REPL_IDLE_GRACE_S, with the other node alive, has its first change read - peeked, so nothing is
    moved on - every REPL_PROBE_EVERY_S. PostgreSQL refusing it with one of REPL_BROKEN_RE makes it
    broken; read, or taken again, makes it well. Returns REPL_BROKEN."""
    if CONFIG.get('ha_mode') != 'replicated' or store.db.engine != 'postgres':
        return REPL_BROKEN
    now_m = time.monotonic()
    if not force and now_m - REPL_PROBE['last'] < 60:
        return REPL_BROKEN
    REPL_PROBE['last'] = now_m
    rows = store.db.rows("SELECT slot_name AS name, active, wal_status FROM pg_replication_slots "
                         "WHERE slot_name LIKE 'o__!_from!_%' ESCAPE '!' "
                         "AND database = current_database()")
    names = set()
    peer = (CONFIG.get('ha_peer') or '')
    try:
        others = [n for n in ha_nodes(store) if not n.get('me')]
    except Exception:                                   # noqa: BLE001
        others = []
    alive = any(n.get('alive') for n in others)
    peer_name = (others[0].get('name') if others else '') or peer or 'the other node'
    for r in rows:
        nm = r['name']
        names.add(nm)
        if r.get('active'):
            REPL_IDLE.pop(nm, None)
            if nm in REPL_BROKEN:
                repl_broken_clear(store, nm, 'taken again')
            continue
        REPL_IDLE.setdefault(nm, now_m)
        if not force and now_m - REPL_IDLE[nm] < REPL_IDLE_GRACE_S:
            continue
        if not force and now_m - REPL_PROBE['at'].get(nm, -1e12) < REPL_PROBE_EVERY_S:
            continue
        if not alive and not force:
            continue                    # nobody there to take it: not taken is no wonder
        REPL_PROBE['at'][nm] = now_m
        err = ''
        try:
            # Read through, from where the other stands up to 64 MB on: stopped at the first change
            # (upto_nchanges 1) it never reached the record the storage lost, and said all was well.
            store.db.value("SELECT count(*) FROM pg_logical_slot_peek_binary_changes(?, "
                           "(SELECT LEAST(pg_current_wal_lsn(), restart_lsn + 67108864) "
                           "FROM pg_replication_slots WHERE slot_name = ?), NULL, "
                           "'proto_version', '1', 'publication_names', ?)", (nm, nm, HA_PUB))
        except Exception as e:                          # noqa: BLE001
            err = ' '.join(str(e).split())[:400]
        if err and REPL_BROKEN_RE.search(err):
            repl_broken_set(store, nm, scrub_secret(err), peer_name)
        elif not err and nm in REPL_BROKEN:
            repl_broken_clear(store, nm, 'read again')
    for nm in [k for k in REPL_BROKEN if k not in names]:
        repl_broken_clear(store, nm, 'the slot is gone (made afresh)')
    return REPL_BROKEN


def repl_broken_set(store, slot, why, peer_name):
    first = slot not in REPL_BROKEN
    REPL_BROKEN[slot] = {'slot': slot, 'at': (REPL_BROKEN.get(slot) or {}).get('at') or time.time(),
                         'seen': time.time(), 'why': str(why)[:400], 'publisher': node_name(),
                         'subscriber': peer_name}
    if first:
        log('replication to %s is broken: %s' % (peer_name, why), 'error')
        try:
            store.add_event('ha', 'the replication from %s to %s is broken: PostgreSQL on %s cannot '
                                  'read its own log where %s stands (%s) - nothing comes over until '
                                  '%s is rebuilt from %s (Settings → High availability, or on %s: '
                                  'otp --ha-resync --yes)' % (
                                      node_name(), peer_name, node_name(), peer_name, why[:200],
                                      peer_name, node_name(), peer_name), 'bad')
        except Exception:                               # noqa: BLE001
            pass


def repl_broken_clear(store, slot, how):
    was = REPL_BROKEN.pop(slot, None)
    if was:
        log('replication to %s is well again (%s)' % (was.get('subscriber'), how), 'info')
        try:
            store.add_event('ha', 'the replication from %s to %s goes again (%s)' % (
                node_name(), was.get('subscriber') or '?', how), 'info')
        except Exception:                               # noqa: BLE001
            pass
''')

# ---- the rebuild's check of the other node's subscription ---------------------------------------
sub('87_ha.py', """def ha_subscribe(db, sub, conninfo, copy_data):
    \"\"\"A subscription made on `db`. The statement carries the password of
    the account in its conninfo, so it is kept out of PostgreSQL's log for
    the session, and out of any error that comes back.\"\"\"""",
    """def ha_subscribe(db, sub, conninfo, copy_data, probe=None):
    \"\"\"A subscription made on `db`. The statement carries the password of
    the account in its conninfo, so it is kept out of PostgreSQL's log for
    the session, and out of any error that comes back. `probe` (1.0.370): the
    connection tried first, when the subscription is the other node's - made
    there, it connects from there, never from here.\"\"\"""")
sub('87_ha.py', """    try:
        import psycopg2
        probe = psycopg2.connect(conninfo + ' connect_timeout=10')
        probe.close()
    except ImportError:
        pass
    except Exception as e:                              # noqa: BLE001
        said = scrub_secret(' '.join(str(e).split())[:400])
        why = pg_reach_why(said)
        raise ValueError('the other node\\'s database cannot be reached from here, so the '
                         'subscription %s was not made: %s%s'
                         % (sub, said, '' if why == said else ' - ' + why))""",
    """    try:
        import psycopg2
        c = psycopg2.connect((probe or conninfo) + ' connect_timeout=10')
        c.close()
    except ImportError:
        pass
    except Exception as e:                              # noqa: BLE001
        said = scrub_secret(' '.join(str(e).split())[:400])
        # This node's own database tried for the other node's subscription (1.0.370): only the
        # account's password and the database count - how this machine reaches itself does not
        # say how the other one will.
        if probe and not re.search(r'password authentication failed|does not exist|'
                                   r'role .* is not permitted', said, re.I):
            said = ''
        if said:
            why = pg_reach_why(said)
            raise ValueError('the %s database cannot be reached%s, so the subscription %s was not '
                             'made: %s%s' % ('this node\\'s own' if probe else 'other node\\'s',
                                             '' if probe else ' from here', sub, said,
                                             '' if why == said else ' - ' + why))""")
sub('87_ha.py', """        ha_subscribe(remote, mine_on_peer, ha_conninfo(my_host, my_port, name, user, password),
                     copy_data=False)""",
    """        ha_subscribe(remote, mine_on_peer, ha_conninfo(my_host, my_port, name, user, password),
                     copy_data=False, probe=ha_conninfo_self(my_port, name, user, password))""")
sub('87_ha.py', """def ha_drop_sub(db, sub):""", """def ha_conninfo_self(port, name, user, password):
    \"\"\"This node's own database over 127.0.0.1 (1.0.370): what the other node's subscription to it
    is tried with from here - the account's password and the database, not the way to it.\"\"\"
    def q(v):
        return "'%s'" % str(v).replace('\\\\', '\\\\\\\\').replace("'", "\\\\'")
    return 'host=127.0.0.1 port=%d dbname=%s user=%s password=%s sslmode=prefer' % (
        int(port), q(name), q(user), q(password))


def ha_drop_sub(db, sub):""")
print('repl 370 ok')
