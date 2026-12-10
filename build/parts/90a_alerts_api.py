

# ---- alerts and the report on the pages (1.0.162) --------------------------------------
def _report_span(which):
    """The period asked for: the last one ended, or the one going on so far."""
    since, until, _ = report_period()
    if which == 'now':
        return until, time.time()
    return since, until


@route('GET', '/api/alerts')
def _alerts(h):
    h.me('fulladmin')
    return alerts_view(h.store)


@route('POST', '/api/alerts')
def _alerts_do(h):
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    lang = alerts_lang()
    try:
        if act == 'check':
            # Looked at again by the node that sends them only (1.0.211): from the
            # other node's page it could mail them too, beside the lead's own.
            if alerts_lead(h.store):
                alerts_evaluate(h.store, wait=False)     # one going on: its result shown
            return alerts_view(h.store)
        if act == 'test':
            to = _alerts_to()
            if not to:
                raise ValueError('no address to send it to - Send them to')
            now = alert_problems(h.store, lang)
            msg = alert_mail([], [dict(p, key=k) for k, p in now.items()], [], [], to, lang,
                             test=True)
            entry = alert_send(h.store, msg, to, 'test', [])
            h.store.add_event('settings', '%s sent a test alert to %s%s' % (
                s['name'], ', '.join(to), '' if entry['ok'] else ' - %s' % entry.get('said')),
                'info', who=s['name'])
            if not entry['ok'] and entry.get('queued') != 'waiting':
                raise ValueError('it did not go: %s' % entry.get('said'))
            return dict(alerts_view(h.store), message='a test alert went to %s' % ', '.join(to)
                        if entry['ok'] else 'it waits in the outgoing mail: %s' % entry.get('said'))
        if act == 'preview':
            since, until = _report_span(str(b.get('period') or 'last'))
            subject, page, _ = report_build(h.reader, since, until, report_lang())
            # What the report shows, looked at (1.0.357).
            h.store.add_event('settings', '%s looked at the report (%s, %s - %s)' % (
                s['name'], 'so far' if str(b.get('period') or 'last') == 'now' else 'the last period',
                time.strftime('%Y-%m-%d %H:%M', time.localtime(since)),
                time.strftime('%Y-%m-%d %H:%M', time.localtime(until))), who=s['name'])
            return {'subject': subject, 'html': page}
        if act == 'report':
            since, until = _report_span(str(b.get('period') or 'last'))
            entry = report_send(h.store, since, until, by=s['name'], reader=h.reader)
            if not entry['ok'] and entry.get('queued') != 'waiting':
                raise ValueError('it did not go: %s' % entry.get('said'))
            return dict(alerts_view(h.store), message='the report went to %s' % ', '.join(entry['to'])
                        if entry['ok'] else 'it waits in the outgoing mail: %s' % entry.get('said'))
        if act == 'dir_preview':                        # the directory report (1.0.352)
            subject, page, _t, _n = dirrep_build(h.reader, report_lang())
            h.store.add_event('settings', '%s looked at the directory report' % s['name'],
                              who=s['name'])           # 1.0.357
            return {'subject': subject, 'html': page}
        if act == 'dir_report':
            entry = dirrep_send(h.store, by=s['name'], reader=h.reader)
            if not entry['ok'] and entry.get('queued') != 'waiting':
                raise ValueError('it did not go: %s' % entry.get('said'))
            return dict(alerts_view(h.store), message='the directory report went to %s'
                        % ', '.join(entry['to']) if entry['ok']
                        else 'it waits in the outgoing mail: %s' % entry.get('said'))
        if act == 'forget':
            # On the node that sends only (1.0.234): written from another node's older copy, the
            # whole row took back what the sending node had said - the same alerts again.
            if not alerts_lead(h.store):
                raise ValueError('only the node that sends the alerts keeps what was sent - '
                                 'forget it on that node\'s pages')
            st = _alert_state(h.store)
            n = len(st.get('log') or [])
            st['log'] = []
            h.store.set_meta('alerts:state', json.dumps(st))
            # What was sent forgotten, in the events (1.0.357).
            h.store.add_event('settings', '%s cleared the list of alerts sent (%d line(s))' % (s['name'], n),
                              'warn', who=s['name'])
            return alerts_view(h.store)
    except (ValueError, MailError) as e:
        raise ApiError(400, str(e))
    raise ApiError(400, 'no such thing to do')


