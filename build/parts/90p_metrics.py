

# ---- Prometheus (1.0.173) ------------------------------------------------------------------
# https://NODE/metrics - each node's own, in Prometheus' text format: RADIUS
# since the daemon started, the tokens, the database, the cluster and its
# replication, the certificates, the mail queue, isemon and syslog, the alerts
# open now. Asked with the token (Authorization: Bearer ...), kept sealed;
# from the networks set only, where any are. Off until switched on.
METRICS_TOKEN_RE = re.compile(r'^[A-Za-z0-9_.~+/=-]{24,200}\Z')


def _m_esc(v):
    return str(v).replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


class _Metrics(object):
    def __init__(self):
        self.out = []

    def put(self, name, kind, words, samples):
        """samples: [(labels dict, value)] - one family, said once."""
        samples = [(l, v) for l, v in samples if v is not None]
        if not samples:
            return
        self.out.append('# HELP %s %s' % (name, words))
        self.out.append('# TYPE %s %s' % (name, kind))
        for labels, v in samples:
            lab = ','.join('%s="%s"' % (k, _m_esc(x)) for k, x in sorted(labels.items()))
            self.out.append('%s%s %s' % (name, '{%s}' % lab if lab else '',
                                         repr(float(v)) if isinstance(v, float) else int(v)))

    def text(self):
        return '\n'.join(self.out) + '\n'


def protect_counts(daemon):
    """What the protections hold now on this node (1.0.351): places blocked and still counted by the
    sign-in protection of RADIUS, names and addresses of the pages' sign-ins blocked and counted - this
    node's memory, as Lockouts shows them."""
    out = {'places_blocked': 0, 'places_counted': 0, 'signin_blocked': 0, 'signin_counted': 0}
    if not hasattr(daemon, 'login_fails'):
        return out
    for r in lockouts_view(daemon):
        k = 'places' if r.get('by') == 'place' else 'signin'
        out[k + ('_blocked' if r.get('locked') else '_counted')] += 1
    return out


def tokens_locked_now(store):
    """Tokens locked out now (their wrong codes): of both nodes - the database's."""
    return int(store.db.value('SELECT COUNT(*) AS n FROM tokens WHERE locked_until > ?',
                              (time.time(),), 0) or 0)


