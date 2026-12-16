"""1.0.366: the helpdesk (Jira) - what otp sees wrong raised as tickets in Jira Service
Management (Cloud or Data Center), only the gravest problems, off as it comes (from acme
1.0.195's helpdesk, the kit acme-helpdesk-jira-kit).

    OTP_PARTS=build/parts OTP_BUILD_SH=build/build.sh python3 server.py

Adds parts/88j_helpdesk.py (the module, in a namespace of its own) and parts/90j_helpdesk_api.py
(Settings → Helpdesk (Jira), full administrators only), the turn of the helpdesk in alerts_tick
(on the node that sends the alerts; never raising into it), otp --helpdesk.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
P = (os.environ.get('OTP_PARTS') or '/home/claude/build/parts').rstrip('/') + '/'
BUILD = os.environ.get('OTP_BUILD_SH') or '/home/claude/build/build.sh'


def edit(path, pairs):
    s = open(path, encoding='utf-8').read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:70], s.count(a))
        s = s.replace(a, b)
    open(path, 'w', encoding='utf-8').write(s)


SRC = open(os.path.join(HERE, 'helpdesk_src.py'), encoding='utf-8').read()
assert "'''" not in SRC

assert not os.path.exists(P + '88j_helpdesk.py'), 'applied already'
open(P + '88j_helpdesk.py', 'w', encoding='utf-8').write(r'''

# ==================================================================================================
# The helpdesk (Jira) (1.0.366, docs/helpdesk-jira.md): what otp sees wrong - the alerts'
# problems - raised as tickets in Jira Service Management, Cloud or Data Center; one ticket a
# problem while it lasts, commented, closed when it is over. Off as it comes; switched on it
# starts in the trial (it says what it would raise and raises nothing). Only the gravest kinds
# of problem are on as they come, and only their faults: RADIUS not answering, a node gone, the
# database, a directory none of whose servers answers, a full disk, a backup, otp's own
# certificate. Limits, storms, quiet hours and delays keep the helpdesk from being flooded.
#
# The module is acme's (1.0.195) made otp's (tests/patches/p366/make_src.py), run in a namespace
# of its own: none of its names meets one of otp's, its E is otp's globals. Made the first time
# it is needed: a fault in it never stops otp from starting, and nothing of it runs while the
# helpdesk is off.
# ==================================================================================================
''' + "HELPDESK_SRC = r'''" + SRC + "'''\n" + """
_HELPDESK = {'m': None, 'err': ''}


def helpdesk_mod():
    if _HELPDESK['m'] is None:
        import types
        m = types.ModuleType('otp_helpdesk')
        m.__dict__['E'] = sys.modules[__name__]
        exec(compile(HELPDESK_SRC, '<otp-helpdesk>', 'exec'), m.__dict__)
        _HELPDESK['m'] = m
    return _HELPDESK['m']


def helpdesk_tick(store):
    # A turn of the helpdesk (on the node that sends the alerts): at most once a minute, in a
    # thread of its own; nothing at all while it is off. Never raises.
    try:
        raw = store.get_meta('helpdesk:config')
        if not raw or '"on": true' not in raw.replace('"on":true', '"on": true'):
            return
        helpdesk_mod().tick(store)
    except Exception as e:                              # noqa: BLE001
        log_sparing('helpdesk', 'the helpdesk (Jira): %s' % e, 'warn', every=900)
""")

open(P + '90j_helpdesk_api.py', 'w', encoding='utf-8').write(r'''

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
''')

# the turn, on the node that sends the alerts - before the alerts' own work, never in its way
edit(P + '88z_alerts.py', [
    ("""            logs_start(daemon)
            if not alerts_lead(store):
                return
""",
     """            logs_start(daemon)
            if not alerts_lead(store):
                return
            # The helpdesk (Jira) (1.0.366): nothing while it is off; its own thread; never raises.
            helpdesk_tick(store)
