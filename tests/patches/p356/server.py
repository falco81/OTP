"""1.0.356 (server, PARTS): a role switch for what a token administrator sees of a token it makes - its QR
code, key and recovery codes on the screen (on, as before), or none of it: the token goes to its owner by
mail only."""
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


edit('90_api.py', [
("""    ('tok.qr', 'key', ('tokenadmin',), 'see the QR code and key of a token', False),
""",
 """    # What a token made shows on the screen, once (1.0.356): on, as before; off, it goes to its owner by
    # mail and nobody here sees its key.
    ('tok.made', 'key', ('tokenadmin',), 'see the QR code, key and recovery codes of a token it makes',
     True),
    ('tok.qr', 'key', ('tokenadmin',), 'see the QR code and key of a token', False),
"""),
("""          'tok.create', 'tok.switch', 'tok.unlock', 'tok.edit', 'tok.test', 'tok.dir'] + _RB_VIEW_ALL),""",
 """          'tok.create', 'tok.made', 'tok.switch', 'tok.unlock', 'tok.edit', 'tok.test', 'tok.dir']
         + _RB_VIEW_ALL),"""),
("""         ['see.enrolment', 'view.open', 'view.dest', 'view.mailed', 'tok.create', 'tok.test',
          'tok.qr', 'tok.mail']),""",
 """         ['see.enrolment', 'view.open', 'view.dest', 'view.mailed', 'tok.create', 'tok.made', 'tok.test',
          'tok.qr', 'tok.mail']),"""),
# mail / SMS tokens: their recovery codes, shown once when made
("""            h.store.add_event('tokens', '%s %s a token for %s: codes by %s to %s' % (
                who, 'replaced' if had else 'made', name, 'mail' if kind == 'mail' else 'SMS',
                got['dest']), 'warn' if had else 'info', who=who)
""",
 """            sees = s['role'] == 'fulladmin' or rbac_may(h.store, s['role'], 'tok.made')
            if not sees:
                # Its recovery codes not shown to a role that does not see a new token (1.0.356).
                got = dict(got, scratch=[], hidden=True)
            h.store.add_event('tokens', '%s %s a token for %s: codes by %s to %s%s' % (
                who, 'replaced' if had else 'made', name, 'mail' if kind == 'mail' else 'SMS',
                got['dest'], '' if sees else ' (its recovery codes not shown)'),
                'warn' if had else 'info', who=who)
"""),
("""        if kind != 'totp':
            raise ApiError(400, 'a token is totp, mail or sms')
        got = tk.enroll(name, 'admin:' + who, pending=bool(b.get('pending')),
                        note=note, display=display)
""",
 """        if kind != 'totp':
            raise ApiError(400, 'a token is totp, mail or sms')
        # A role that does not see a new token (1.0.356): made only to go by mail, to a good address -
        # asked before it is made, not a token nobody has the key of.
        sees = s['role'] == 'fulladmin' or rbac_may(h.store, s['role'], 'tok.made')
        if not sees:
            to_ = str(b.get('mail_to') or '').strip()
            if (CONFIG.get('mail_mode') or 'off') == 'off':
                raise ApiError(403, 'your role does not see a new token\\'s QR code, and sending mail is '
                                    'switched off (Settings - Mail): a full administrator makes it',
                               extra={'code': 'role', 'need': ['tok.made']})
            if not b.get('mail') or not to_:
                raise ApiError(403, 'your role does not see a new token\\'s QR code: it goes to its owner '
                                    'by mail - an address to send it to',
                               extra={'code': 'role', 'need': ['tok.made']})
            if not re.match(r'^[^@\\s<>]+@[^@\\s<>]+\\.[^@\\s<>]+\\Z', to_):
                raise ApiError(400, '%s is not a mail address' % to_)
        got = tk.enroll(name, 'admin:' + who, pending=bool(b.get('pending')),
                        note=note, display=display)
"""),
("""        h.store.add_event('tokens', '%s %s a token for %s' % (
            who, 'replaced' if had else 'made', name), 'warn' if had else 'info', who=who)
        out = {'made': got, 'message': 'the token for %s is made' % name}
""",
 """        h.store.add_event('tokens', '%s %s a token for %s%s' % (
            who, 'replaced' if had else 'made', name,
            '' if sees else ' (its QR code and key not shown - by mail only)'), 'warn' if had else 'info',
            who=who)
        # What the page is given (1.0.356): all of it - or, to a role that does not see it, nothing of
        # the key; the mail below has it whole.
        shown = got if sees else {'name': got.get('name'), 'issuer': got.get('issuer'),
                                  'label': got.get('label'), 'scratch': [], 'hidden': True}
        out = {'made': shown, 'message': 'the token for %s is made' % name}
"""),
])


# Rebuilt in place (1.0.356): the sender asked before; a token whose mail failed for good taken back.
edit('90_api.py', [
("""            if not re.match(r'^[^@\\s<>]+@[^@\\s<>]+\\.[^@\\s<>]+\\Z', to_):
                raise ApiError(400, '%s is not a mail address' % to_)
        got = tk.enroll(""",
 """            if not re.match(r'^[^@\\s<>]+@[^@\\s<>]+\\.[^@\\s<>]+\\Z', to_):
                raise ApiError(400, '%s is not a mail address' % to_)
            if not mail_sender():
                raise ApiError(403, 'your role does not see a new token\\'s QR code, and no sender address '
                                    'is set for mail (Settings - Mail - From): a full administrator makes it',
                               extra={'code': 'role', 'need': ['tok.made']})
        got = tk.enroll("""),
("""                h.store.add_event('mail', 'the token of %s could not be sent to %s: %s' % (
                    name, to, mailq_said(e)), 'warn', who=who)
        return out
""",
 """                h.store.add_event('mail', 'the token of %s could not be sent to %s: %s' % (
                    name, to, mailq_said(e)), 'warn', who=who)
        if not sees and out.get('mail_error') and not out.get('mail_queued') and not had:
            # Its mail failed for good, and nobody here has its key (1.0.356): taken back, not left a
            # token in use nobody can sign in with - and that a token administrator cannot replace.
            h.store.token_drop(name)
            h.store.add_event('tokens', 'the token %s made for %s was taken back: its mail could not be '
                              'sent, and nobody has its key' % (who, name), 'warn', who=who)
            raise ApiError(502, 'the mail could not be sent (%s) - the token was not made, as nobody '
                                'would have its key' % out['mail_error'])
        return out
"""),
])


# The practice copy (1.0.356): mail on there, sent nowhere.
edit('90v_preview.py', [
("""    CONFIG.update(mail_from='otp@' + PREVIEW_FIRM, mail_from_name='Corp OTP')    # (1.0.354) only here
""",
 """    CONFIG.update(mail_from='otp@' + PREVIEW_FIRM, mail_from_name='Corp OTP')    # (1.0.354) only here
    # Mail on in the copy (1.0.356) - sent nowhere (mail_deliver below): a role that makes tokens only to
    # go by mail can try it.
    CONFIG.update(mail_mode='smtp', mail_host='mail.' + PREVIEW_FIRM)
"""),
])
