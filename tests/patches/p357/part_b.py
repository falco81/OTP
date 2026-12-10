"""1.0.357 (server, PARTS) part B: every action in the event log, for the SIEM - the tests and probes
of the pages outside 90_api.py (each node's answer under who asked), the second step's codes sent and
each wrong one, the practice copy opened as a role, sign-ins refused under the name tried, settings
saved old -> new, the outgoing mail by id and recipient, backups/dumps/put-backs by who; the command
line's own (--tidy, --radtest, --confirm, --verify, the console at login, SELinux, --ha-join/-resync,
--trusted-proxy, --machine-kept putback, --rename-from-opt, --export-config, --dump-copy by hand) and
the HA commands' stores to the SIEM."""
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


edit('20_db.py', [
    (r"""        env = dict(os.environ)
        r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--dump-copy'],
""",
     r"""        env = dict(os.environ)
        env['OTP_DUMP_CHILD'] = '1'         # asked by otp itself: no event of its own (1.0.357)
        r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--dump-copy'],
"""),
])

edit('80_daemon.py', [
    (r"""
def cli_event_spool(kind, words, level='info', who=''):
""",
     r'''
def setting_was(k, new, olds):
    """' (was OLD)' of a setting changed (1.0.357) - '' when it was not known or is the same; a secret
    is *** on both sides (or "" when there was none). Never raises."""
    try:
        if k not in olds:
            return ''
        old = olds[k]
        if k in SECRET_KEYS:
            return ' (was %s)' % ('***' if old not in (None, '') else '""')
        o = json.dumps(old, ensure_ascii=False, default=str, sort_keys=True)
        if o == json.dumps(new, ensure_ascii=False, default=str, sort_keys=True):
            return ''
        return ' (was %s)' % (o if len(o) <= 120 else o[:117] + '...')
    except Exception:                                   # noqa: BLE001
        return ''


def cli_event_spool(kind, words, level='info', who=''):
'''),
    (r"""        fcntl.flock(fd, fcntl.LOCK_EX)
        if os.fstat(fd).st_size + len(line) <= CLI_EVENTS_MOST:
""",
     r"""        fcntl.flock(fd, fcntl.LOCK_EX)
        if os.geteuid() == 0 and os.fstat(fd).st_uid == 0:
            # Made by root (the HA commands, 1.0.357): the otp account's, or the daemon could
            # never take it, nor the next command add to it.
            ids = service_ids()
            if ids:
                os.fchown(fd, ids[0], ids[1])
        if os.fstat(fd).st_size + len(line) <= CLI_EVENTS_MOST:
"""),
    (r'''
def make_backup(store, why='by hand'):
    """A copy of everything into the backups folder - and the key that opens
''',
     r'''
def make_backup(store, why='by hand', by=''):
    """A copy of everything into the backups folder - and the key that opens
'''),
    (r"""                pass
    store.add_event('backups', 'a copy of the database was made (%s): %s' % (why, out.name))
    return out
""",
     r"""                pass
    store.add_event('backups', 'a copy of the database was made (%s): %s' % (why, out.name),
                    who=by)                             # who (1.0.357)
    return out
"""),
    (r"""        saved_now = self.store.settings_saved()
        # The proxy's uses kept as rows of their own, off too (1.0.206): a 0 equal
""",
     r"""        saved_now = self.store.settings_saved()
        # Each value as it was, read before anything is written (1.0.357): the event says old and new.
        olds = {}
        for k in checked:
            try:
                dflt = FILE_CONFIG.get(k, DEFAULTS.get(k))
                if k in NODE_KEYS and many and cluster_wide:
                    olds[k] = saved_now.get(k, dflt)
                elif k in NODE_KEYS and many and node != node_name():
                    olds[k] = saved_now.get(k + '@' + node, saved_now.get(k, dflt))
                else:
                    olds[k] = CONFIG.get(k, dflt)
            except Exception:                           # noqa: BLE001
                pass
        # The proxy's uses kept as rows of their own, off too (1.0.206): a 0 equal
"""),
    (r"""            self.store.add_event('settings', 'changed: %s' % ', '.join(
                '%s%s=%s' % (k, ('@' + node) if (k in NODE_KEYS and many and not cluster_wide)
                             else '',
                         '***' if k in SECRET_KEYS else json.dumps(v, ensure_ascii=False))
                for k, v in sorted(checked.items())), who=by)
""",
     r"""            self.store.add_event('settings', 'changed: %s' % ', '.join(
                '%s%s=%s%s' % (k, ('@' + node) if (k in NODE_KEYS and many and not cluster_wide)
                               else '',
                               '***' if k in SECRET_KEYS else json.dumps(v, ensure_ascii=False),
                               setting_was(k, v, olds))
                for k, v in sorted(checked.items())), who=by)
"""),
    (r"""        before = store.counts()
        copy = make_backup(store, 'before moving, by %s' % by)
        whole = sum(before.values())
""",
     r"""        before = store.counts()
        copy = make_backup(store, 'before moving, by %s' % by, by=by)
        whole = sum(before.values())
"""),
])

edit('85_dbfiles.py', [
    (r'''
def make_dump(store, label='daily', folder=None):
    """A dump of the database in use by its own engine's program - or, where
''',
     r'''
def make_dump(store, label='daily', folder=None, by=''):
    """A dump of the database in use by its own engine's program - or, where
'''),
    (r"""        _prune(DUMP_DIR, 'o[tp][tp]-*', int(CONFIG.get('backup_keep') or 14))
    store.add_event('backups', 'made %s (%s): %s' % (
        DUMP_WORDS[kind], {'daily': 'every night', 'by-hand': 'by hand',
                           'download': 'to be downloaded'}.get(label, label), target.name))
    return target
""",
     r"""        _prune(DUMP_DIR, 'o[tp][tp]-*', int(CONFIG.get('backup_keep') or 14))
    store.add_event('backups', 'made %s (%s%s): %s' % (
        DUMP_WORDS[kind], {'daily': 'every night', 'by-hand': 'by hand',
                           'download': 'to be downloaded'}.get(label, label),
        (', by %s' % by) if by else '', target.name), who=by)     # who (1.0.357)
    return target
"""),
    (r"""                             '(the key must be the cluster\'s), or a copy made in this cluster')
    safety = make_backup(store, 'before putting %s back, by %s' % (from_name or 'a file', by))
    # The link between the databases describes the machines, not the data
""",
     r"""                             '(the key must be the cluster\'s), or a copy made in this cluster')
    safety = make_backup(store, 'before putting %s back, by %s' % (from_name or 'a file', by), by=by)
    # The link between the databases describes the machines, not the data
"""),
    (r"""        progress(0, len(tables) + 2, 'making a copy first')
        copy = make_backup(store, 'before erasing, by %s' % by)
        gone = {}
""",
     r"""        progress(0, len(tables) + 2, 'making a copy first')
        copy = make_backup(store, 'before erasing, by %s' % by, by=by)
        gone = {}
"""),
])

