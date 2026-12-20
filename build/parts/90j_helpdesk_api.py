

# ---- Settings → Helpdesk (Jira) (1.0.366, docs/helpdesk-jira.md) - a full administrator's ------
#   GET  /api/helpdesk                 the settings (the token only said to be set), what each
#                                      problem gets now, the tickets open, the limits, the log
#   POST /api/helpdesk {action: save, settings} | try {config?} | lookup {what, config?, ...}
#                      | sample {settings?, key?} | test | run | mute {key, until} | forget {key}
#                      | log
@route('GET', '/api/helpdesk')
def _helpdesk(h):
    h.me('fulladmin')
    H = helpdesk_mod()
    out = H.overview(h.store)
    out['lead'] = bool(alerts_lead(h.store))
    return out


def _hd_over(H, store, over):
    """Settings sent to be tried (not kept): checked as they would be kept, the token as typed."""
    if not isinstance(over, dict) or not over:
        return None
    tok = over.get('token')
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
    return got


@route('POST', '/api/helpdesk')
def _helpdesk_do(h):
    s = h.me('fulladmin')
    b = h.body()
    if not isinstance(b, dict):
        raise ApiError(400, 'the request is an object')
    H = helpdesk_mod()
    act = str(b.get('action') or '')
    who = s['name']
    try:
        if act == 'save':
            got = H.save(h.store, b.get('settings') if isinstance(b.get('settings'), dict) else {},
                         who)
            return {'ok': True, 'message': 'saved', 'config': got}
        if act == 'try':
            got = H.connection_try(_hd_over(H, h.store, b.get('config')), h.store)
            h.store.add_event('settings', 'the connection to the helpdesk (Jira) was tried by %s: %s'
                              % (who, 'it works' if got.get('ok') else 'it does not work'), 'info', who)
            return got
        if act == 'lookup':
            over = _hd_over(H, h.store, b.get('config')) or {}
            return H.lookup(h.store, str(b.get('what') or ''), dict(b, config=over))
        if act == 'sample':
            return H.sample(h.store, b.get('settings') if isinstance(b.get('settings'), dict)
                            else None, str(b.get('key') or '') or None)
        if act == 'test':
            got = H.test_ticket(h.store, who)
            return {'ok': True, 'ticket': got, 'message': 'the test ticket %s was raised'
                    % got['key']}
        if act == 'run':
            if not alerts_lead(h.store):
                # the turns run on the node that leads: a turn here could raise its tickets twice
                raise ApiError(409, 'the turns run on the node that leads (the one sending the '
                                    'alerts) - run it there')
            got = H.run(h.store, force=True)
            h.store.add_event('helpdesk', 'a turn of the helpdesk (Jira) was run by %s: %s' % (
                who, got.get('error') or '%d raised, %d commented, %d closed, %d held%s' % (
                    got.get('made', 0), got.get('commented', 0), got.get('closed', 0),
                    got.get('held', 0), ' (the trial: nothing sent)' if got.get('trial') else '')),
                'warn' if got.get('error') else 'info', who)
            return {'ok': not got.get('error'), 'result': got}
        if act in ('mute', 'forget'):
            key = str(b.get('key') or '').strip()
            if not key:
                raise ApiError(400, 'which problem?')
            if act == 'forget':
                gone = H.forget(h.store, key, who)
                if gone:
                    h.store.add_event('settings', 'the helpdesk (Jira): the ticket of %s was forgotten '
                                      'by %s (Jira untouched)' % (key[:200], who), 'info', who)
                return {'ok': True, 'forgotten': gone}
            until = b.get('until')
            if until is not None:
                try:
                    until = float(until)
                except (TypeError, ValueError):
                    raise ApiError(400, 'until is a time (0: for good)')
            return {'ok': True, 'muted': H.mute(h.store, key, until, who)}
        if act == 'log':
            return {'log': H.log_rows(h.store, 400)}
    except H.JiraError as e:
        raise ApiError(400, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))
    raise ApiError(400, 'no such action: %s' % act[:40])
