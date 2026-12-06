"""1.0.351 (server, PARTS): the protections in the monitoring - SNMP .18, Prometheus."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = PARTS / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


# ---- 1. what the protections hold now, counted once for SNMP and Prometheus ----
edit('90p_metrics.py', [
("""def metrics_text(daemon):
    store = daemon.store
""",
 """def protect_counts(daemon):
    \"\"\"What the protections hold now on this node (1.0.351): places blocked and still counted by the
    sign-in protection of RADIUS, names and addresses of the pages' sign-ins blocked and counted - this
    node's memory, as Lockouts shows them.\"\"\"
    out = {'places_blocked': 0, 'places_counted': 0, 'signin_blocked': 0, 'signin_counted': 0}
    if not hasattr(daemon, 'login_fails'):
        return out
    for r in lockouts_view(daemon):
        k = 'places' if r.get('by') == 'place' else 'signin'
        out[k + ('_blocked' if r.get('locked') else '_counted')] += 1
    return out


def tokens_locked_now(store):
    \"\"\"Tokens locked out now (their wrong codes): of both nodes - the database's.\"\"\"
    return int(store.db.value('SELECT COUNT(*) AS n FROM tokens WHERE locked_until > ?',
                              (time.time(),), 0) or 0)


def metrics_text(daemon):
    store = daemon.store
"""),
("""    m.put('otp_radius_queued', 'gauge', 'RADIUS requests waiting for a worker.',
          [({}, r.get('queued') or 0)])
""",
 """    m.put('otp_radius_queued', 'gauge', 'RADIUS requests waiting for a worker.',
          [({}, r.get('queued') or 0)])
    # The protections (1.0.351): a guessing attack was not seen by the monitoring at all.
    try:
        pc = protect_counts(daemon)
        m.put('otp_guard_on', 'gauge', 'Whether the sign-in protection of RADIUS (a place) is on.',
              [({}, 1 if _setting_on(CONFIG.get('radius_guard')) else 0)])
        m.put('otp_lockouts', 'gauge',
              'Lockouts this node holds now: by place (RADIUS) or sign-in (the pages), blocked or counted.',
              [({'by': 'place', 'state': 'blocked'}, pc['places_blocked']),
               ({'by': 'place', 'state': 'counted'}, pc['places_counted']),
               ({'by': 'signin', 'state': 'blocked'}, pc['signin_blocked']),
               ({'by': 'signin', 'state': 'counted'}, pc['signin_counted'])])
    except Exception as e:                              # noqa: BLE001
        log_sparing('metrics-lockouts', 'Prometheus, the lockouts: %s' % e, 'warn', every=600)
"""),
("""        m.put('otp_clients', 'gauge', 'RADIUS clients.', [({}, len(store.clients()))])
""",
 """        m.put('otp_tokens_locked', 'gauge', 'Tokens locked out now by their wrong codes (both nodes).',
              [({}, tokens_locked_now(store))])
        m.put('otp_clients', 'gauge', 'RADIUS clients.', [({}, len(store.clients()))])
"""),
])

# ---- 2. SNMP .18 otpProtection ----
edit('90s_snmp.py', [
("""                 snmp_mib_mail, snmp_mib_signin, snmp_mib_clock, snmp_mib_logs):""",
 """                 snmp_mib_mail, snmp_mib_signin, snmp_mib_clock, snmp_mib_logs, snmp_mib_protect):"""),
("""# -- the agent -------------------------------------------------------------------------------
class SnmpAgent(object):""",
 """def snmp_mib_protect(daemon, store, db_ok):
    \"\"\".18 (1.0.351): the protections - the sign-in protection of RADIUS on, places blocked and counted,
    the pages' sign-ins blocked and counted (this node), tokens locked out (both nodes).\"\"\"
    B = SNMP_BASE + (18,)
    pc = protect_counts(daemon)
    rows = [(B + (1, 0), 'int', 1 if _setting_on(CONFIG.get('radius_guard')) else 0),
            (B + (2, 0), 'gauge', _sn_g(pc['places_blocked'])),
            (B + (3, 0), 'gauge', _sn_g(pc['places_counted'])),
            (B + (4, 0), 'gauge', _sn_g(pc['signin_blocked'])),
            (B + (5, 0), 'gauge', _sn_g(pc['signin_counted']))]
    if db_ok:
        rows.append((B + (6, 0), 'gauge', _sn_g(tokens_locked_now(store))))
    return rows


# -- the agent -------------------------------------------------------------------------------
class SnmpAgent(object):"""),
])