edit('86_mail.py', [
    (r"""
def mailq_retry(store, qids, by=''):
""",
     r'''
def mailq_which(items, most=10):
    """'ID (to), ...' of mails of the outgoing mail for the events (1.0.357): the first ten, and how
    many more."""
    said = ['%s (%s)' % (q, ', '.join(str(x) for x in (to if isinstance(to, (list, tuple)) else [to] if to else
                                                      []))[:160] or '?') for q, to in items[:most]]
    return ', '.join(said) + (' and %d more' % (len(items) - most) if len(items) > most else '')


def mailq_retry(store, qids, by=''):
'''),
    (r"""    done, skipped = [], []
    MAILQ_RETRY_WHY.clear()
""",
     r"""    done, skipped = [], []
    which = []
    MAILQ_RETRY_WHY.clear()
"""),
    (r"""            done.append(qid)
        else:
""",
     r"""            done.append(qid)
            which.append((qid, rec.get('to') or []))
        else:
"""),
    (r"""        store.add_event('mail', '%s asked for %d mail(s) of the outgoing mail to be sent again '
                        'now' % (by or 'somebody', len(done)), who=by or None)
        threading.Thread(target=lambda: [mailq_attempt(store, q) for q in done],
""",
     r"""        store.add_event('mail', '%s asked for %d mail(s) of the outgoing mail to be sent again '
                        'now: %s' % (by or 'somebody', len(done), mailq_which(which)), who=by or None)
        threading.Thread(target=lambda: [mailq_attempt(store, q) for q in done],
"""),
    (r"""    n = 0
    for qid in qids:
        n += int(store.drop_meta(MAILQ_PREFIX + qid) or 0)
        store.drop_meta(MAILB_PREFIX + qid)
    if n:
        store.add_event('mail', '%s took %d mail(s) out of the outgoing mail' % (
            by or 'somebody', n), 'warn', who=by or None)
    return n
""",
     r"""    n = 0
    which = []
    for qid in qids:
        try:
            rec = mailq_read(store, qid)[0] or {}       # which mail, for the event (1.0.357)
        except Exception:                               # noqa: BLE001
            rec = {}
        got = int(store.drop_meta(MAILQ_PREFIX + qid) or 0)
        n += got
        store.drop_meta(MAILB_PREFIX + qid)
        if got:
            which.append((qid, odict(rec).get('to') or []))
    if n:
        store.add_event('mail', '%s took %d mail(s) out of the outgoing mail: %s' % (
            by or 'somebody', n, mailq_which(which)), 'warn', who=by or None)
    return n
"""),
])

edit('87_ha.py', [
    (r"""        progress(0, 8, 'making a copy of what is here first')
        copy = make_backup(store, 'before rebuilding from the other node, by %s' % by)
        remote = ha_peer_db()
""",
     r"""        progress(0, 8, 'making a copy of what is here first')
        copy = make_backup(store, 'before rebuilding from the other node, by %s' % by, by=by)
        remote = ha_peer_db()
"""),
])

edit('87h_host.py', [
    (r"""    store.set_meta('host:osup:cleared', json.dumps(cl))

""",
     r"""    store.set_meta('host:osup:cleared', json.dumps(cl))
    store.add_event('settings', '%s cleared the window of the updates of the system' % by, who=by)   # 1.0.357

"""),
    (r"""                       json.dumps({'id': secrets.token_hex(6), 'by': by, 'at': time.time()}))
    return nodes
""",
     r"""                       json.dumps({'id': secrets.token_hex(6), 'by': by, 'at': time.time()}))
    # The pages, the command line and the schedule alike (1.0.357).
    store.add_event('settings', '%s asked %s to look for updates of the system' % (by, ', '.join(nodes)),
                    who=by)
    return nodes
"""),
])

edit('87q_ask.py', [
    (r"""        store.set_meta('ask:got:%s:%s' % (kind, node_name()), json.dumps(got, default=str))
    threading.Thread(target=go, name='otp-ask-' + kind, daemon=True).start()

""",
     r'''        store.set_meta('ask:got:%s:%s' % (kind, node_name()), json.dumps(got, default=str))
        node_ask_told(store, kind, want, got)
    threading.Thread(target=go, name='otp-ask-' + kind, daemon=True).start()


# The tests whose route writes nothing itself (1.0.357): each node's answer in the events, under who
# asked it - Proxy, the database's encryption, SNMP, the arbiter, the clocks were tried unseen.
NODE_ASK_TOLD = {'proxy': 'the proxy', 'dbtls_probe': 'encryption to the database server',
                 'split_arbiter': 'the arbiter of the split', 'clock_try': 'the reference clocks',
                 'snmp': 'SNMPv3'}


def node_ask_told(store, kind, want, got):
    """"X tested ... on NODE: it worked / it did not work: why" (1.0.357) - never raises."""
    what = NODE_ASK_TOLD.get(kind)
    if not what:
        return
    try:
        args = odict(want.get('args'))
        by = str(want.get('by') or args.get('by') or '')
        if kind == 'snmp':
            what = 'a test trap of SNMPv3' if args.get('what') == 'trap' else 'its own SNMPv3 agent'
        elif kind == 'proxy':
            what = 'the proxy with %s' % (got.get('url') or args.get('url') or 'its own address')
        elif kind == 'dbtls_probe' and args.get('mode'):
            what = 'encryption to the database server (%s)' % args.get('mode')
        why = got.get('error') or got.get('said') or next(
            (x.get('said') for x in got.get('steps') or [] if isinstance(x, dict) and x.get('ok') is False), '')
        said = 'it worked' if got.get('ok') else 'it did not work' + (
            ': %s' % scrub_secret(str(why))[:200] if why else '')
        store.add_event('settings', '%s tested %s on %s: %s' % (by or 'somebody', what, node_name(), said),
                        'info' if got.get('ok') else 'warn', who=by)
    except Exception as e:                              # noqa: BLE001
        log('the test of %s could not be written down: %s' % (kind, e), 'warn')

'''),
])