# ---- to be done by hand, after an update (1.0.258) ----------------------------------------
# Settings → Upgrades: every node's things to be done (88n_after.py). Any account sees how many;
# a full administrator what, the commands, and does "Look again" and "Done".
@route('GET', '/api/after')
def _after(h):
    s = h.me()
    return after_view(h.store, full=s['role'] == 'fulladmin')


@route('POST', '/api/after')
def _after_do(h):
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    node = str(b.get('node') or '').strip()[:64]
    try:
        if act == 'check':
            said = after_look(h.store, node, s['name'])
            return dict(after_view(h.store), message=said)
        if act == 'done':
            ident = str(b.get('id') or '').strip()[:48]
            if not re.match(r'^[a-z0-9][a-z0-9-]{0,40}\Z', ident):
                raise ValueError('which one?')
            said = after_done(h.store, ident, node or node_name(), s['name'])
            return dict(after_view(h.store), message=said)
        if act == 'clear_done':
            # Clear (1.0.260): exactly the lines this page showed; a line come meanwhile stays
            items = b.get('items') if isinstance(b.get('items'), list) else None
            n = after_clear_lately(h.store, items, s['name'])
            return dict(after_view(h.store), message='done lately cleared (%d)' % n)
    except ValueError as e:
        raise ApiError(400, str(e))
    raise ApiError(400, 'no such thing to do')


# ---- syslog / SIEM, the proxy, the disks and the logs (1.0.166) -------------------------
def _siem_view(h):
    nodes = [n['name'] for n in ha_nodes(h.store)] if in_cluster(h.store) else [node_name()]
    me = h.d.siem.state() if getattr(h.d, 'siem', None) else {}
    out = []
    for n in nodes:
        row = _meta_json(h.store, 'host:health:' + n) or {}
        st = me if n == node_name() else odict(row.get('siem'))
        out.append(dict(st, node=n, me=n == node_name(), at=time.time() if n == node_name()
                        else row.get('at')))
    return {'nodes': out, 'on': bool(CONFIG.get('siem'))}


@route('GET', '/api/siem')
def _siem(h):
    h.me('fulladmin')
    return _siem_view(h)


@route('POST', '/api/siem')
def _siem_do(h):
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act == 'result':
        return {'nodes': node_ask_results(h.store, 'siem', str(b.get('id') or ''))}
    if act != 'test':
        raise ApiError(400, 'no such thing to do')
    if not CONFIG.get('siem') or not siem_targets(CONFIG.get('siem_targets')):
        raise ApiError(400, 'no syslog server is set')
    # From every node (1.0.169): each sends its own and says how it went.
    h.store.add_event('settings', '%s sent a test line to the syslog servers from every node'
                      % s['name'], 'info', who=s['name'])
    return node_ask(h.d, 'siem', {'by': s['name'], 'only': str(b.get('node') or '')}, s['name'])


@route('POST', '/api/proxy')
def _proxy_do(h):
    h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    try:
        if act == 'try':
            # On every node (1.0.169); 'result' says what each found so far.
            url = str(b.get('url') or '').strip()
            if url and not re.match(r'^https?://[^\s/]+[^\s]*\Z', url):
                raise ValueError('an address starting https:// (or http://)')
            return node_ask(h.d, 'proxy', {'url': url}, h.me('fulladmin')['name'])
        if act == 'result':
            return {'nodes': node_ask_results(h.store, 'proxy', str(b.get('id') or ''))}
    except ValueError as e:
        raise ApiError(400, str(e))
    raise ApiError(400, 'no such thing to do')


@route('GET', '/api/logs')
def _logs(h):
    h.me('fulladmin')
    return logs_view(h.store)


@route('POST', '/api/logs')
def _logs_do(h):
    h.me('fulladmin')
    b = h.body()
    if str(b.get('action') or '') != 'refresh':
        raise ApiError(400, 'no such thing to do')
    # Every node asks its helper again at its next look (a minute at most);
    # this one at once.
    h.store.set_meta('host:logs:again', '%.3f' % time.time())
    try:
        logs_tick(h.d, force=True)
    except Exception as e:                              # noqa: BLE001
        raise ApiError(400, 'it did not go: %s' % e)
    return logs_view(h.store)


# ---- certificates by ACME (1.0.169) ---------------------------------------------------
@route('GET', '/api/acme/challenge')
def _acme_challenge(h):
    """What acme.php gives the CA on port 80 - no account: the CA asks."""
    got = acme_challenge(h.store, h.arg('token'))
    if got is None:
        raise ApiError(404, 'no such challenge')
    return {'auth': got}