"""),
])

# the command line
edit(P + '95_cli.py', [
    ("""    g.add_argument('--mailq', nargs='?', const='all', choices=('all', 'open', 'waiting', 'sending',""",
     """    g.add_argument('--helpdesk', nargs='?', const='show', choices=('show', 'try', 'run', 'log', 'off',
                                                                   'trial', 'live'),
                   help='the helpdesk (Jira), as Settings - Helpdesk (Jira): what each problem gets '
                        'now and the tickets open; try: the connection tried; run: a turn now; '
                        'log: the last actions; off, trial, live: switched off, to the trial '
                        '(nothing is sent) or live')
    g.add_argument('--mailq', nargs='?', const='all', choices=('all', 'open', 'waiting', 'sending',"""),
    ("""    if args.mailq or args.mailq_retry or args.mailq_drop:
""",
     """    if args.helpdesk:
        return cli_helpdesk(args, api, out, pal)
    if args.mailq or args.mailq_retry or args.mailq_drop:
"""),
])
open(P + '95_cli.py', 'a', encoding='utf-8').write(r'''


def cli_helpdesk(args, api, out, pal):
    """otp --helpdesk [show|try|run|log|off|trial|live] (1.0.366)."""
    what = args.helpdesk

    def when(ts):
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(float(ts))) if ts else '-'
    if what in ('off', 'trial', 'live'):
        got = api('POST', '/api/helpdesk', {'action': 'save', 'settings': {
            'on': what != 'off', 'trial': what == 'trial'}})
        if args.json:
            out(got)
        else:
            print(pal.ok_line('the helpdesk is %s' % {'off': 'off', 'trial': 'in the trial (nothing '
                                                      'is sent)', 'live': 'live'}[what]))
        return 0
    if what == 'try':
        got = api('POST', '/api/helpdesk', {'action': 'try'})
        if args.json:
            out(got)
        else:
            for st in got.get('steps') or []:
                print('%s %-22s %s' % ('ok ' if st.get('ok') else 'NO ', st.get('step'),
                                       st.get('words') or ''))
        return 0 if got.get('ok') else 1
    if what == 'run':
        got = api('POST', '/api/helpdesk', {'action': 'run'})
        r = got.get('result') or {}
        if args.json:
            out(got)
        else:
            print(r.get('error') or '%d raised, %d commented, %d closed, %d held%s' % (
                r.get('made', 0), r.get('commented', 0), r.get('closed', 0), r.get('held', 0),
                ' (the trial: nothing sent)' if r.get('trial') else ''))
        return 0 if not r.get('error') else 1
    if what == 'log':
        got = api('POST', '/api/helpdesk', {'action': 'log'})
        if args.json:
            out(got)
            return 0
        rows = got.get('log') or []
        if not rows:
            print('nothing yet')
        for r in rows[:100]:
            print('%s  %-8s %-12s %s' % (when(r.get('ts')), r.get('action') or '',
                                         r.get('ticket') or '', r.get('words') or ''))
        return 0
    got = api('GET', '/api/helpdesk')
    if args.json:
        out(got)
        return 0
    cf = got.get('config') or {}
    mode = 'off' if not cf.get('on') else ('in the trial (nothing is sent)' if cf.get('trial')
                                            else 'live')
    print('helpdesk   %s' % mode)
    print('jira       %s %s' % ('Cloud' if cf.get('variant') == 'cloud' else 'Data Center',
                                cf.get('url') or '(not set)'))
    print('raised     %d this hour (of %s), %d in 24 h (of %s)' % (
        got.get('made_hour', 0), cf.get('per_hour') or 'no limit', got.get('made_day', 0),
        cf.get('per_day') or 'no limit'))
    print('last turn  %s%s' % (when(got.get('checked')), (' - ' + got['last_error'])
                               if got.get('last_error') else ''))
    print('open       %d' % len(got.get('tickets') or []))
    for p in got.get('problems') or []:
        print('  %-30s %-10s %-5s %-10s %s' % (p.get('key'), p.get('category'), p.get('level'),
                                               p.get('ticket') or p.get('verdict'),
                                               p.get('why') or ''))
    return 0
''')

# the build: the two parts in their place
s = open(BUILD, encoding='utf-8').read()
assert s.count('parts/88z_alerts.py ') == 1 and s.count('parts/90a_alerts_api.py ') == 1
s = s.replace('parts/88z_alerts.py ', 'parts/88j_helpdesk.py parts/88z_alerts.py ')  # 88z_alerts, 88n_after, 89_rename stay together (r258)
s = s.replace('parts/90a_alerts_api.py ', 'parts/90a_alerts_api.py parts/90j_helpdesk_api.py ')
open(BUILD, 'w', encoding='utf-8').write(s)
print('server 366 ok')