edit('87x_trial.py', [
    (r'''
def net_go_back(daemon, job, why):
    """The old network asked for, on this node - the same job the other way."""
''',
     r'''
def net_go_back(daemon, job, why, by=''):
    """The old network asked for, on this node - the same job the other way."""
'''),
    (r"""    store.add_event('settings', '%s went back to the network it had before (%s): %s'
                    % (me, odict(back.get('ipv4')).get('addr') or '?', why), 'warn')

""",
     r"""    store.add_event('settings', '%s went back to the network it had before (%s): %s'
                    % (me, odict(back.get('ipv4')).get('addr') or '?', why), 'warn', who=by)   # who (1.0.357)

"""),
    (r"""    if back.get('id') == job.get('id'):
        net_go_back(daemon, job, 'put back by %s' % back.get('by'))
        return
""",
     r"""    if back.get('id') == job.get('id'):
        net_go_back(daemon, job, 'put back by %s' % back.get('by'), by=str(back.get('by') or ''))
        return
"""),
    (r"""        return 'kept'
    fw_put_back(store, trial, 'put back by %s' % by)
    return 'what was there before comes back - each node puts it in within a few seconds'
""",
     r"""        return 'kept'
    fw_put_back(store, trial, 'put back by %s' % by, by=by)
    return 'what was there before comes back - each node puts it in within a few seconds'
"""),
    (r"""
def fw_put_back(store, trial, why):
    was = trial.get('was') or {}
""",
     r"""
def fw_put_back(store, trial, why, by=''):
    was = trial.get('was') or {}
"""),
    (r"""                    '%s: %s' % (time.strftime('%H:%M', time.localtime(trial.get('at') or 0)),
                                why), 'warn')
    log('the firewall went back: %s' % why, 'warn')
""",
     r"""                    '%s: %s' % (time.strftime('%H:%M', time.localtime(trial.get('at') or 0)),
                                why), 'warn', who=by)               # who (1.0.357)
    log('the firewall went back: %s' % why, 'warn')
"""),
])

edit('89_rename.py', [
    (r"""        write_file_settings(changes)
    return 0
""",
     r"""        write_file_settings(changes)
        # In the events (1.0.357): the names only - never the password.
        cli_note('settings', '%s moved the database from the names of opt to those of otp: %s' % (
            cli_who(), ', '.join('%s=%s' % (k, changes[k]) for k in sorted(changes)
                                 if k not in SECRET_KEYS)), 'warn')
    return 0
"""),
])

edit('90a_alerts_api.py', [
    (r"""            subject, page, _ = report_build(h.reader, since, until, report_lang())
            return {'subject': subject, 'html': page}
""",
     r"""            subject, page, _ = report_build(h.reader, since, until, report_lang())
            # What the report shows, looked at (1.0.357).
            h.store.add_event('settings', '%s looked at the report (%s, %s - %s)' % (
                s['name'], 'so far' if str(b.get('period') or 'last') == 'now' else 'the last period',
                time.strftime('%Y-%m-%d %H:%M', time.localtime(since)),
                time.strftime('%Y-%m-%d %H:%M', time.localtime(until))), who=s['name'])
            return {'subject': subject, 'html': page}
"""),
    (r"""            subject, page, _t, _n = dirrep_build(h.reader, report_lang())
            return {'subject': subject, 'html': page}
""",
     r"""            subject, page, _t, _n = dirrep_build(h.reader, report_lang())
            h.store.add_event('settings', '%s looked at the directory report' % s['name'],
                              who=s['name'])           # 1.0.357
            return {'subject': subject, 'html': page}
"""),
    (r"""            st = _alert_state(h.store)
            st['log'] = []
            h.store.set_meta('alerts:state', json.dumps(st))
            return alerts_view(h.store)
""",
     r"""            st = _alert_state(h.store)
            n = len(st.get('log') or [])
            st['log'] = []
            h.store.set_meta('alerts:state', json.dumps(st))
            # What was sent forgotten, in the events (1.0.357).
            h.store.add_event('settings', '%s cleared the list of alerts sent (%d line(s))' % (s['name'], n),
                              'warn', who=s['name'])
            return alerts_view(h.store)
"""),
    (r"""        if act == 'dns_check':
            return acme_dns_check(h.store)
        if act == 'put_back':
""",
     r"""        if act == 'dns_check':
            got = acme_dns_check(h.store)
            rows = [r for r in odict(got).get('rows') or [] if isinstance(r, dict) and r.get('check')]
            h.store.add_event('settings', '%s tested the DNS records of ACME: %d of %d there' % (
                s['name'], sum(1 for r in rows if r.get('ok')), len(rows)), who=s['name'])   # 1.0.357
            return got
        if act == 'put_back':
"""),
    (r"""        if act == 'probe':
            return acme_probe(h.store, str(b.get('target') or ''))
        if act == 'name':
""",
     r"""        if act == 'probe':
            got = acme_probe(h.store, str(b.get('target') or ''))
            h.store.add_event('settings', '%s tested whether the CA reaches %s: %s' % (
                s['name'], odict(got).get('url') or odict(got).get('name') or '?',
                'it does' if odict(got).get('ok') else 'it does not%s' % (
                    (': %s' % str(odict(got).get('said') or odict(got).get('error'))[:200])
                    if odict(got).get('said') or odict(got).get('error') else '')),
                'info' if odict(got).get('ok') else 'warn', who=s['name'])     # 1.0.357
            return got
        if act == 'name':
"""),
])

edit('90b_rbackup_api.py', [
    (r"""                lines, fps = ssh_keyscan(t['host'], t['port'])
                return {'hostkey_needed': True, 'hostkey': lines, 'fingerprints': fps,
""",
     r"""                lines, fps = ssh_keyscan(t['host'], t['port'])
                h.store.add_event('settings', '%s tried the backup destination %s: its host key is not '
                                  'trusted yet (%s)' % (by, t['name'], ', '.join(fps[:3]) if isinstance(fps, list)
                                                        else fps), who=by)            # 1.0.357
                return {'hostkey_needed': True, 'hostkey': lines, 'fingerprints': fps,
"""),
    (r"""            lines, fps = ssh_keyscan(t['host'], t['port'])
            return {'hostkey': lines, 'fingerprints': fps}
""",
     r"""            lines, fps = ssh_keyscan(t['host'], t['port'])
            h.store.add_event('settings', '%s looked at the host keys of %s:%s (%s)' % (
                by, t['host'], t['port'], ', '.join(fps[:3]) if isinstance(fps, list) else fps), who=by)   # 1.0.357
            return {'hostkey': lines, 'fingerprints': fps}
"""),
    (r"""        if act == 'list':
            return {'files': rb_remote_list(h.store, b.get('id'))}
        if act == 'delete_file':
""",
     r"""        if act == 'list':
            files = rb_remote_list(h.store, b.get('id'))
            h.store.add_event('backups', '%s listed the backups at %s (%d)' % (
                by, (rb_target(h.store, str(b.get('id') or '')) or {}).get('name') or b.get('id'),
                len(files or [])), who=by)                      # 1.0.357
            return {'files': files}
        if act == 'delete_file':
"""),
])

