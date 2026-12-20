"""1.0.372 round 1: the helpdesk (Jira) - one refused ticket no longer stops every turn; the trial
and the maintenance never close or forget real tickets; a turn by hand only on the node that leads;
any error keeps the turn's state; 'A ticket closed in Jira' obeyed; a storm's problems reopened;
the token not sent to another address untyped."""
P = '/home/claude/build/parts/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('88j_helpdesk.py', [
    # step 1: no comments in maintenance; one refused comment is that ticket's alone
    ("""            if rep and now - float(t.get('said_at') or t.get('made_at') or now) >= rep * 3600 and \\
                    not t.get('human_closed'):""",
     """            if maint:
                continue
            if rep and now - float(t.get('said_at') or t.get('made_at') or now) >= rep * 3600 and \\
                    not t.get('human_closed'):"""),
    ("""                else:
                    if _human_closed(J(), cfg, t):
                        t['human_closed'] = True
                        _log(store, 'left', '%s was closed in Jira while it lasts - left '
                             'closed until it is over' % t['ticket'], r['key'], t['ticket'],
                             r['category'], r['level'], t.get('url', ''))
                    else:
                        J().comment(t['ticket'], words, t.get('how') or cfg['how'])
                        if cfg.get('attach_log', True) and cfg.get('attach_comments'):
                            _attach(store, cfg, J(), t['ticket'], t.get('how') or cfg['how'],
                                    dict(problems[r['key']], key=r['key'], category=r['category'],
                                         since=r['since']), lang)
                        _log(store, 'comment', 'still there', r['key'], t['ticket'],
                             r['category'], r['level'], t.get('url', ''))
                        res['commented'] += 1
                t['said_at'] = now""",
     """                else:
                    try:
                        if cfg.get('leave_human_closed', True) and _human_closed(J(), cfg, t):
                            t['human_closed'] = True
                            _log(store, 'left', '%s was closed in Jira while it lasts - left '
                                 'closed until it is over' % t['ticket'], r['key'], t['ticket'],
                                 r['category'], r['level'], t.get('url', ''))
                        else:
                            J().comment(t['ticket'], words, t.get('how') or cfg['how'])
                            if cfg.get('attach_log', True) and cfg.get('attach_comments'):
                                _attach(store, cfg, J(), t['ticket'], t.get('how') or cfg['how'],
                                        dict(problems[r['key']], key=r['key'],
                                             category=r['category'], since=r['since']), lang)
                            _log(store, 'comment', 'still there', r['key'], t['ticket'],
                                 r['category'], r['level'], t.get('url', ''))
                            res['commented'] += 1
                    except JiraError as e:
                        if not _soft(e):
                            raise
                        _log(store, 'error', 'the comment on %s was refused: %s' % (t['ticket'], e),
                             r['key'], t['ticket'], r['category'], r['level'], t.get('url', ''))
                t['said_at'] = now"""),
    # step 2: maintenance hides problems - nothing is over then; the trial never closes a real one
    ("""            if k in problems:
                continue
            t.setdefault('gone_at', now)""",
     """            if k in problems:
                continue
            if maint:
                # a node in maintenance or being upgraded: what it hid is not over
                t.pop('gone_at', None)
                continue
            if trial and t.get('ticket') != 'TRIAL':
                # a real ticket of the live days: the trial says nothing to it and keeps it
                continue
            t.setdefault('gone_at', now)"""),
    ("""            cat = t.get('category') or category_of(k)
            cc = cfg['categories'].get(cat) or {}
            _close(store, cfg, J, t, k, cc.get('resolve', True), lang, trial, res, now)
            st['tickets'].pop(k, None)""",
     """            cat = t.get('category') or category_of(k)
            cc = cfg['categories'].get(cat) or {}
            try:
                _close(store, cfg, J, t, k, cc.get('resolve', True), lang, trial, res, now)
            except JiraError as e:
                if not _soft(e):
                    raise
                _log(store, 'error', 'closing %s was refused: %s - forgotten here' % (
                    t['ticket'], e), k, t['ticket'], cat, t.get('level', ''), t.get('url', ''))
            st['tickets'].pop(k, None)"""),
    ("""            t = st['tickets'][keys[0]]
            _close(store, cfg, J, t, 'storm', True, lang, trial, res, now)
            for k in keys:
                st['tickets'].pop(k, None)""",
     """            t = st['tickets'][keys[0]]
            try:
                _close(store, cfg, J, t, 'storm', True, lang, trial, res, now)
            except JiraError as e:
                if not _soft(e):
                    raise
                _log(store, 'error', 'closing %s was refused: %s - forgotten here' % (
                    t['ticket'], e), 'storm', t['ticket'])
            for k in keys:
                st['tickets'].pop(k, None)
                # a problem of the storm back soon goes to the same ticket, as any other
                st['closed'][k] = {'ticket': t['ticket'], 'url': t.get('url', ''),
                                   'closed_at': now, 'how': t.get('how')}"""),
    # step 3: a problem Jira refused waits an hour, the others go on
    ("""        for r in due:
            if left <= 0:
                r.update(verdict='held', why='the limit of new tickets is reached - it waits')
                res['held'] += 1
                continue
            back = st['closed'].get(r['key'])""",
     """        refused = st.setdefault('refused', {})
        for k in [k for k, v in refused.items() if now - float(v or 0) >= REFUSED_WAIT_S]:
            refused.pop(k, None)
        for r in due:
            if left <= 0:
                r.update(verdict='held', why='the limit of new tickets is reached - it waits')
                res['held'] += 1
                continue
            if r['key'] in refused:
                r.update(verdict='held', why='Jira refused its ticket - tried again within an hour')
                res['held'] += 1
                continue
            back = st['closed'].get(r['key'])"""),
    ("""                if trial:
                    _log(store, 'trial', 'would comment (back) %s' % back['ticket'], r['key'],
                         back['ticket'], r['category'], r['level'])
                else:""",
     """                if trial:
                    _log(store, 'trial', 'would comment (back) %s' % back['ticket'], r['key'],
                         back['ticket'], r['category'], r['level'])
                    # noted for the trial only: the real ticket stays among the closed
                    st['tickets'][r['key']] = {'ticket': 'TRIAL', 'url': '', 'made_at': now,
                                               'said_at': now, 'how': cfg['how'],
                                               'category': r['category'], 'level': r['level'],
                                               'title': r['title']}
                    r.update(verdict='ticket', ticket=back['ticket'])
                    continue
                else:"""),
    ("""            got = _make(store, cfg, J, tk, r, trial, res, now, st, lang)
            if got:
                st['tickets'][r['key']] = {""",
     """            try:
                got = _make(store, cfg, J, tk, r, trial, res, now, st, lang)
            except JiraError as e:
                if not _soft(e):
                    raise
                refused[r['key']] = now
                _log(store, 'error', 'Jira refused the ticket: %s - tried again within an hour' % e,
                     r['key'], '', r['category'], r['level'])
                r.update(verdict='held', why='Jira refused its ticket: %s' % str(e)[:200])
                res['held'] += 1
                continue
            if got:
                st['tickets'][r['key']] = {"""),
    # any error: the turn's state is kept (the tickets made before it are not made again)
    ("""        if fails == 1 or fails % 6 == 0:
            store.add_event('helpdesk', 'the helpdesk (Jira) could not be reached or refused: %s'
                            % str(e)[:300], 'warn')
    st['checked'] = now""",
     """        if fails == 1 or fails % 6 == 0:
            store.add_event('helpdesk', 'the helpdesk (Jira) could not be reached or refused: %s'
                            % str(e)[:300], 'warn')
    except Exception as e:                              # noqa: BLE001
        # not Jira's word (an answer not as expected, the database a moment): what this turn did
        # is kept below all the same, and the next turn waits as after an error
        fails = int(st.get('fails') or 0) + 1
        st['fails'] = fails
        st['back_until'] = now + min(3600, 300 * (2 ** min(fails - 1, 4)))
        st['last_error'] = 'the turn failed: %s' % str(e)[:300]
        res['error'] = st['last_error']
        E.log_sparing('helpdesk-turn', 'the helpdesk: a turn failed: %r' % e, 'warn', every=3600)
    st['checked'] = now"""),
    ("""def _human_closed(j, cfg, t):""",
     """REFUSED_WAIT_S = 3600


def _soft(e):
    \"\"\"Jira refused this one ticket (a 4xx of its own): the turn goes on with the others. Not
    reached, the token refused (401) or too many asked (429): the whole turn waits.\"\"\"
    return 400 <= int(e.status or 0) < 500 and e.status not in (401, 429)


def _human_closed(j, cfg, t):"""),
    ("""    try:
        if t.get('human_closed') or _human_closed(J(), cfg, t):""",
     """    try:
        if t.get('human_closed') or (cfg.get('leave_human_closed', True) and
                                     _human_closed(J(), cfg, t)):"""),
    # forget: under the turn's lock (a turn writes the same state)
    ("""    \"\"\"A problem's ticket forgotten here (Jira untouched): the next turn may make a new one.\"\"\"
    st = state(store)
    t = st['tickets'].pop(key, None)
    st['closed'].pop(key, None)
    _save_state(store, st)""",
     """    \"\"\"A problem's ticket forgotten here (Jira untouched): the next turn may make a new one.\"\"\"
    if not _LOCK.acquire(timeout=60):
        raise ValueError('a turn of the helpdesk is running - try again in a minute')
    try:
        st = state(store)
        t = st['tickets'].pop(key, None)
        st['closed'].pop(key, None)
        _save_state(store, st)
    finally:
        _LOCK.release()"""),
])

