"""1.0.370: the probe in the daemon's loop; its findings in the health row, the alert, the events
(the error count of a subscription said at most every 30 min, not every 5 s); the upgrade refused
while a direction does not go, and one that waits says why; a node asked by the other to rebuild."""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts')


def sub(fn, a, b, n=1):
    p = os.path.join(P, fn)
    s = open(p).read()
    assert s.count(a) == n, '%s: %d x %r' % (fn, s.count(a), a[:80])
    s = s.replace(a, b)
    open(p, 'w').write(s)


# ---- the daemon's loop ----------------------------------------------------------------------
sub('80_daemon.py', """                if CONFIG.get('ha_mode') == 'replicated':
                    try:
                        # Never waiting on the root helper for a request before it (1.0.255):""",
    """                if CONFIG.get('ha_mode') == 'replicated':
                    try:
                        repl_slot_probe(self.store)     # a slot not taken, or broken (1.0.370)
                    except DbError:
                        raise
                    except Exception as e:      # noqa: BLE001
                        log_sparing('repl-probe', 'looking at the replication slots: %s' % e,
                                    'warn', every=3600)
                    try:
                        ha_rebuild_serve(self)          # asked by the other node (1.0.370)
                    except DbError:
                        raise
                    except Exception as e:      # noqa: BLE001
                        log_sparing('rebuild-serve', 'a rebuild asked by the other node: %s' % e,
                                    'warn', every=600)
                    try:
                        # Never waiting on the root helper for a request before it (1.0.255):""")

# ---- the health row: the broken slots found here, and the data checksums ------------------------
sub('88z_alerts.py', """    row['ntp_problem'] = str(said(ntp_problem) or '')[:300]""",
    """    row['ntp_problem'] = str(said(ntp_problem) or '')[:300]
    # Found by this node (1.0.370): the other node reads it here - its subscription takes from them.
    if REPL_BROKEN:
        row['repl_broken'] = {k: dict(v) for k, v in REPL_BROKEN.items()}
    cs = said(lambda: pg_checksums_state(daemon.store))
    if cs:
        row['pg_checksums'] = cs""")

# ---- the alert: what does not go, and a broken one said as such ---------------------------------
sub('88z_alerts.py', """            if rs and not rs.get('healthy', True):
                add('repl', 'bad', node_name(),
                    _al(lang, 'Replikace databáze neběží', 'The database replication is down'),
                    _al(lang, 'Změny z jednoho uzlu se nedostávají na druhý%s.',
                        'Changes on one node do not reach the other%s.') % (
                        ' (%s)' % rs['trouble'] if rs.get('trouble') else ''), 'ha')""",
    """            if rs and not rs.get('healthy', True):
                br = [x for x in rs.get('broken') or []]
                if br:
                    # Broken (1.0.370): what to do said, not only that it does not go.
                    b0 = (odict(next((x for x in (rs.get('outgoing') or []) + (rs.get('incoming') or [])
                                      if isinstance(x, dict) and x.get('broken')), {})) or {}).get('broken') or {}
                    src, dst = b0.get('publisher') or '?', b0.get('subscriber') or '?'
                    add('repl', 'bad', node_name(),
                        _al(lang, 'Replikace z %s do %s je poškozená' % (src, dst),
                            'The replication from %s to %s is broken' % (src, dst)),
                        _al(lang, 'PostgreSQL na %s nedokáže přečíst svůj log v místě, kde %s skončil (%s). '
                                  'Nic z %s se na %s nedostane, dokud %s nepřestavíte z %s: Nastavení → '
                                  'Vysoká dostupnost, nebo na %s otp --ha-resync --yes.',
                            'PostgreSQL on %s cannot read its own log where %s stopped (%s). Nothing '
                            'from %s reaches %s until %s is rebuilt from %s: Settings → High '
                            'availability, or on %s otp --ha-resync --yes.') % (
                            src, dst, str(b0.get('why') or '')[:200], src, dst, dst, src, dst), 'ha')
                else:
                    words = '; '.join(str(x.get('words') or '') for x in rs.get('stalled') or [])
                    add('repl', 'bad', node_name(),
                        _al(lang, 'Replikace databáze neběží', 'The database replication is down'),
                        _al(lang, 'Změny z jednoho uzlu se nedostávají na druhý%s.',
                            'Changes on one node do not reach the other%s.') % (
                            ' (%s)' % (rs['trouble'] if rs.get('trouble') else words[:300])
                            if rs.get('trouble') or words else ''), 'ha')""")