edit('90c_certlogin_api.py', [
    (r"""        h.store.add_event('sign-ins', '%s (a certificate) from %s was refused: %s%s' % (
            upn, h.client_ip(), said.get('said') or '?', tail), 'warn')
        raise ApiError(401, 'the directory does not let %s in: %s' % (upn, said.get('said') or '?'),
""",
     r"""        h.store.add_event('sign-ins', '%s (a certificate) from %s was refused: %s%s' % (
            upn, h.client_ip(), said.get('said') or '?', tail), 'warn', who=upn)     # who (1.0.357)
        raise ApiError(401, 'the directory does not let %s in: %s' % (upn, said.get('said') or '?'),
"""),
    (r"""        h.store.add_event('sign-ins', '%s (a certificate) from %s: none of the groups given a role '
                          'here holds them%s' % (upn, h.client_ip(), tail), 'warn')
        raise ApiError(401, '%s is known, and none of the groups given a role here holds it' % upn,
""",
     r"""        h.store.add_event('sign-ins', '%s (a certificate) from %s: none of the groups given a role '
                          'here holds them%s' % (upn, h.client_ip(), tail), 'warn', who=upn)    # 1.0.357
        raise ApiError(401, '%s is known, and none of the groups given a role here holds it' % upn,
"""),
    (r"""        # "Try my certificate": who it would sign in, and as what - nothing opened.
        h.me()
        try:
""",
     r"""        # "Try my certificate": who it would sign in, and as what - nothing opened.
        s = h.me()
        # Tried, and what it said, in the events (1.0.357).

        def told(words, ok=False):
            h.store.add_event('sign-ins', '%s tested a certificate: %s' % (s['name'], words),
                              'info' if ok else 'warn', who=s['name'])
        try:
"""),
    (r"""        except CertError as e:
            return {'ok': False, 'said': str(e)}
""",
     r"""        except CertError as e:
            told('not taken - %s' % e)
            return {'ok': False, 'said': str(e)}
"""),
    (r"""        if not said.get('ok'):
            return {'ok': False, 'upn': upn, 'said': said.get('said') or '?'}
        return {'ok': bool(said.get('role')), 'upn': upn, 'name': said.get('name'),
""",
     r"""        if not said.get('ok'):
            told('%s, refused by the directory - %s' % (upn, said.get('said') or '?'))
            return {'ok': False, 'upn': upn, 'said': said.get('said') or '?'}
        told('%s (serial %s) would sign in as %s' % (upn, f['serial'], said.get('role'))
             if said.get('role') else '%s (serial %s): none of the groups given a role here holds it'
             % (upn, f['serial']), bool(said.get('role')))
        return {'ok': bool(said.get('role')), 'upn': upn, 'name': said.get('name'),
"""),
    (r"""        # of the SAN - as AD CS writes them, and certreq's and openssl's words for them.
        return cert_request_values(h, str(b.get('name') or ''))
    if act == 'ca_add':
""",
     r"""        # of the SAN - as AD CS writes them, and certreq's and openssl's words for them.
        got = cert_request_values(h, str(b.get('name') or ''))
        # The account's UPN and SID read from the directory, looked at (1.0.357).
        h.store.add_event('directories', '%s looked up the values of a certificate request for %s in %s '
                          '(UPN %s, SID %s)' % (s['name'], got['name'], got['directory'], got['upn'] or '-',
                                                got['sid'] or '-'), who=s['name'])
        return got
    if act == 'ca_add':
"""),
])

edit('90d_dbagent.py', [
    (r"""        if act == 'look':
            if not db_agent_on() and db_local_on():
""",
     r"""        if act == 'look':
            h.store.add_event('settings', '%s looked at the database server now' % by, who=by)   # 1.0.357
            if not db_agent_on() and db_local_on():
"""),
])

