"""1.0.360 (server, PARTS): a node put back to an older copy of its disk (a VM snapshot, a disk backup) told for
certain - the chain in the heartbeats (87r_revert.py), and what is done about it."""
import sys, pathlib, shutil
PARTS = pathlib.Path(sys.argv[1])
HERE = pathlib.Path(__file__).resolve().parent


def edit(name, pairs, base=PARTS):
    p = base / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


shutil.copyfile(HERE / '87r_revert.py', PARTS / '87r_revert.py')
edit('build.sh', [('parts/87z_clock.py ', 'parts/87z_clock.py parts/87r_revert.py ')], base=PARTS.parent)

# The setting: what a node does once it knows it went back (warn = as until now, nothing changes).
edit('00_head.py', [
    ("""    'split_report': 0,
""", """    'split_report': 0,
    # A node put back to an older copy of its disk (1.0.360, docs/snapshots.md): warn only, or
    # also step aside until it is rebuilt (only while the other node answers).
    'revert_mode': 'warn',
"""),
    ("""    'split_mode': ('off', 'arbiter', 'priority'), 'split_after_s': (5, 300),""",
     """    'split_mode': ('off', 'arbiter', 'priority'), 'split_after_s': (5, 300),
    'revert_mode': ('warn', 'aside'),"""),
    ("""    'split_report': 'Warn while apart, report afterwards',
""", """    'split_report': 'Warn while apart, report afterwards',
    'revert_mode': 'A node put back to a snapshot',
"""),
])

# The heartbeat carries the chain; one written at a time; checked after it is in.
edit('87_ha.py', [
    ("""    beat['mid'] = machine_id()
    name_clash_check(store, beat)
    store.set_meta('node:' + node_name(), json.dumps(beat))
    return beat
""", """    beat['mid'] = machine_id()
    name_clash_check(store, beat)
    # The chain that tells a node put back to a snapshot (1.0.360): one heartbeat at a time, so
    # that what goes over is a chain. Nothing of it with one node or one shared database.
    with REVERT_LOCK:
        try:
            link = revert_stamp(store, beat)
        except Exception as e:                          # noqa: BLE001
            link = None
            for k in ('tl', 'seen', 'fork', 'revert'):
                beat.pop(k, None)
            log_sparing('revert-stamp', 'the heartbeat\\'s chain: %s' % e, 'warn', every=600)
        store.set_meta('node:' + node_name(), json.dumps(beat))
        revert_stamped(link)
    try:
        revert_check(store, daemon)
    except Exception as e:                              # noqa: BLE001
        log_sparing('revert-check', 'the check for a node put back to a snapshot: %s' % e,
                    'warn', every=600)
    return beat
"""),
    # Rebuilt from the other node: a new chain - what was found is over.
    ("""        HA_REBUILDER[0] = None
        HA_REBUILDING.clear()
""", """        if done:
            try:
                revert_reset('rebuilt from the other node')     # 1.0.360
            except Exception:                           # noqa: BLE001
                pass
        HA_REBUILDER[0] = None
        HA_REBUILDING.clear()
"""),
])

# A copy put back: the chains it holds are of its time - taken out, so it is no snapshot.
edit('85_dbfiles.py', [
    ("""                dbguard_resign(store, 'a copy put back by %s' % by)
            except Exception as e:                      # noqa: BLE001
                log('the rows put back could not be signed: %s' % e, 'warn')
""", """                dbguard_resign(store, 'a copy put back by %s' % by)
            except Exception as e:                      # noqa: BLE001
                log('the rows put back could not be signed: %s' % e, 'warn')
            revert_after_restore(store, 'a copy put back by %s' % by)       # 1.0.360
"""),
])

# Stepped aside (revert_mode aside): maintenance nobody wrote, over once rebuilt; and the other node
# sees it as out of service.
edit('88_upgrade.py', [
    ("""        return {'on': True, 'why': 'stepped aside: ' + (CLOCK['why'] or 'this node is not well'),
                'clock': True}
""", """        return {'on': True, 'why': 'stepped aside: ' + (CLOCK['why'] or 'this node is not well'),
                'clock': True}
    if REVERT['self'] and revert_aside():
        # Put back to a snapshot (1.0.360, revert_mode aside): out of service until rebuilt,
        # only while the other node answers.
        return {'on': True, 'why': 'stepped aside: ' + REVERT_WHY, 'revert': True}
"""),
    ("""    for k in ('clock:state:', 'split:state:'):
        row = _meta_json(store, k + name) or {}
        if row.get('role') == 'aside' and now - (fnum(row.get('at')) - sk) < 40:
            return True
    return False
""", """    for k in ('clock:state:', 'split:state:'):
        row = _meta_json(store, k + name) or {}
        if row.get('role') == 'aside' and now - (fnum(row.get('at')) - sk) < 40:
            return True
    # Put back to a snapshot and stepped aside for it (1.0.360): its heartbeat says so.
    beat = _meta_json(store, 'node:' + name) or {}
    rv = beat.get('revert') if isinstance(beat.get('revert'), dict) else None
    if rv and rv.get('aside') and now - (fnum(beat.get('at')) - sk) < 60:
        return True
    return False
"""),
])

