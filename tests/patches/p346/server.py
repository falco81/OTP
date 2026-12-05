"""1.0.346 (server, PARTS): the roles go further - what a role sees on a token (both roles), and the
keys of tokens a token administrator may be given (the QR code, the code now, the recovery codes, by
mail, as .totp, moved to somebody else) - those a full administrator's until switched on."""
import sys, pathlib, re
PARTS = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = PARTS / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


API = PARTS / '90_api.py'
s = API.read_text()
a = s.index('# key, kind (\'see\' or \'do\'), the roles it can narrow, words\nRBAC_PERMS = (')
b = s.index("RBAC_CACHE = {'db'")
s = s[:a] + '''# key, kind, the roles it can narrow, words, as it comes (1.0.346). The kinds: 'see' a tab and its
# lists; 'view' a piece of a token; 'do' a thing done to tokens; 'key' a thing that hands a token's key
# or codes over - a full administrator's alone until a token administrator is given it, as before.
RBAC_PERMS = (
    ('see.overview', 'see', ('tokenadmin', 'readonly'), 'the Overview', True),
    ('see.requests', 'see', ('tokenadmin', 'readonly'), 'the Log of sign-ins', True),
    ('see.enrolment', 'see', ('tokenadmin', 'readonly'), 'the Enrolment', True),
    ('see.events', 'see', ('tokenadmin', 'readonly'), 'the Events', True),
    ('see.settings', 'see', ('tokenadmin', 'readonly'), 'the Settings', True),
    ('see.mailq', 'see', ('tokenadmin', 'readonly'), 'the outgoing mail', True),
    ('see.test', 'see', ('tokenadmin',), 'the Test', True),
    ('see.whois', 'see', ('tokenadmin',), 'a person in the directory', True),
    ('view.open', 'view', ('tokenadmin', 'readonly'), 'open a token', True),
    ('view.history', 'view', ('tokenadmin', 'readonly'), 'see the sign-ins and codes of a token', True),
    ('view.used', 'view', ('tokenadmin', 'readonly'), 'see when and from where a token was used', True),
    ('view.dest', 'view', ('tokenadmin', 'readonly'), 'see where the codes of a token go', True),
    ('view.note', 'view', ('tokenadmin', 'readonly'), 'see the note of a token', True),
    ('view.dir', 'view', ('tokenadmin', 'readonly'), 'see the owner\\'s account in the directory', True),
    ('view.mailed', 'view', ('tokenadmin', 'readonly'), 'see where the QR code of a token was mailed', True),
    ('tok.create', 'do', ('tokenadmin',), 'make tokens', True),
    ('tok.switch', 'do', ('tokenadmin',), 'switch tokens off and on', True),
    ('tok.unlock', 'do', ('tokenadmin',), 'let a token try again', True),
    ('tok.edit', 'do', ('tokenadmin',), 'edit a token', True),
    ('tok.delete', 'do', ('tokenadmin',), 'take tokens away', True),
    ('tok.trash', 'do', ('tokenadmin',), 'put tokens back from the trash', True),
    ('tok.test', 'do', ('tokenadmin',), 'try a code', True),
    ('tok.bulk', 'do', ('tokenadmin',), 'do things to many tokens at once', True),
    ('tok.dir', 'do', ('tokenadmin',), 'ask the directory about the owners', True),
    ('tok.mailq', 'do', ('tokenadmin',), 'send mail again or throw it away', True),
    ('tok.qr', 'key', ('tokenadmin',), 'see the QR code and key of a token', False),
    ('tok.code', 'key', ('tokenadmin',), 'see the code a token shows now', False),
    ('tok.codes', 'key', ('tokenadmin',), 'see the recovery codes of a token', False),
    ('tok.scratch', 'key', ('tokenadmin',), 'make new recovery codes', False),
    ('tok.mail', 'key', ('tokenadmin',), 'send the QR code of a token by mail', False),
    ('tok.totp', 'key', ('tokenadmin',), 'export tokens as .totp files', False),
    ('tok.rename', 'key', ('tokenadmin',), 'move a token to another realm or person', False),
)
RBAC_BY_KEY = {p[0]: p for p in RBAC_PERMS}
RBAC_DEFAULT = {p[0]: p[4] for p in RBAC_PERMS}
RBAC_VIEWS = [p[0] for p in RBAC_PERMS if p[1] == 'view']
RBAC_KEYS = [p[0] for p in RBAC_PERMS if p[1] == 'key']
# A request the role's switch decides, whatever it asks: (method, path) - one key, or a tuple of keys
# any of which lets it through.
RBAC_ROUTE = {
    ('GET', '/api/dashboard'): 'see.overview',
    ('GET', '/api/activity'): ('see.overview', 'see.requests'),
    ('GET', '/api/radius'): 'see.requests',
    ('GET', '/api/radius/row'): 'see.requests',
    ('GET', '/api/otp'): 'see.requests',
    ('GET', '/api/enrolment'): 'see.enrolment',
    ('GET', '/api/events'): 'see.events',
    ('GET', '/api/settings'): 'see.settings',
    ('GET', '/api/mailq'): 'see.mailq',
    ('GET', '/api/mailq/one'): 'see.mailq',
    ('POST', '/api/mailq'): 'tok.mailq',
    ('POST', '/api/radtest'): 'see.test',
    ('GET', '/api/token'): 'view.open',
    ('POST', '/api/tokens/export'): 'tok.totp',
}
# What the search box over a list offers is that list's to see.
RBAC_LIST = {'radius': 'see.requests', 'activity': 'see.requests', 'events': 'see.events',
             'enrolment': 'see.enrolment'}
# One thing done to a token, and the switch it needs. What is not here asks nothing more.
TOKEN_ACT_PERM = {
    'enroll': 'tok.create', 'confirm': 'tok.create', 'drop_staged': 'tok.create',
    'disable': 'tok.switch', 'enable': 'tok.switch', 'unlock': 'tok.unlock',
    'note': 'tok.edit', 'window': 'tok.edit', 'lang': 'tok.edit', 'mail_fmt': 'tok.edit',
    'dest': 'tok.edit', 'send_test': 'tok.edit',
    'delete': 'tok.delete', 'test': 'tok.test', 'fill_names': 'tok.dir', 'dir_check': 'tok.dir',
    'show': 'tok.qr', 'code_now': 'tok.code', 'codes': 'tok.codes', 'scratch': 'tok.scratch',
    'mail': 'tok.mail', 'rename': 'tok.rename',
}
# ...and what it overwrites is to be seen first: a note or an address not shown is not written over
# blind (1.0.346).
TOKEN_ACT_VIEW = {'note': 'view.note', 'dest': 'view.dest'}
# Ready-made sets: what each lets the role do (everything else switched off).
_RB_VIEW_ALL = list(RBAC_VIEWS)
RBAC_PRESETS = {
    'tokenadmin': (
        ('all', 'Everything', 'As before: every page to look at, every token to look after - '
                              'its key and codes a full administrator\\'s.',
         [p[0] for p in RBAC_PERMS if 'tokenadmin' in p[2] and p[4]]),
        ('keys', 'Everything, keys too', 'As a full administrator with tokens: the QR codes, the '
                                         'code now, the recovery codes, by mail, as .totp.',
         [p[0] for p in RBAC_PERMS if 'tokenadmin' in p[2]]),
        ('helpdesk', 'Help desk', 'Makes tokens, switches them, lets them try again, edits them; '
                                  'takes nothing away and changes nothing in bulk.',
         ['see.overview', 'see.requests', 'see.enrolment', 'see.events', 'see.test', 'see.whois',
          'tok.create', 'tok.switch', 'tok.unlock', 'tok.edit', 'tok.test', 'tok.dir'] + _RB_VIEW_ALL),
        ('enrol', 'Enrolment desk', 'Makes tokens and hands them over - shown or by mail - and '
                                    'nothing else.',
         ['see.enrolment', 'view.open', 'view.dest', 'view.mailed', 'tok.create', 'tok.test',
          'tok.qr', 'tok.mail']),
        ('watch', 'Looks only', 'Sees the tokens and the log, changes nothing.',
         ['see.overview', 'see.requests', 'see.enrolment', 'see.events'] + _RB_VIEW_ALL),
        ('little', 'Almost nothing', 'The list of tokens - names and states - and nothing else.', []),
    ),
    'readonly': (
        ('all', 'Everything', 'As before: every page to look at, every piece of a token.',
         [p[0] for p in RBAC_PERMS if 'readonly' in p[2] and p[4]]),
        ('audit', 'Auditor', 'The log, the events and the settings - what happened and how it is set.',
         ['see.overview', 'see.requests', 'see.events', 'see.settings', 'view.open', 'view.history',
          'view.used']),
        ('tokens', 'Tokens only', 'The tokens, each opened, and nothing else.', _RB_VIEW_ALL),
        ('little', 'Almost nothing', 'The list of tokens - names and states - and nothing else.', []),
    ),
}
''' + s[b:]
s = s.replace("""        out['roles'][role] = {p[0]: (got.get(p[0]) is not False) for p in RBAC_PERMS if role in p[2]}""",
              """        # A switch not written down is as it comes (1.0.346): the keys off, the rest on.
        out['roles'][role] = {p[0]: (got[p[0]] if isinstance(got.get(p[0]), bool) else p[4])
                              for p in RBAC_PERMS if role in p[2]}""", 1)