# ---- the events: a growing count said every 30 min, not every 5 s -----------------------------
sub('88w_web.py', """        errs = int(x.get('apply_errors') or 0) + int(x.get('sync_errors') or 0)
        was = HA_SEEN.get('err:' + name)
        HA_SEEN['err:' + name] = errs
        if was is not None and errs > was:
            store.add_event('ha', 'replication coming in (%s): %d new error(s), %d in all - '
                                  'Settings - High availability - the errors say what'
                                  % (name, errs - was, errs), 'bad')""",
    """        errs = int(x.get('apply_errors') or 0) + int(x.get('sync_errors') or 0)
        was = HA_SEEN.get('err:' + name)
        HA_SEEN['err:' + name] = errs
        if was is not None and errs > was:
            # Said at once, then at most every 30 min with what came meanwhile (1.0.370): an error
            # that comes back every 5 s wrote 17 000 lines in a day and hid everything else.
            HA_SEEN['errnew:' + name] = HA_SEEN.get('errnew:' + name, 0) + errs - was
            if time.time() - fnum(HA_SEEN.get('errsaid:' + name)) >= REPL_ERR_EVENT_EVERY_S:
                new = HA_SEEN.pop('errnew:' + name, 0)
                HA_SEEN['errsaid:' + name] = time.time()
                br = x.get('broken') or {}
                store.add_event('ha', 'replication coming in (%s): %d new error(s), %d in all%s - '
                                      'Settings - High availability - the errors say what'
                                      % (name, new, errs, ('; it is broken: %s - rebuild this node from '
                                                           'the other' % str(br.get('why') or '')[:200])
                                         if br else (' (said again in 30 min at most while it goes on)'
                                                     if new == 1 else '')), 'bad')""")
sub("88w_web.py", """def ha_watch_tick(""", """REPL_ERR_EVENT_EVERY_S = int(os.environ.get('OTP_REPL_ERR_EVENT_EVERY_S') or 1800)


def ha_watch_tick(""")

# ---- the upgrade: not started while a direction does not go; one that waits says why ----------
sub('88_upgrade.py', """        rep = ha_repl_state(store)
        if not rep.get('healthy'):
            why.append('the replication is not running both ways - see Settings - High '
                       'availability')""",
    """        rep = ha_repl_state(store)
        if not rep.get('healthy'):
            # What does not go said (1.0.370): "not taken" counted too - a node that never gets the
            # plan waits for it for good.
            words = '; '.join(str(x.get('words') or '') for x in rep.get('stalled') or [])
            why.append('the replication is not running both ways%s - see Settings - High '
                       'availability' % ((': ' + words[:300]) if words else ''))""")
sub('88_upgrade.py', """    else:
        plan['state'] = 'running'
    return plan
""", """    else:
        plan['state'] = 'running'
    # The node whose turn it is and that never took it up (1.0.370): said why, on the pages and the
    # command line, instead of "waiting" for good.
    if plan['state'] == 'running':
        try:
            turn = next((s for s in plan['steps'] if s.get('state') != 'done'), None)
            if turn and turn.get('state') in ('waiting', 'none', None) and not turn.get('said') and \\
                    time.time() - fnum(plan.get('at')) > UPGRADE_STUCK_S:
                why = upgrade_stuck_why(store, turn['name'])
                turn['said'] = why
                plan['stuck'] = {'node': turn['name'], 'why': why,
                                 'for_s': int(time.time() - fnum(plan.get('at')))}
        except Exception:                               # noqa: BLE001
            pass
    return plan


UPGRADE_STUCK_S = int(os.environ.get('OTP_UPGRADE_STUCK_S') or 120)


def upgrade_stuck_why(store, name):
    \"\"\"Why `name` has not taken up its part, as far as this node can tell (1.0.370).\"\"\"
    if name == node_name():
        return 'this node has not begun yet - it waits for the other nodes to be in service'
    try:
        n = next((x for x in ha_nodes(store) if x.get('name') == name), None)
    except Exception:                                   # noqa: BLE001
        n = None
    if n is not None and not n.get('alive'):
        return '%s has not been heard from for %s - it cannot begin' % (name, human_span(n.get('age') or 0))
    if CONFIG.get('ha_mode') == 'replicated':
        try:
            rep = ha_repl_state(store)
        except Exception:                               # noqa: BLE001
            rep = {}
        outs = rep.get('outgoing') or []
        if any(x.get('broken') for x in outs):
            return ('the upgrade never reached %s: the replication from %s to %s is broken - stop the '
                    'upgrade, rebuild %s (Settings → High availability), then start it again'
                    % (name, node_name(), name, name))
        if any(not x.get('active') for x in outs):
            return ('the upgrade has not reached %s: %s does not take what %s writes - see Settings → '
                    'High availability' % (name, name, node_name()))
    return '%s has not taken up its part yet' % name
""")
print('wire 370 ok')