sub('90j_helpdesk_api.py', [
    ("""    tok = over.get('token')
    try:
        got = H.clean(store, dict(over, on=False))
    except ValueError as e:
        raise ApiError(400, str(e))
    if tok and tok != H.SECRET_MASK:
        got['token'] = str(tok)
    else:
        got.pop('token', None)
    return got""",
     """    tok = over.get('token')
    try:
        got = H.clean(store, dict(over, on=False))
    except ValueError as e:
        raise ApiError(400, str(e))
    if tok and tok != H.SECRET_MASK:
        got['token'] = str(tok)
    else:
        got.pop('token', None)
        # the kept token goes only where it is kept for: another address, typed again
        now = H.config(store)
        if str(got.get('url') or '').rstrip('/') != str(now.get('url') or '').rstrip('/'):
            raise ApiError(400, 'another address of Jira: type the token again - the one kept '
                                'is not sent elsewhere')
    return got"""),
    ("""        if act == 'run':
            got = H.run(h.store, force=True)""",
     """        if act == 'run':
            if not alerts_lead(h.store):
                # the turns run on the node that leads: a turn here could raise its tickets twice
                raise ApiError(409, 'the turns run on the node that leads (the one sending the '
                                    'alerts) - run it there')
            got = H.run(h.store, force=True)"""),
])
print('jira 372 ok')