# The problems on top of every page.
edit('80_daemon.py', [
    ("""        try:
            if ntp_problem():
                problems.append(ntp_problem())
        except Exception:                               # noqa: BLE001
            pass
""", """        try:
            if ntp_problem():
                problems.append(ntp_problem())
        except Exception:                               # noqa: BLE001
            pass
        try:
            if revert_problem():                        # a snapshot (1.0.360)
                problems.insert(0, revert_problem())
            problems.extend(revert_peer_problems())
        except Exception:                               # noqa: BLE001
            pass
"""),
])

# The alerts by mail.
edit('88z_alerts.py', [
    ("""        vers = sorted({str(b.get('version')) for b in beats.values()
                       if b.get('version') and b.get('alive', True)})
""", """        # A node put back to an older copy of its disk (1.0.360): its own word, or the other's.
        try:
            for n, rv in sorted(revert_from_rows([dict(b, name=k) for k, b in beats.items()
                                                  if isinstance(b, dict)]).items()):
                add('revert:' + n, 'bad', n,
                    _al(lang, 'Uzel %s byl vrácen do starší kopie disku (snapshot)' % n,
                        '%s was put back to an older copy of its disk (a snapshot)' % n),
                    _al(lang, 'Chybí na něm nejméně %s zápisů a databáze obou uzlů se rozcházejí. '
                              'Přestavte %s z druhého uzlu: Nastavení → Vysoká dostupnost.',
                        'At least %s of what was written on it is missing and the two databases '
                        'drift apart. Rebuild %s from the other node: Settings → High '
                        'availability.') % (_rv_dur(rv.get('behind_s')), n), 'ha')
        except Exception:                               # noqa: BLE001
            pass
        vers = sorted({str(b.get('version')) for b in beats.values()
                       if b.get('version') and b.get('alive', True)})
"""),
])

# healthz?check=all: degraded; the HA page: what is known; its two actions and the setting.
edit('90_api.py', [
    ("""            out['replication'] = {'ok': False}
    return out
""", """            out['replication'] = {'ok': False}
        # Put back to a snapshot (1.0.360): healthz.php says 'degraded: put back to a snapshot'.
        out['reverted'] = bool(REVERT['self'])
    return out
"""),
    ("""            'readdress': readdress_view(h.store) if CONFIG.get('ha_mode') == 'replicated' else None}
""", """            'readdress': readdress_view(h.store) if CONFIG.get('ha_mode') == 'replicated' else None,
            'revert': revert_view(h.store)}
"""),
    ("""    act = b.get('action')
    if act == 'readdress':
""", """    act = b.get('action')
    # A node put back to a snapshot (1.0.360): what was found set aside, or the mode chosen.
    if act == 'revert_set_aside':
        if not revert_active():
            raise ApiError(400, 'this node does not replicate')
        got = revert_set_aside(h.store, s['name'], daemon=h.d)
        return {'message': 'set aside - both nodes check each other again from now on',
                'had': bool(got.get('was')), 'revert': revert_view(h.store)}
    if act == 'revert_forget':
        peer = str(b.get('name') or '')
        if peer not in REVERT['fork']:
            raise ApiError(400, 'nothing was found about %s' % (peer or 'that node'))
        revert_forget_peer(h.store, peer, s['name'])
        return {'message': 'set aside', 'revert': revert_view(h.store)}
    if act == 'revert_mode':
        m = str(b.get('mode') or '')
        if m not in ('warn', 'aside'):
            raise ApiError(400, 'warn or aside')
        many = len(ha_nodes(h.store)) > 1
        h.d.save_settings({'revert_mode': m}, by=s['name'], node='*' if many else None)
        h.store.add_event('settings', '%s chose what a node put back to a snapshot does: %s' % (
            s['name'], 'warn only' if m == 'warn' else 'step aside until rebuilt, while the other '
            'node answers'), 'warn', who=s['name'])
        return {'message': 'kept - each node follows it within seconds', 'mode': m}
    if act == 'readdress':
"""),
])

# otp --ha-status says it.
edit('95_cli.py', [
    ("""                                   mine[0].get('address') or '?', mine[0].get('host') or '?',
                                   node_name(), node_name())))
        if store.db.engine != 'postgres':
""", """                                   mine[0].get('address') or '?', mine[0].get('host') or '?',
                                   node_name(), node_name())))
        # Put back to a snapshot (1.0.360).
        for n, rv in sorted(revert_from_rows(rows).items()):
            print(pal.bad_line('%s was put back to an older copy of its disk (a snapshot or a disk '
                               'backup): at least %s missing, seen by %s - rebuild it from the other '
                               'node: on %s, otp --maintenance on; otp --ha-resync --yes; '
                               'otp --maintenance off' % (n, _rv_dur(rv.get('behind_s')),
                                                          rv.get('by') or '?', n)))
        if store.db.engine != 'postgres':
"""),
])
print('server 360 ok')