edit('90g_kerberos_api.py', [
    (r"""        h.store.add_event('sign-ins', 'a Kerberos ticket of %s from %s was used already' % (
            principal, h.client_ip()), 'warn')
        raise ApiError(401, 'this ticket was used already (a replay?)', extra={'code': 'kerberos'})
""",
     r"""        h.store.add_event('sign-ins', 'a Kerberos ticket of %s from %s was used already' % (
            principal, h.client_ip()), 'warn', who=principal)      # who (1.0.357)
        raise ApiError(401, 'this ticket was used already (a replay?)', extra={'code': 'kerberos'})
"""),
    (r"""                          'this server - it signs in with its password' % (principal, h.client_ip(), user),
                          'warn')
        raise ApiError(401, '%s is an account of this server with a password of its own - Kerberos '
""",
     r"""                          'this server - it signs in with its password' % (principal, h.client_ip(), user),
                          'warn', who=principal)
        raise ApiError(401, '%s is an account of this server with a password of its own - Kerberos '
"""),
    (r"""        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: %s' % (
            principal, h.client_ip(), said.get('said') or '?'), 'warn')
        raise ApiError(401, 'the directory does not let %s in: %s' % (user, said.get('said') or '?'),
""",
     r"""        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: %s' % (
            principal, h.client_ip(), said.get('said') or '?'), 'warn', who=principal)
        raise ApiError(401, 'the directory does not let %s in: %s' % (user, said.get('said') or '?'),
"""),
    (r"""        h.store.add_event('sign-ins', '%s (Kerberos) from %s: none of the groups given a role here '
                          'holds them' % (principal, h.client_ip()), 'warn')
        raise ApiError(401, '%s is known, and none of the groups given a role here holds it' % principal,
""",
     r"""        h.store.add_event('sign-ins', '%s (Kerberos) from %s: none of the groups given a role here '
                          'holds them' % (principal, h.client_ip()), 'warn', who=principal)
        raise ApiError(401, '%s is known, and none of the groups given a role here holds it' % principal,
"""),
    (r"""        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: the account is switched off'
                          % (principal, h.client_ip()), 'warn')
        raise ApiError(401, 'the account %s is switched off here' % user, extra={'code': 'kerberos'})
""",
     r"""        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: the account is switched off'
                          % (principal, h.client_ip()), 'warn', who=principal)
        raise ApiError(401, 'the account %s is switched off here' % user, extra={'code': 'kerberos'})
"""),
    (r"""        # NetBIOS name is not the first part of the DNS one (MERIT_NT for merit.cz).
        h.me('fulladmin')
        ad = h.d.dirs.get(str(CONFIG.get('admin_directory') or '').lower())
""",
     r"""        # NetBIOS name is not the first part of the DNS one (MERIT_NT for merit.cz).
        s = h.me('fulladmin')
        ad = h.d.dirs.get(str(CONFIG.get('admin_directory') or '').lower())
"""),
    (r"""        except LdapError as e:
            return {'ok': False, 'directory': ad.name, 'said': 'the directory did not say: %s' % str(e)[:200]}
        return {'ok': True, 'directory': ad.name, 'netbios': dn.get('netbios') or '', 'dns': dn.get('dns') or '',
""",
     r"""        except LdapError as e:
            h.store.add_event('directories', '%s asked %s for the names of the domain and the holders of '
                              'the SPNs: %s' % (s['name'], ad.name, str(e)[:200]), 'warn', who=s['name'])
            return {'ok': False, 'directory': ad.name, 'said': 'the directory did not say: %s' % str(e)[:200]}
        # Read from the directory, in the events (1.0.357).
        h.store.add_event('directories', '%s asked %s for the names of the domain and the holders of '
                          'the SPNs (%s)' % (s['name'], ad.name, ', '.join('HTTP/' + n for n in names[:5]) or
                                             'none'), who=s['name'])
        return {'ok': True, 'directory': ad.name, 'netbios': dn.get('netbios') or '', 'dns': dn.get('dns') or '',
"""),
    (r"""        # "Try my browser's ticket": who it would sign in, and as what - nothing opened.
        h.me()
        try:
""",
     r"""        # "Try my browser's ticket": who it would sign in, and as what - nothing opened.
        s = h.me()
        # Tried, and what it said, in the events (1.0.357).

        def told(words, ok=False):
            h.store.add_event('sign-ins', '%s tested a Kerberos ticket: %s' % (s['name'], words),
                              'info' if ok else 'warn', who=s['name'])
        try:
"""),
    (r"""        except KrbError as e:
            return {'ok': False, 'said': str(e)}
        if said is None:
            return {'ok': False, 'said': 'no directory is set for administrators'}
""",
     r"""        except KrbError as e:
            told('not taken - %s' % e)
            return {'ok': False, 'said': str(e)}
        if said is None:
            told('no directory is set for administrators')
            return {'ok': False, 'said': 'no directory is set for administrators'}
"""),
    (r"""        if acc and acc.get('source') != 'directory':
            return {'ok': False, 'principal': principal,
""",
     r"""        if acc and acc.get('source') != 'directory':
            told('%s - %s is an account of this server' % (principal, user))
            return {'ok': False, 'principal': principal,
"""),
    (r"""        if not said.get('ok'):
            return {'ok': False, 'principal': principal, 'said': said.get('said') or '?'}
        return {'ok': bool(said.get('role')), 'principal': principal, 'name': user,
""",
     r"""        if not said.get('ok'):
            told('%s, refused by the directory - %s' % (principal, said.get('said') or '?'))
            return {'ok': False, 'principal': principal, 'said': said.get('said') or '?'}
        told('%s would sign in as %s' % (principal, said.get('role')) if said.get('role') else
             '%s: none of the groups given a role here holds it' % principal, bool(said.get('role')))
        return {'ok': bool(said.get('role')), 'principal': principal, 'name': user,
"""),
])

edit('90h_host_api.py', [
    (r"""                h.store.set_meta('host:osup:seen', str(plan['id']))
            return osup_view(h.store)
""",
     r"""                h.store.set_meta('host:osup:seen', str(plan['id']))
                h.store.add_event('settings', '%s hid the result of the last update of the system'
                                  % s['name'], who=s['name'])          # 1.0.357
            return osup_view(h.store)
"""),
])

edit('90k_osroots.py', [
    (r"""            got = osr_check(h.store, b.get('text'))
            return {'certs': [{k: f[k] for k in ('fp', 'cn', 'subject', 'issuer', 'not_before', 'not_after',
""",
     r"""            got = osr_check(h.store, b.get('text'))
            h.store.add_event('settings', '%s checked %d certificate(s) to put among the system\'s trusted '
                              'roots: %s' % (s['name'], len(got), ', '.join(str(f.get('cn') or f.get('fp'))[:60]
                                                                            for f in got[:5]) or 'none'),
                              who=s['name'])                    # 1.0.357
            return {'certs': [{k: f[k] for k in ('fp', 'cn', 'subject', 'issuer', 'not_before', 'not_after',
"""),
])

edit('90m_mfa.py', [
    (r'''
def _mfa_wrong(h, s, key, words):
    """A wrong second-step code (1.0.252): counted on the address and the name as before, and on
''',
     r'''
def _mfa_wrong(h, s, key, words, told=False):
    """A wrong second-step code (1.0.252): counted on the address and the name as before, and on
'''),
    (r"""        raise ApiError(401, 'too many wrong codes - sign in again')
    raise ApiError(400, words)
""",
     r"""        raise ApiError(401, 'too many wrong codes - sign in again')
    if not told:
        # Each wrong one in the events (1.0.357), not only the fifth; a refused passkey is told there.
        h.store.add_event('sign-ins', '%s: a wrong code of the second step from %s (%d of %d) - %s' % (
            s['name'], h.client_ip(), n, MFA_WRONG_MOST, words), 'warn', who=s['name'])
    raise ApiError(400, words)
"""),
    (r"""        s['name'], kind, dest_masked(kind, dest), said))
    # Where they stand now (1.0.259): this one counted, its time the gap's start.
""",
     r"""        s['name'], kind, dest_masked(kind, dest), said))
    # In the events too (1.0.357): where a code went, never the code.
    h.store.add_event('sign-ins', '%s: a code of the second step was sent by %s to %s%s' % (
        s['name'], 'mail' if kind == 'mail' else 'SMS', dest_masked(kind, dest),
        ' (setting it up)' if field == 'mfa_new' else ''), who=s['name'])
    # Where they stand now (1.0.259): this one counted, its time the gap's start.
"""),
    (r"""                                      'bad', who=name)
                    _mfa_wrong(h, s, key, str(e))
                except (ValueError, TypeError, KeyError) as e:
""",
     r"""                                      'bad', who=name)
                    _mfa_wrong(h, s, key, str(e), told=True)
                except (ValueError, TypeError, KeyError) as e:
"""),
    (r"""                                      'warn', who=name)
                    _mfa_wrong(h, s, key, str(e))
                def counted(r):
""",
     r"""                                      'warn', who=name)
                    _mfa_wrong(h, s, key, str(e), told=True)
                def counted(r):
"""),
])