@route('GET', '/api/acme')
def _acme(h):
    h.me('fulladmin')
    return acme_view(h.store)


@route('POST', '/api/acme')
def _acme_do(h):
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    try:
        if act == 'order':
            if not CONFIG.get('acme'):
                raise ValueError('certificates by ACME are off - switch them on and save first')
            # Any of them from any node (1.0.170): the CA's question and the
            # certificate are kept in the database, and the node it is for -
            # every node, for the VIP address - puts it in. Ordered by hand,
            # ACME looks after it from now on.
            target = str(b.get('target') or '')
            if target not in tls_targets(h.store) or \
                    (target == 'vip' and not vip_conf(h.store).get('address')):
                raise ValueError('there is no such certificate')
            name = acme_name_of(h.store, target)
            if not name:
                raise ValueError('the name of this certificate is not known - give it (Its name…)')
            acme_care_set(h.store, target, True, s['name'], 'ordered by hand')
            acme_start(h.store, [(target, name)], s['name'])
            return dict(acme_view(h.store), message='the certificate of %s is being ordered' % name)
        if act == 'order_all':
            # Every certificate asked for at once (1.0.200), one after another in
            # the one thread that orders: the same as Order it now on each card.
            if not CONFIG.get('acme'):
                raise ValueError('certificates by ACME are off - switch them on and save first')
            which, left = [], []
            # The ones chosen in the window (1.0.200); none given: all of them.
            chosen = b.get('targets')
            if chosen is not None and not isinstance(chosen, list):
                raise ValueError('targets is a list')
            for target in acme_wanted(h.store):
                if chosen is not None and target not in [str(x) for x in chosen]:
                    continue
                if target == 'vip' and not vip_conf(h.store).get('address'):
                    continue
                name = acme_name_of(h.store, target)
                if name:
                    which.append((target, name))
                else:
                    left.append(target)
            if not which:
                raise ValueError('none chosen' if chosen is not None and not left else
                                 'no certificate has a name to order it for - give one (Its name…)')
            for target, _n in which:
                acme_care_set(h.store, target, True, s['name'], 'ordered by hand')
            acme_start(h.store, which, s['name'])
            how = 'one after another' if acme_parallel_why(which) else 'side by side'
            return dict(acme_view(h.store), message='%d certificate(s) being ordered, %s: %s%s' % (
                len(which), how, ', '.join(n for _t, n in which),
                ('; no name for ' + ', '.join(left)) if left else ''))
        if act == 'dns_check':
            got = acme_dns_check(h.store)
            rows = [r for r in odict(got).get('rows') or [] if isinstance(r, dict) and r.get('check')]
            h.store.add_event('settings', '%s tested the DNS records of ACME: %d of %d there' % (
                s['name'], sum(1 for r in rows if r.get('ok')), len(rows)), who=s['name'])   # 1.0.357
            return got
        if act == 'put_back':
            target = str(b.get('target') or '')
            if target not in tls_targets(h.store):
                raise ValueError('there is no such certificate')
            acme_put_back(h.store, target, s['name'])
            return dict(acme_view(h.store), message='the certificate from before ACME is back; '
                        'the nodes put it in within a few seconds')
        if act == 'care':
            target = str(b.get('target') or '')
            if target not in tls_targets(h.store):
                raise ValueError('there is no such certificate')
            acme_care_set(h.store, target, bool(b.get('on')), s['name'])
            return acme_view(h.store)
        if act == 'probe':
            got = acme_probe(h.store, str(b.get('target') or ''))
            h.store.add_event('settings', '%s tested whether the CA reaches %s: %s' % (
                s['name'], odict(got).get('url') or odict(got).get('name') or '?',
                'it does' if odict(got).get('ok') else 'it does not%s' % (
                    (': %s' % str(odict(got).get('said') or odict(got).get('error'))[:200])
                    if odict(got).get('said') or odict(got).get('error') else '')),
                'info' if odict(got).get('ok') else 'warn', who=s['name'])     # 1.0.357
            return got
        if act == 'name':
            # Every certificate's name from one page (1.0.170): the other
            # node's and the VIP address's too, not only this node's.
            target = str(b.get('target') or '')
            name = str(b.get('name') or '').strip().lower().rstrip('.')
            if name and not re.match(r'^(?=.{1,253}\Z)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+'
                                     r'[a-z]{2,63}\Z', name):
                raise ValueError('%s is not a full DNS name (like otp2.example.cz)' % name[:80])
            if target == 'vip':
                if not vip_conf(h.store).get('address'):
                    raise ValueError('the VIP address is not set up (Settings → High availability)')
                vip_set(h.store, s['name'], fqdn=name)
            elif target in tls_targets(h.store):
                h.d.save_settings({'acme_node_name': name}, by=s['name'], node=target)
            else:
                raise ValueError('there is no such certificate')
            h.store.add_event('settings', '%s: the certificate of %s is for %s' % (
                s['name'], 'the VIP address' if target == 'vip' else target,
                name or 'its full host name'), who=s['name'])
            return acme_view(h.store)
        if act in ('manual_done', 'manual_drop'):
            # The TXT record put in by hand (1.0.169) - or the order given up.
            got = _meta_json(h.store, 'acme:manual') or {}
            if not got.get('id'):
                raise ValueError('no order waits for a TXT record now')
            if act == 'manual_done':
                got['done'] = time.time()
                h.store.set_meta('acme:manual', json.dumps(got))
            else:
                h.store.db.run("DELETE FROM meta WHERE k = 'acme:manual'")
            h.store.add_event('settings', '%s said the TXT record %s %s' % (
                s['name'], got.get('rr'), 'is in DNS' if act == 'manual_done' else
                'will not be put in - the order is given up'), who=s['name'])
            return acme_view(h.store)
        if act == 'forget':
            h.store.drop_meta('acme:account')
            h.store.add_event('settings', '%s forgot the account at the ACME CA - a new one is '
                              'made at the next order' % s['name'], 'warn', who=s['name'])
            return acme_view(h.store)
    except (ValueError, AcmeError) as e:
        raise ApiError(400, str(e))
    raise ApiError(400, 'no such thing to do')