s = s.replace("""    return rbac_read(store)['roles'].get(role, {}).get(key, True) is not False""",
              """    return rbac_read(store)['roles'].get(role, {}).get(key, p[4]) is True""", 1)
s = s.replace("""    may = {p[0]: (role in p[2] and r['roles'].get(role, {}).get(p[0], True) is not False)
           for p in RBAC_PERMS}""", """    may = {p[0]: (role in p[2] and r['roles'].get(role, {}).get(p[0], p[4]) is True)
           for p in RBAC_PERMS}""", 1)
s = s.replace("""            'perms': [{'key': p[0], 'kind': p[1], 'roles': list(p[2]), 'words': p[3]} for p in RBAC_PERMS],""",
              """            'perms': [{'key': p[0], 'kind': p[1], 'roles': list(p[2]), 'words': p[3], 'default': p[4]}
                      for p in RBAC_PERMS],
            'show_key': bool(CONFIG.get('admin_show_key')),""", 1)
s = s.replace("""        on = [rbac_words(k) for k in b if b[k] and not a.get(k, True)]
        off = [rbac_words(k) for k in b if not b[k] and a.get(k, True)]""",
              """        on = [rbac_words(k) for k in b if b[k] and not a.get(k, RBAC_DEFAULT.get(k, True))]
        off = [rbac_words(k) for k in b if not b[k] and a.get(k, RBAC_DEFAULT.get(k, True))]""", 1)