edit('90n_net_api.py', [
    (r"""            got = net_check(h.store, node, b.get('want') or {})
            return {'plan': got['plan'], 'want': got}
""",
     r"""            got = net_check(h.store, node, b.get('want') or {})
            h.store.add_event('settings', '%s checked a change of the network of %s - nothing changed yet'
                              % (s['name'], node), who=s['name'])      # 1.0.357
            return {'plan': got['plan'], 'want': got}
"""),
    (r"""            h.store.set_meta('net:seen:' + node, str(job.get('id')))
            return net_view(h.store)
""",
     r"""            h.store.set_meta('net:seen:' + node, str(job.get('id')))
            h.store.add_event('settings', '%s hid the result of the last change of the network of %s'
                              % (s['name'], node), who=s['name'])      # 1.0.357
            return net_view(h.store)
"""),
    (r"""            h.store.set_meta('power:seen', str(plan['id']))
        return power_view(h.store)
""",
     r"""            h.store.set_meta('power:seen', str(plan['id']))
            h.store.add_event('settings', '%s hid the result of the last restart or power-off'
                              % s['name'], who=s['name'])              # 1.0.357
        return power_view(h.store)
"""),
])

edit('90p_metrics.py', [
    (r"""    if act == 'preview':
        return {'text': metrics_text(h.d)}
""",
     r"""    if act == 'preview':
        h.store.add_event('settings', '%s looked at what Prometheus reads (/metrics)' % s['name'],
                          who=s['name'])                        # 1.0.357
        return {'text': metrics_text(h.d)}
"""),
])

edit('90u_osusers.py', [
    (r"""    KEEP_WORK['busy'] = True

    def go():
        try:
""",
     r"""    KEEP_WORK['busy'] = True

    # Who asked for it (1.0.357): root on the command line, or otp itself after a restore or a join.
    by = str(odict(json_obj(pending)).get('by') or '') if pending else ''
    by = 'otp (%s)' % by if by in ('restore', 'join') else by

    def go():
        try:
"""),
    (r"""                        store.add_event('settings', 'what the backup kept of %s\'s machine could not '
                                        'be put back (%d tries): %s - otp --machine-kept putback '
                                        'tries again' % (me, PUTBACK_TRIES, str(e)[:300]), 'bad')
                        got = None
                    if got is not None:
                        store.add_event('settings', 'put back on %s what the backup kept of the machine: %s'
                                        % (me, got.get('said') or 'nothing missing'),
                                        'bad' if 'not put back:' in str(got.get('said') or '') else 'warn')
                        log('the machine\'s own put back: %s' % (got.get('said') or 'nothing missing'))
                    if got is None or 'not put back:' in str(got.get('said') or ''):
""",
     r"""                        store.add_event('settings', 'what the backup kept of %s\'s machine could not '
                                        'be put back (%d tries): %s - otp --machine-kept putback '
                                        'tries again' % (me, PUTBACK_TRIES, str(e)[:300]), 'bad', who=by)
                        got = None
                    if got is not None:
                        store.add_event('settings', 'put back on %s what the backup kept of the machine: %s'
                                        % (me, got.get('said') or 'nothing missing'),
                                        'bad' if 'not put back:' in str(got.get('said') or '') else 'warn',
                                        who=by)
                        log('the machine\'s own put back: %s' % (got.get('said') or 'nothing missing'))
                    if got is None or 'not put back:' in str(got.get('said') or ''):
"""),
])

edit('90v_preview.py', [
    (r"""        rules = preview_rules(str(b.get('role') or ''), b.get('may'), b.get('scope'))
        return {'pv': preview_sign(rules), 'account': PREVIEW_ACCOUNTS[rules['r']],
                'ttl': PREVIEW_TTL_S}
""",
     r"""        rules = preview_rules(str(b.get('role') or ''), b.get('may'), b.get('scope'))
        signed = preview_sign(rules)
        # Who opened it, as which role (1.0.357): the switches off and the domains with it.
        off = sorted(k for k, v in rules['m'].items() if not v)
        h.store.add_event('settings', '%s opened the practice copy of the pages as %s (%s)%s%s' % (
            s['name'], {'tokenadmin': 'a token administrator', 'readonly': 'a read-only account'}.get(
                rules['r'], rules['r']), PREVIEW_ACCOUNTS[rules['r']],
            ' - off: %s' % ', '.join(off[:20]) + (' and %d more' % (len(off) - 20) if len(off) > 20 else '')
            if off else '', ' - domains: %s' % ', '.join(rules['s'][:10]) if rules['s'] else ''), who=s['name'])
        return {'pv': signed, 'account': PREVIEW_ACCOUNTS[rules['r']],
                'ttl': PREVIEW_TTL_S}
"""),
    (r"""        PreviewCopy.restart()
        return {'message': 'the practice copy starts again from the beginning'}
""",
     r"""        PreviewCopy.restart()
        h.store.add_event('settings', '%s started the practice copy of the pages again from the beginning'
                          % s['name'], who=s['name'])          # 1.0.357
        return {'message': 'the practice copy starts again from the beginning'}
"""),
])