@route('GET', '/api/dbtls')
def _dbtls(h):
    h.me('fulladmin')
    return dbtls_view(h.store)


@route('POST', '/api/dbtls')
def _dbtls_do(h):
    """The wizard of Encryption to the database server (1.0.170): 'probe' and
    'apply' asked of every node, 'result' what each said so far."""
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act == 'result':
        kind = 'dbtls_probe' if b.get('of') == 'probe' else 'dbtls_apply'
        return {'nodes': node_ask_results(h.store, kind, str(b.get('id') or '')),
                'view': dbtls_view(h.store)}
    mode = str(b.get('mode') or '')
    if mode not in DBTLS_MODES:
        raise ApiError(400, 'the mode is require, verify-ca or verify-full')
    src = str(b.get('ca_source') or 'given')
    if src not in ('given', 'system', 'otp', 'keep'):
        raise ApiError(400, 'the authority is given, the system\'s, otp\'s or the one kept')
    pem = str(b.get('ca_pem') or '').strip()
    if pem and (len(pem) > 20000 or not re.match(
            r'^(-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+?-----END CERTIFICATE-----\s*)+\Z',
            pem)):
        raise ApiError(400, 'the server\'s authority is one or more PEM certificates')
    args = {'mode': mode, 'ca_source': src, 'ca_pem': pem, 'by': s['name'],
            'only': str(b.get('node') or '')}
    if act == 'probe':
        return node_ask(h.d, 'dbtls_probe', args, s['name'])
    if act != 'apply':
        raise ApiError(400, 'no such thing to do')
    phase = str(b.get('phase') or '')
    if phase not in ('server', 'connect', 'server_off'):
        raise ApiError(400, 'the phase is server, connect or server_off')
    if phase == 'connect' and mode not in ('verify-ca', 'verify-full') and \
            dbtls_kind() not in ('sqlite', 'socket') and hisec_enforced('db:tls', h.store):
        raise ApiError(409, 'high security is on: the database is reached with TLS that checks '
                       'its certificate (verify-ca or verify-full) - or make db:tls an '
                       'exception there first')
    args.update(phase=phase, renew=bool(b.get('renew')))
    h.store.add_event('settings', '%s: encryption to the database server - %s%s' % (
        s['name'], {'server': 'the certificates of the PostgreSQLs on the nodes',
                    'connect': 'every node\'s connection to %s' % (mode or 'no TLS'),
                    'server_off': 'otp\'s certificates out of the PostgreSQLs'}[phase],
        (' (only %s)' % args['only']) if args['only'] else ''), 'info', who=s['name'])
    return node_ask(h.d, 'dbtls_apply', args, s['name'])