def metrics_text(daemon):
    store = daemon.store
    m = _Metrics()
    began = time.time()
    me = node_name()
    m.put('otp_info', 'gauge', 'This otp: its version, node and database engine.',
          [({'version': __version__, 'node': me, 'site': CONFIG.get('site_name') or short_host(),
             'engine': store.db.engine}, 1)])
    m.put('otp_start_time_seconds', 'gauge', 'When the daemon started (unix time).',
          [({}, float(daemon.started))])
    # The database: asked once, how long it took.
    t0 = time.time()
    try:
        store.db.value('SELECT 1')
        db_ok = 1
    except Exception:                                   # noqa: BLE001
        db_ok = 0
    m.put('otp_database_up', 'gauge', 'Whether the database answers.', [({}, db_ok)])
    m.put('otp_database_seconds', 'gauge', 'How long SELECT 1 took.',
          [({}, round(time.time() - t0, 6))])
    r = daemon.radius.state() if daemon.radius else {}
    m.put('otp_radius_listening', 'gauge', 'Whether RADIUS listens.',
          [({}, 1 if r.get('listening') else 0)])
    m.put('otp_radius_requests_total', 'counter',
          'RADIUS packets since the daemon started, by what became of them.',
          [({'kind': k}, v) for k, v in sorted(odict(r.get('counts')).items())])
    m.put('otp_radius_queued', 'gauge', 'RADIUS requests waiting for a worker.',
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
    if not db_ok:
        return m.text()
    try:
        tc = store.token_counts()
        m.put('otp_tokens', 'gauge', 'Tokens, by state and kind.',
              [({'state': k}, v) for k, v in sorted(tc.items()) if not k.startswith('kind_')] +
              [({'kind': k[5:]}, v) for k, v in sorted(tc.items()) if k.startswith('kind_')])
        m.put('otp_tokens_locked', 'gauge', 'Tokens locked out now by their wrong codes (both nodes).',
              [({}, tokens_locked_now(store))])
        m.put('otp_clients', 'gauge', 'RADIUS clients.', [({}, len(store.clients()))])
        m.put('otp_realms', 'gauge', 'Realms.', [({}, len(store.realms()))])
        m.put('otp_directories', 'gauge', 'Directories (Active Directory).',
              [({}, len(daemon.dirs))])
        day = time.time() - 86400
        # On the pages' reading connection (1.0.186), not the one /api/health
        # and the ticks share: a day of requests counted is not quick.
        try:
            rd = daemon.reader()
        except Exception:                               # noqa: BLE001
            rd = store
        rows = rd.db.rows("SELECT result, COUNT(*) AS n FROM radius_log WHERE ts >= ? AND "
                          "packet = 'Access-Request' GROUP BY result", (day,))
        m.put('otp_radius_last_day', 'gauge',
              'Access-Requests of the last 24 hours in the database (both nodes), by result.',
              [({'result': x['result'] or '?'}, x['n']) for x in rows])
    except Exception as e:                              # noqa: BLE001
        log_sparing('metrics-db', 'Prometheus: %s' % e, 'warn', every=600)
    # The cluster - of one shared database too (1.0.226).
    if in_cluster(store):
        try:
            nodes = ha_nodes(store)
            m.put('otp_ha_node_up', 'gauge', 'Whether each node was heard from lately.',
                  [({'node': n['name']}, 1 if n.get('alive') else 0) for n in nodes])
            m.put('otp_ha_heartbeat_age_seconds', 'gauge', 'Since each node was last heard from.',
                  [({'node': n['name']}, round(fnum(n.get('age')), 1)) for n in nodes])
            rep = ha_repl_state(store)
            m.put('otp_ha_replication_running', 'gauge',
                  'Whether this node takes the other\'s rows (each subscription).',
                  [({'name': x['name']}, 1 if x.get('running') else 0)
                   for x in rep.get('incoming') or []])
            m.put('otp_ha_replication_errors_total', 'counter',
                  'Errors of this node taking the other\'s rows.',
                  [({'name': x['name']}, int(x.get('apply_errors') or 0) +
                    int(x.get('sync_errors') or 0)) for x in rep.get('incoming') or []])
            m.put('otp_ha_replication_behind_bytes', 'gauge',
                  'How far the other node is behind in taking this one\'s rows.',
                  [({'name': x['name']}, int(x.get('behind') or 0))
                   for x in rep.get('outgoing') or []])
        except Exception as e:                          # noqa: BLE001
            log_sparing('metrics-ha', 'Prometheus, the cluster: %s' % e, 'warn', every=600)
    # The certificates of the pages.
    try:
        certs = []
        for t in tls_targets(store):
            info = (tls_profile(store, t) or {}).get('info') or {}
            if info.get('not_after'):
                certs.append(({'target': 'vip' if t == 'vip' else t,
                               'name': info.get('cn') or ''}, float(info['not_after'])))
        m.put('otp_certificate_expiry_timestamp_seconds', 'gauge',
              'When the certificate of each node and of the VIP address ends (unix time).', certs)
    except Exception:                                   # noqa: BLE001
        pass
    try:
        q = mailq_counts(store)
        m.put('otp_mail_queue', 'gauge', 'Mail waiting or failed, by state.',
              [({'state': k}, v) for k, v in sorted(q.items())])
    except Exception:                                   # noqa: BLE001
        pass
    for what, obj in (('isemon', getattr(daemon, 'shipper', None)),
                      ('siem', getattr(daemon, 'siem', None))):
        if not obj:
            continue
        st = obj.state()
        if not st.get('on'):
            continue
        m.put('otp_%s_sent_total' % what, 'counter', 'Lines sent since the daemon started.',
              [({'target': k}, v) for k, v in sorted(odict(st.get('sent')).items())] or
              [({'target': t}, 0) for t in st.get('targets') or []])
        m.put('otp_%s_trouble' % what, 'gauge', 'Whether a target is in trouble now.',
              [({'target': t}, 1 if t in odict(st.get('trouble')) else 0)
               for t in st.get('targets') or []])
        m.put('otp_%s_dropped_total' % what, 'counter', 'Lines dropped, the queue full.',
              [({}, st.get('dropped') or 0)])
    try:
        probs = alert_problems(store, 'en')
        m.put('otp_alerts_open', 'gauge', 'What the alerts see wrong now, by level.',
              [({'level': lv}, sum(1 for p in probs.values() if p.get('level') == lv))
               for lv in ('bad', 'warn')])
        m.put('otp_alert', 'gauge', 'Each thing wrong now (1), with its key.',
              [({'key': k, 'level': p.get('level') or ''}, 1) for k, p in sorted(probs.items())])
    except Exception as e:                              # noqa: BLE001
        log_sparing('metrics-alerts', 'Prometheus, the alerts: %s' % e, 'warn', every=600)
    try:
        for name, words, kind, rows in _db_agent_metrics(store):     # only with an agent (1.0.289)
            m.put(name, kind, words, rows)
    except Exception as e:                              # noqa: BLE001
        log_sparing('metrics-dbagent', 'Prometheus, the database agent: %s' % e, 'warn', every=600)
    m.put('otp_high_security', 'gauge', 'Whether high security is on.',
          [({}, 1 if CONFIG.get('high_security') else 0)])
    m.put('otp_scrape_seconds', 'gauge', 'How long this answer took.',
          [({}, round(time.time() - began, 6))])
    return m.text()


def metrics_allowed(client):
    nets = [w for w in re.split(r'[\s,;]+', str(CONFIG.get('metrics_from') or '')) if w]
    if not nets:
        return True
    try:
        a = ipaddress.ip_address(str(client or '').strip('[]'))
    except ValueError:
        return False
    for n in nets:
        try:
            if a in ipaddress.ip_network(n, strict=False):
                return True
        except ValueError:
            continue
    return False


@route('GET', '/api/metrics')
def _metrics(h):
    """What metrics.php asks, with the scraper's token - not a session."""
    if not CONFIG.get('metrics'):
        raise ApiError(404, 'Prometheus metrics are off (Settings → Monitoring)')
    want = unseal_secret(CONFIG.get('metrics_token') or '') or ''
    given = str(h.headers.get('X-Otp-Metrics') or '')
    if not want or not hmac.compare_digest(given.encode(), want.encode()):
        raise ApiError(401, 'the token is not the one set (Authorization: Bearer ...)')
    if not metrics_allowed(h.client_ip()):
        raise ApiError(403, 'not from the networks Prometheus may ask from')
    # The same answer for 10 s (1.0.186): two Prometheus servers, or one asking
    # every few seconds, each made the whole count again.
    with METRICS_CACHE['lock']:
        if time.time() - METRICS_CACHE['at'] > 10 or not METRICS_CACHE['text']:
            METRICS_CACHE['text'] = metrics_text(h.d)
            METRICS_CACHE['at'] = time.time()
        return {'text': METRICS_CACHE['text']}


METRICS_CACHE = {'at': 0.0, 'text': '', 'lock': threading.Lock()}


@route('POST', '/api/metrics')
def _metrics_do(h):
    """A new token (shown once), and what the scrape looks like now."""
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act == 'token':
        tok = secrets.token_urlsafe(32)
        h.d.save_settings({'metrics_token': tok}, by=s['name'])
        h.store.add_event('settings', '%s made a new token for Prometheus - the one before no '
                          'longer opens /metrics' % s['name'], 'warn', who=s['name'])
        return {'token': tok}
    if act == 'preview':
        h.store.add_event('settings', '%s looked at what Prometheus reads (/metrics)' % s['name'],
                          who=s['name'])                        # 1.0.357
        return {'text': metrics_text(h.d)}
    raise ApiError(400, 'no such thing to do')