edit('95_cli.py', [
    (r'''
def backup_as_service(db, why):
    """make_backup by the otp account, never by root (1.0.249): the folder of the copies is the
''',
     r'''
def backup_as_service(db, why, by=''):
    """make_backup by the otp account, never by root (1.0.249): the folder of the copies is the
'''),
    (r"""    if os.geteuid() != 0 or (st.st_uid == 0 and not st.st_mode & 0o022):
        return make_backup(Storage(db), why)        # nobody but root can change the folder

""",
     r"""    if os.geteuid() != 0 or (st.st_uid == 0 and not st.st_mode & 0o022):
        st0 = Storage(db)
        st0.on_event = cli_event_spool              # to the SIEM too (1.0.357)
        return make_backup(st0, why, by=by)         # nobody but root can change the folder

"""),
    (r"""        os.setuid(st.st_uid)
        return {'path': str(make_backup(Storage(open_db()), why))}
    got = console_in_child(go, 1800)
""",
     r"""        os.setuid(st.st_uid)
        st1 = Storage(open_db())
        st1.on_event = cli_event_spool              # to the SIEM too (1.0.357)
        return {'path': str(make_backup(st1, why, by=by))}
    got = console_in_child(go, 1800)
"""),
    (r"""                      'from %s' % ', '.join(cidrs) if cidrs else 'nginx trusts no proxy'))
    return True
""",
     r"""                      'from %s' % ', '.join(cidrs) if cidrs else 'nginx trusts no proxy'))
    cli_note('settings', '%s set the load balancers nginx of %s trusts on the command line: %s' % (
        cli_who(), node_name(), ', '.join(cidrs) or 'none'), 'warn')           # 1.0.357
    return True
"""),
    (r"""        try:
            got = ha_join(data, name, even_if_data=args.discard_local)
        except ValueError as e:
""",
     r"""        try:
            got = ha_join(data, name, even_if_data=args.discard_local, by=cli_who())
        except ValueError as e:
"""),
    (r"""        chown_to_service(CONFIG_FILE, 0o640)
        print(pal.ok_line('the database: %s (%s record(s) in it)' % (got['where'], got['rows'])))
""",
     r"""        chown_to_service(CONFIG_FILE, 0o640)
        # In the cluster's database, where this node now is (1.0.357).
        cli_note('settings', '%s joined the cluster of %s on the command line as %s; it starts again on %s'
                 % (cli_who(), peer.get('name') or '?', name or node_name(), got['where']), 'warn')
        print(pal.ok_line('the database: %s (%s record(s) in it)' % (got['where'], got['rows'])))
"""),
    (r"""    store = Storage(open_db())
    load_config(saved=dbguard_settings(store.settings_saved(), store))
""",
     r"""    store = Storage(open_db())
    store.on_event = cli_event_spool        # its events to the SIEM too, as cli_store's (1.0.357)
    load_config(saved=dbguard_settings(store.settings_saved(), store))
"""),
    (r"""    say('every row of %s is here: %d' % (peer.get('name') or 'the other node', got['rows']))
    say('both directions replicate: this node -> %s and %s -> this node'
""",
     r"""    say('every row of %s is here: %d' % (peer.get('name') or 'the other node', got['rows']))
    cli_note('settings', '%s joined %s on the command line as %s, each with its PostgreSQL, replicating '
             'both ways (%d row(s) came over)' % (cli_who(), peer.get('name') or 'the other node', node,
                                                  got['rows']), 'warn')        # 1.0.357
    say('both directions replicate: this node -> %s and %s -> this node'
"""),
    (r"""            kept = backup_as_service(local, 'before this node was rebuilt from the other, '
                                     'on the command line')
            print(pal.ok_line('a copy of what was here: %s' % kept))
""",
     r"""            kept = backup_as_service(local, 'before this node was rebuilt from the other, '
                                     'on the command line', by=cli_who())
            print(pal.ok_line('a copy of what was here: %s' % kept))
"""),
    (r"""    print(pal.ok_line('rebuilt from %s: %d row(s)' % (CONFIG.get('ha_peer'), got['rows'])))
    return 0
""",
     r"""    print(pal.ok_line('rebuilt from %s: %d row(s)' % (CONFIG.get('ha_peer'), got['rows'])))
    cli_note('ha', '%s rebuilt %s from the other node (%s) on the command line: %d row(s)' % (
        cli_who(), node_name(), CONFIG.get('ha_peer'), got['rows']), 'warn')     # 1.0.357
    return 0
"""),
    (r"""        raise SystemExit('otp: %s' % e)
    load_config(saved=dbguard_settings(store.settings_saved(), store))
""",
     r"""        raise SystemExit('otp: %s' % e)
    store.on_event = cli_event_spool        # to the SIEM too (1.0.357)
    load_config(saved=dbguard_settings(store.settings_saved(), store))
"""),
    (r"""            store.set_meta('host:putback:' + node_name(), json.dumps({'at': time.time(), 'by': cli_who()}))
            print('asked - the service puts it back within a minute (Events say what)')
""",
     r"""            store.set_meta('host:putback:' + node_name(), json.dumps({'at': time.time(), 'by': cli_who()}))
            store.add_event('settings', '%s asked %s to put back what the backup kept of the machine'
                            % (cli_who(), node_name()), 'warn', who=cli_who())      # 1.0.357
            print('asked - the service puts it back within a minute (Events say what)')
"""),
    (r"""        ok, said = tk.confirm(args.confirm[0], args.confirm[1], 'cli')
        print((pal.ok_line if ok else pal.bad_line)(said))
""",
     r"""        ok, said = tk.confirm(args.confirm[0], args.confirm[1], 'cli')
        store.add_event('tokens', '%s confirmed the new token of %s with a code: %s' % (
            who, norm_name(args.confirm[0]), said), 'info' if ok else 'warn', who=who)   # 1.0.357
        print((pal.ok_line if ok else pal.bad_line)(said))
"""),
    (r"""        ok, said, facts = tk.check(args.verify[0], args.verify[1], how='cli', dry=True)
        if args.json:
""",
     r"""        ok, said, facts = tk.check(args.verify[0], args.verify[1], how='cli', dry=True)
        store.add_event('tokens', '%s tested a code of the token of %s (not used up): %s' % (
            who, norm_name(args.verify[0]), said), 'info' if ok else 'warn', who=who)   # 1.0.357
        if args.json:
"""),
    (r"""                      % (server, port, user)))
        try:
""",
     r"""                      % (server, port, user)))

        def told(said, ok=False):
            # The test and its answer in the events (1.0.357) - never the code nor the secret.
            store.add_event('radius', '%s tested RADIUS at %s:%d as %s: %s' % (who, server, port, user, said),
                            'info' if ok else 'warn', who=who)
        try:
"""),
    (r"""        except RadiusError as e:
            print(pal.bad_line(str(e)))
""",
     r"""        except RadiusError as e:
            told(str(e))
            print(pal.bad_line(str(e)))
"""),
    (r"""            if not answer:
                print(pal.dim('  no code typed - stopped'))
""",
     r"""            if not answer:
                told('%s, then no code typed - stopped' % CODE_WORDS.get(got, got))
                print(pal.dim('  no code typed - stopped'))
"""),
    (r"""            except RadiusError as e:
                print(pal.bad_line(str(e)))
""",
     r"""            except RadiusError as e:
                told('the second window: %s' % e)
                print(pal.bad_line(str(e)))
"""),
    (r"""                    print('    %s = %s' % (k, v))
        row = store.db.row('SELECT id FROM radius_log ORDER BY id DESC LIMIT 1')
""",
     r"""                    print('    %s = %s' % (k, v))
        told('%s%s' % (CODE_WORDS.get(got, got), (' after %d window(s) of a code' % rounds) if rounds else ''),
             got == ACCESS_ACCEPT)
        row = store.db.row('SELECT id FROM radius_log ORDER BY id DESC LIMIT 1')
"""),
    (r"""                            'locked, on the command line', 'warn', who=who)
        return 0
""",
     r"""                            'locked, on the command line', 'warn', who=who)
        else:
            store.add_event('settings', 'the configuration was exported without the secrets, on the '
                            'command line (%s)' % ('to the screen' if args.export_config == '-' else
                                                   args.export_config), who=who)    # 1.0.357
        return 0
"""),
    (r"""    if args.backup:
        got = make_backup(store, 'on the command line')
        if args.json:                   # --json kept (1.0.207)
""",
     r"""    if args.backup:
        got = make_backup(store, 'on the command line', by=who)
        if args.json:                   # --json kept (1.0.207)
"""),
    (r"""    if args.tidy:
        print(pal.ok_line('tidied: %s' % store.tidy()))
        return 0
""",
     r"""    if args.tidy:
        said = store.tidy()
        store.add_event('settings', '%s tidied the database: %s' % (who, said), who=who)   # 1.0.357
        print(pal.ok_line('tidied: %s' % said))
        return 0
"""),
    (r'''    - a copy of a big database is minutes of Python."""
    load_config(saved=None)
''',
     r'''    - a copy of a big database is minutes of Python."""
    if os.environ.get('OTP_DUMP_CHILD') != '1':
        # Typed by somebody, not asked by otp for a copy of its own (1.0.357): every table, the
        # sealed secrets too - in the events before it is written.
        cli_note('backups', '%s wrote a copy of every table of the database to the standard output '
                 '(otp --dump-copy)' % cli_who(), 'warn')
    load_config(saved=None)
'''),
    (r"""            return got.returncode
        print(pal.ok_line('the report is in %s (%d kB)' % (out, os.path.getsize(out) >> 10)))
""",
     r"""            return got.returncode
        cli_note('settings', '%s took the SELinux report of %s on the command line: %s'
                 % (cli_who(), node_name(), out))      # a view of the audit log (1.0.357)
        print(pal.ok_line('the report is in %s (%d kB)' % (out, os.path.getsize(out) >> 10)))
"""),
    (r"""        got = _selinux_helper(['--selinux-do', step] + (['--json'] if args.json else []), want)
    sys.stdout.write(got.stdout)
""",
     r"""        got = _selinux_helper(['--selinux-do', step] + (['--json'] if args.json else []), want)
        cli_note('settings', '%s on the command line: SELinux on %s - %s: %s' % (
            cli_who(), node_name(), {'prepare': 'made ready, permissive', 'apply': 'otp\'s module put in',
                                     'enforce': 'enforcing', 'permissive': 'permissive again'}[step],
            'done' if got.returncode == 0 else 'it failed (exit code %d)' % got.returncode),
            'warn' if got.returncode == 0 else 'bad')   # 1.0.357
    sys.stdout.write(got.stdout)
"""),
    (r"""    if args.selinux_rules:
        if args.json:
""",
     r"""    if args.selinux_rules:
        cli_note('settings', '%s looked at the rules of otp\'s local SELinux module on %s (%d)'
                 % (cli_who(), node_name(), len(rules)))          # 1.0.357
        if args.json:
"""),
    (r"""    got = _selinux_helper(['--selinux-do', do] + (['--json'] if args.json else []), json.dumps(base))
    sys.stdout.write(got.stdout)
""",
     r"""    got = _selinux_helper(['--selinux-do', do] + (['--json'] if args.json else []), json.dumps(base))
    cli_note('settings', '%s on the command line: SELinux on %s - %s: %s' % (
        cli_who(), node_name(), words if do == 'rule_drop' else '%s (%s)' % (words, ', '.join(base.get('ids') or [])[:300]),
        'done' if got.returncode == 0 else 'it failed (exit code %d)' % got.returncode),
        'warn' if got.returncode == 0 else 'bad')       # 1.0.357
    sys.stdout.write(got.stdout)
"""),
    (r"""    return 'command line'

""",
     r'''    return 'command line'


def cli_note(kind, words, level='info', who=None):
    """An event of a command that holds no database of its own (1.0.357): root's SELinux, nginx, the
    console at login, the joins. Written by a child that becomes the otp account to open the database
    (cli_store, so its events reach the SIEM too) - nothing of root's is left by it, the command stays
    who it is, and an event that cannot be written changes nothing of its answer or exit code."""
    who = cli_who() if who is None else who

    def go():
        os.environ.pop('OTP_STAY_ROOT', None)
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli_store().add_event(kind, words, level, who=who)
        return {}
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    try:
        got = console_in_child(go, 60)
    except Exception as e:                              # noqa: BLE001
        got = {'error': str(e)}
    if got.get('error'):
        log('the event could not be written down: %s (%s)' % (words, got['error']), 'warn')

'''),
])

edit('96_console.py', [
    (r'''        """journalctl -u otp -f, in the live view."""
        try:
''',
     r'''        """journalctl -u otp -f, in the live view."""
        cli_note('settings', '%s looked at the log of the service live (journalctl -u otp) in the console'
                 % cli_who())                           # 1.0.357
        try:
'''),
    (r"""    os.rename(tmp, str(CONSOLE_FLAG))
    said = ('the otp console opens when root signs in at the console or over SSH (q leaves '
""",
     r"""    os.rename(tmp, str(CONSOLE_FLAG))
    # The command line's and this console's own, as the pages' (1.0.357).
    cli_note('settings', ('%s switched on the otp console at login on %s' if on else
                          '%s switched off the otp console at login on %s') % (cli_who(), node_name()) +
             (' - for normal users: %s (through sudo)' % console_users_words(users) if users else ''), 'warn')
    said = ('the otp console opens when root signs in at the console or over SSH (q leaves '
"""),
])