# a piece of a token not to be seen, taken out before it leaves
s = s.replace('''def rbac_scope_need(h, s, name):''', '''def rbac_hidden(store, role):
    """The pieces of a token this role does not see (1.0.346) - none for a full administrator."""
    if role == 'fulladmin':
        return []
    return [k for k in RBAC_VIEWS if not rbac_may(store, role, k)]


def rbac_strip(row, hide):
    """A token as the role sees it: the pieces it does not see emptied, said which."""
    if not row or not hide:
        return row
    if 'view.used' in hide:
        for k in ('last_used', 'last_from', 'last_how', 'last_client'):
            if k in row:
                row[k] = None
    if 'view.dest' in hide and 'dest' in row:
        row['dest'] = ''
    if 'view.note' in hide and 'note' in row:
        row['note'] = ''
    if 'view.dir' in hide and 'dir' in row:
        row['dir'] = None
    row['hidden'] = list(hide)
    return row


def rbac_scope_need(h, s, name):''', 1)
API.write_text(s)

edit('90_api.py', [
# one token opened
("""    return {'token': shown, 'checks': checks, 'requests': reqs,
            'name': name, 'mailed': mailed_get(h.store, name) if tok else {}}""",
 """    mailed = mailed_get(h.store, name) if tok else {}
    hide = rbac_hidden(h.store, s.get('role'))           # what the role does not see (1.0.346)
    if hide:
        rbac_strip(shown, hide)
        if 'view.history' in hide:
            checks, reqs = [], []
        if 'view.mailed' in hide:
            mailed = {}
    return {'token': shown, 'checks': checks, 'requests': reqs,
            'name': name, 'mailed': mailed, 'hidden': hide}"""),
# the list
("""    for r in rows:
        r['dir'] = states.get(r['name'])
        r['last_client'] = h.store.client_name_of(r)""",
 """    hide = rbac_hidden(h.store, s.get('role'))           # (1.0.346)
    for r in rows:
        r['dir'] = states.get(r['name'])
        r['last_client'] = h.store.client_name_of(r)
        rbac_strip(r, hide)"""),
("""def _tokens(h):
    h.me()
    lq, bad = list_query('tokens', h.arg('q'))""",
 """def _tokens(h):
    s = h.me()
    lq, bad = list_query('tokens', h.arg('q'))"""),
# one thing done: what it writes over to be seen first
("""    rbac_need(h, s, TOKEN_ACT_PERM.get(act))      # what the role may (1.0.345)
    if act == 'dir_check':""",
 """    rbac_need(h, s, TOKEN_ACT_PERM.get(act))      # what the role may (1.0.345)
    rbac_need(h, s, TOKEN_ACT_VIEW.get(act))      # ...and sees what it writes over (1.0.346)
    if act == 'mail' and b.get('mail_codes'):
        rbac_need(h, s, 'tok.codes')              # the recovery codes go with it (1.0.346)
    if act == 'dir_check':"""),
("""    rbac_need(h, s, TOKEN_ACT_PERM.get(act))      # and the thing itself (1.0.345)""",
 """    rbac_need(h, s, TOKEN_ACT_PERM.get(act))      # and the thing itself (1.0.345)
    rbac_need(h, s, TOKEN_ACT_VIEW.get(act))      # (1.0.346)"""),
# the keys: a full administrator's, or a token administrator's given them (1.0.346)
("""        # written down. Not the key: the code ages out by itself.
        h.me('fulladmin')""",
 """        # written down. Not the key: the code ages out by itself. A token administrator given it
        # on Settings - Roles too (1.0.346).
        rbac_need(h, s, 'tok.code')"""),
("""        # where the setting allows it, and every look written down.
        h.me('fulladmin')""",
 """        # where the setting allows it, and every look written down. A token administrator given
        # it on Settings - Roles too (1.0.346).
        rbac_need(h, s, 'tok.qr')"""),
("""        # The recovery codes left, shown again: the same rule as the key.
        h.me('fulladmin')""",
 """        # The recovery codes left, shown again: the same rule as the key.
        rbac_need(h, s, 'tok.codes')"""),
("""        # where showing keys is allowed.
        h.me('fulladmin')""",
 """        # where showing keys is allowed - or a token administrator given it (1.0.346).
        rbac_need(h, s, 'tok.mail')"""),
("""        # in the events.
        h.me('fulladmin')
        if not CONFIG.get('admin_show_key'):
            raise ApiError(403, 'new recovery codes""",
 """        # in the events. A token administrator given it on Settings - Roles too (1.0.346).
        rbac_need(h, s, 'tok.scratch')
        if not CONFIG.get('admin_show_key'):
            raise ApiError(403, 'new recovery codes"""),
("""        h.me('fulladmin')       # with a key known, a rename makes it somebody else's (1.0.57)""",
 """        # With a key known, a rename makes it somebody else's (1.0.57): a full administrator's, or
        # a token administrator given it - within the domains it looks after (1.0.346).
        rbac_need(h, s, 'tok.rename')"""),
# tokens as .totp files
("""    a passphrase unless the page says, as asked, it is not to be (1.0.167).\"\"\"
    s = h.me('fulladmin')""",
 """    a passphrase unless the page says, as asked, it is not to be (1.0.167). A token administrator
    given it on Settings - Roles too, the tokens of its domains only (1.0.346).\"\"\"
    s = h.me('tokenadmin')
    rbac_need(h, s, 'tok.totp')"""),
("""    one = norm_name(arg('name'))
    if one:
        tok = h.store.token(one)
        if not tok:
            raise ApiError(404, 'there is no token for %s' % one)""",
 """    one = norm_name(arg('name'))
    if one:
        rbac_scope_need(h, s, one)
        tok = h.store.token(one)
        if not tok:
            raise ApiError(404, 'there is no token for %s' % one)"""),
("""        rows, _ = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=arg('state'),
                                 limit=100000)
    files = []""",
 """        rows, _ = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=arg('state'),
                                 limit=100000)
    rows = [r for r in rows if rbac_scope_ok(h.store, s['role'], r['name'])]      # (1.0.346)
    files = []"""),
])
print('p346 server ok')
