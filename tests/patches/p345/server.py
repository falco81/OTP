"""1.0.345 (server, PARTS): what a token administrator and a read-only account may see and do -
switched one by one, with ready-made sets, and the domains a token administrator looks after."""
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
("""ROLE_RANK = {'readonly': 1, 'tokenadmin': 2, 'fulladmin': 3}
""",
 """ROLE_RANK = {'readonly': 1, 'tokenadmin': 2, 'fulladmin': 3}

# ---- what each role may see and do (1.0.345) --------------------------------------------------------
# A token administrator and a read-only account, narrowed one thing at a time. Everything is allowed
# until somebody switches it off - an installation upgraded works as before. A full administrator is
# never narrowed: nobody can be locked out of the pages by this. Kept in meta 'rbac' (both nodes of a
# cluster read the same), read again at most every RBAC_CACHE_S seconds.
RBAC_META = 'rbac'
RBAC_ROLES = ('tokenadmin', 'readonly')
RBAC_CACHE_S = 5.0
# key, kind ('see' or 'do'), the roles it can narrow, words
RBAC_PERMS = (
    ('see.overview', 'see', ('tokenadmin', 'readonly'), 'the Overview'),
    ('see.requests', 'see', ('tokenadmin', 'readonly'), 'the Log of sign-ins'),
    ('see.enrolment', 'see', ('tokenadmin', 'readonly'), 'the Enrolment'),
    ('see.events', 'see', ('tokenadmin', 'readonly'), 'the Events'),
    ('see.settings', 'see', ('tokenadmin', 'readonly'), 'the Settings'),
    ('see.mailq', 'see', ('tokenadmin', 'readonly'), 'the outgoing mail'),
    ('see.test', 'see', ('tokenadmin',), 'the Test'),
    ('see.whois', 'see', ('tokenadmin',), 'a person in the directory'),
    ('tok.create', 'do', ('tokenadmin',), 'make tokens'),
    ('tok.switch', 'do', ('tokenadmin',), 'switch tokens off and on'),
    ('tok.unlock', 'do', ('tokenadmin',), 'let a token try again'),
    ('tok.edit', 'do', ('tokenadmin',), 'edit a token'),
    ('tok.delete', 'do', ('tokenadmin',), 'take tokens away'),
    ('tok.trash', 'do', ('tokenadmin',), 'put tokens back from the trash'),
    ('tok.test', 'do', ('tokenadmin',), 'try a code'),
    ('tok.bulk', 'do', ('tokenadmin',), 'do things to many tokens at once'),
    ('tok.dir', 'do', ('tokenadmin',), 'ask the directory about the owners'),
    ('tok.import', 'do', ('tokenadmin',), 'bring tokens over'),
    ('tok.export', 'do', ('tokenadmin',), 'export tokens'),
    ('tok.mailq', 'do', ('tokenadmin',), 'send mail again or throw it away'),
)
RBAC_BY_KEY = {p[0]: p for p in RBAC_PERMS}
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
    ('POST', '/api/token/import'): 'tok.import',
    ('POST', '/api/tokens/export'): 'tok.export',
    ('POST', '/api/tokens/backup'): 'tok.export',
}
# What the search box over a list offers is that list's to see.
RBAC_LIST = {'radius': 'see.requests', 'activity': 'see.requests', 'events': 'see.events',
             'enrolment': 'see.enrolment'}
# One thing done to a token, and the switch it needs. What is not here is a full administrator's
# anyway (the key, the recovery codes, a rename) or asks nothing more.
TOKEN_ACT_PERM = {
    'enroll': 'tok.create', 'confirm': 'tok.create', 'drop_staged': 'tok.create',
    'disable': 'tok.switch', 'enable': 'tok.switch', 'unlock': 'tok.unlock',
    'note': 'tok.edit', 'window': 'tok.edit', 'lang': 'tok.edit', 'mail_fmt': 'tok.edit',
    'dest': 'tok.edit', 'send_test': 'tok.edit',
    'delete': 'tok.delete', 'test': 'tok.test', 'fill_names': 'tok.dir', 'dir_check': 'tok.dir',
}
# Ready-made sets: what each lets the role do (everything else switched off).
RBAC_PRESETS = {
    'tokenadmin': (
        ('all', 'Everything', 'As before: every page to look at, every token to look after.',
         [p[0] for p in RBAC_PERMS if 'tokenadmin' in p[2]]),
        ('helpdesk', 'Help desk', 'Makes tokens, switches them, lets them try again, edits them; '
                                  'takes nothing away and changes nothing in bulk.',
         ['see.overview', 'see.requests', 'see.enrolment', 'see.events', 'see.test', 'see.whois',
          'tok.create', 'tok.switch', 'tok.unlock', 'tok.edit', 'tok.test', 'tok.dir']),
        ('enrol', 'Enrolment desk', 'Makes tokens and hands them over - and nothing else.',
         ['see.enrolment', 'tok.create', 'tok.test']),
        ('watch', 'Looks only', 'Sees the tokens and the log, changes nothing.',
         ['see.overview', 'see.requests', 'see.enrolment', 'see.events']),
    ),
    'readonly': (
        ('all', 'Everything', 'As before: every page to look at.',
         [p[0] for p in RBAC_PERMS if 'readonly' in p[2]]),
        ('audit', 'Auditor', 'The log, the events and the settings - what happened and how it is set.',
         ['see.overview', 'see.requests', 'see.events', 'see.settings']),
        ('tokens', 'Tokens only', 'The list of tokens and nothing else.', []),
    ),
}
RBAC_CACHE = {'db': None, 'at': 0.0, 'got': None}
RBAC_LOCK = threading.Lock()


def rbac_domain(v):
    \"\"\"A domain a token administrator may look after: what is after the @, lower case.\"\"\"
    v = str(v or '').strip().lower().lstrip('@').rstrip('.')
    if not v or len(v) > 253 or not re.fullmatch(r'[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*', v):
        return ''
    return v


def rbac_clean(d):
    \"\"\"The kept rules as they are used: every switch of each role there, unknown ones dropped, a
    switch not written down on.\"\"\"
    d = odict(d)
    roles = odict(d.get('roles'))
    out = {'roles': {}, 'scope': {'tokenadmin': []}, 'at': d.get('at') or 0, 'by': str(d.get('by') or '')}
    for role in RBAC_ROLES:
        got = odict(roles.get(role))
        out['roles'][role] = {p[0]: (got.get(p[0]) is not False) for p in RBAC_PERMS if role in p[2]}
    sc = d.get('scope')
    doms = odict(sc).get('tokenadmin') if isinstance(sc, dict) else []
    if isinstance(doms, list):
        seen = []
        for x in doms[:200]:
            x = rbac_domain(x)
            if x and x not in seen:
                seen.append(x)
        out['scope']['tokenadmin'] = seen
    return out


def rbac_read(store, fresh=False):
    c = RBAC_CACHE
    now = time.time()
    if not fresh and c['got'] is not None and c['db'] == id(store.db) and 0 <= now - c['at'] < RBAC_CACHE_S:
        return c['got']
    try:
        got = rbac_clean(json_obj(store.get_meta(RBAC_META)) or {})
    except Exception:                                   # noqa: BLE001
        # A database that does not answer now: what was read last, or everything allowed as before -
        # the request itself fails on that database anyway.
        return c['got'] if c['got'] is not None else rbac_clean({})
    c.update(db=id(store.db), at=now, got=got)
    return got


def rbac_may(store, role, key):
    if role == 'fulladmin':
        return True
    p = RBAC_BY_KEY.get(key)
    if not p or role not in p[2]:
        return False
    return rbac_read(store)['roles'].get(role, {}).get(key, True) is not False


def rbac_mine(store, role):
    \"\"\"What the pages are told this sign-in may: every switch, and the domains.\"\"\"
    if role == 'fulladmin':
        return {p[0]: True for p in RBAC_PERMS}, []
    r = rbac_read(store)
    may = {p[0]: (role in p[2] and r['roles'].get(role, {}).get(p[0], True) is not False)
           for p in RBAC_PERMS}
    return may, list(r['scope'].get(role) or []) if role == 'tokenadmin' else []


def rbac_words(key):
    p = RBAC_BY_KEY.get(key)
    return p[3] if p else key


def rbac_refusal(key):
    keys = key if isinstance(key, tuple) else (key,)
    return ('your role may not %s here - a full administrator sets what it may on Settings - '
            'Roles' % ' or '.join(('see ' if RBAC_BY_KEY[k][1] == 'see' else '') + rbac_words(k)
                                  for k in keys if k in RBAC_BY_KEY))


def rbac_need(h, s, key):
    \"\"\"ApiError 403 unless this sign-in's role may (a full administrator always may).\"\"\"
    if not key or s.get('role') == 'fulladmin':
        return
    keys = key if isinstance(key, tuple) else (key,)
    if not any(rbac_may(h.store, s.get('role'), k) for k in keys):
        raise ApiError(403, rbac_refusal(key), extra={'code': 'role', 'need': list(keys)})


def rbac_scope_ok(store, role, name):
    \"\"\"May a token administrator look after this name - none set: every one.\"\"\"
    if role != 'tokenadmin':
        return True
    doms = rbac_read(store)['scope'].get('tokenadmin') or []
    if not doms:
        return True
    name = str(name or '').lower()
    dom = name.rsplit('@', 1)[1] if '@' in name else ''
    return bool(dom) and any(dom == d or dom.endswith('.' + d) for d in doms)


def rbac_scope_need(h, s, name):
    if not rbac_scope_ok(h.store, s.get('role'), name):
        doms = rbac_read(h.store)['scope'].get('tokenadmin') or []
        raise ApiError(403, 'your role looks after the tokens of %s only - not %s'
                       % (', '.join('@' + d for d in doms), name), extra={'code': 'role'})
"""),
# who asks, and how
("""        self.route_path = path
        if path != '/api/health':""",
 """        self.route_path = path
        self.route_method = method
        if path != '/api/health':"""),
# every request a switch decides, refused before it is worked out
("""                           .get(role, 'that account may not do that'))
        s['account'] = acc
        return s""",
 """                           .get(role, 'that account may not do that'))
        if s['role'] != 'fulladmin':
            # What a full administrator switched off for this role (1.0.345).
            rbac_need(self, s, RBAC_ROUTE.get((getattr(self, 'route_method', ''),
                                               getattr(self, 'route_path', ''))))
        s['account'] = acc
        return s"""),
# the pages told
("""                    'cols': h.store.user_cols(acc['name']),
                    'cols_edit': cols_editing(h.headers.get('X-Otp-Session') or '')}}""",
 """                    'cols': h.store.user_cols(acc['name']),
                    'cols_edit': cols_editing(h.headers.get('X-Otp-Session') or ''),
                    'may': rbac_mine(h.store, acc['role'])[0],
                    'scope': rbac_mine(h.store, acc['role'])[1]}}"""),
# the search box over a list
("""    h.me()
    name = h.arg('list')
    if name not in LIST_FIELDS:
        raise ApiError(400, 'no such list')""",
 """    s = h.me()
    name = h.arg('list')
    if name not in LIST_FIELDS:
        raise ApiError(400, 'no such list')
    rbac_need(h, s, RBAC_LIST.get(name))          # a list the role may not see (1.0.345)"""),
# a person in the directory
("""        h.me('tokenadmin')      # as its siblings (1.0.57), not every reader
        who = str(b.get('user') or '').strip()""",
 """        rbac_need(h, h.me('tokenadmin'), 'see.whois')      # as its siblings (1.0.57), not every reader
        who = str(b.get('user') or '').strip()"""),
# one thing done to a token
("""    s = h.me('tokenadmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act == 'dir_check':""",
 """    s = h.me('tokenadmin')
    b = h.body()
    act = str(b.get('action') or '')
    rbac_need(h, s, TOKEN_ACT_PERM.get(act))      # what the role may (1.0.345)
    if act == 'dir_check':"""),
("""    # One at a time per name, as a confirm is (1.0.61): switching off a
    # waiting token while its owner confirmed it switched it back on; a""",
 """    # The domains the role looks after (1.0.345): the name, and the one it is renamed to.
    rbac_scope_need(h, s, name)
    if act == 'rename' and b.get('to'):
        rbac_scope_need(h, s, norm_name(b.get('to')))
    # One at a time per name, as a confirm is (1.0.61): switching off a
    # waiting token while its owner confirmed it switched it back on; a"""),
# many at once
("""    if act not in TOKEN_BULK:
        raise ApiError(400, 'no such thing to do to many tokens: %s' % act)""",
 """    if act not in TOKEN_BULK:
        raise ApiError(400, 'no such thing to do to many tokens: %s' % act)
    rbac_need(h, s, TOKEN_ACT_PERM.get(act))      # and the thing itself (1.0.345)"""),
("""        tok = h.store.token(name)
        if not tok:
            skipped.append({'name': name, 'why': 'no token (any more)'})
            continue
        if act == 'mail_fmt' and token_kind(tok) != 'mail':""",
 """        tok = h.store.token(name)
        if not tok:
            skipped.append({'name': name, 'why': 'no token (any more)'})
            continue
        if not rbac_scope_ok(h.store, s['role'], name):
            skipped.append({'name': name, 'why': 'not of a domain your role looks after'})
            continue
        if act == 'mail_fmt' and token_kind(tok) != 'mail':"""),
("""    if len(names) > 1000:
        raise ApiError(400, 'at most 1000 at a time')
    who = s['name']
    one = {'action': act}""",
 """    if len(names) > 1000:
        raise ApiError(400, 'at most 1000 at a time')
    if len(set(names)) > 1:
        rbac_need(h, s, 'tok.bulk')               # one token is the menu's own edit (1.0.345)
    who = s['name']
    one = {'action': act}"""),
# the trash
("""    if act != 'restore':
        raise ApiError(400, 'no such thing to do in the trash: %s' % act)
    names = []""",
 """    if act != 'restore':
        raise ApiError(400, 'no such thing to do in the trash: %s' % act)
    rbac_need(h, s, 'tok.trash')                  # (1.0.345)
    names = []"""),
("""        name = norm_name(e['name'])
        # A token in use put back is a working key handed out again: a full administrator's,""",
 """        name = norm_name(e['name'])
        if not rbac_scope_ok(h.store, s['role'], name):
            failed.append({'key': k, 'name': name, 'why': 'not of a domain your role looks after'})
            continue
        # A token in use put back is a working key handed out again: a full administrator's,"""),
])

# The rules themselves: read by anybody signed in (each sees what the roles may), changed by a full
# administrator, and every change an event saying what changed.
with open(PARTS / '90_api.py', 'a') as f:
    f.write('''

# ---- Settings - Roles (1.0.345) ---------------------------------------------------------------------
def rbac_view(store):
    r = rbac_read(store, fresh=True)
    counts = {}
    try:
        for row in store.db.rows('SELECT role, COUNT(*) AS n FROM accounts GROUP BY role'):
            counts[str(row['role'])] = int(row['n'])
    except Exception:                                   # noqa: BLE001
        pass
    return {'roles': r['roles'], 'scope': r['scope'], 'at': r['at'], 'by': r['by'],
            'perms': [{'key': p[0], 'kind': p[1], 'roles': list(p[2]), 'words': p[3]} for p in RBAC_PERMS],
            'presets': {role: [{'id': x[0], 'words': x[1], 'says': x[2], 'keys': list(x[3])}
                               for x in RBAC_PRESETS[role]] for role in RBAC_ROLES},
            'accounts': counts,
            'groups': {'tokenadmin': str(CONFIG.get('admin_group_token') or ''),
                       'readonly': str(CONFIG.get('admin_group_readonly') or '')}}


def rbac_changes(old, new):
    """What changed, in words: per role, what it may now and may no longer; the domains."""
    said = []
    for role in RBAC_ROLES:
        a, b = old['roles'].get(role, {}), new['roles'].get(role, {})
        on = [rbac_words(k) for k in b if b[k] and not a.get(k, True)]
        off = [rbac_words(k) for k in b if not b[k] and a.get(k, True)]
        rw = ROLE_WORDS.get(role, role)
        if on:
            said.append('%s may now: %s' % (rw, ', '.join(on)))
        if off:
            said.append('%s may no longer: %s' % (rw, ', '.join(off)))
    da, db = old['scope'].get('tokenadmin') or [], new['scope'].get('tokenadmin') or []
    if da != db:
        said.append('token admin looks after %s (was %s)' % (
            ', '.join('@' + d for d in db) or 'every domain', ', '.join('@' + d for d in da) or 'every domain'))
    return said


@route('GET', '/api/rbac')
def _rbac(h):
    s = h.me()
    out = rbac_view(h.store)
    out['may_change'] = s['role'] == 'fulladmin'
    return out


@route('POST', '/api/rbac')
def _rbac_do(h):
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or 'save')
    with RBAC_LOCK:
        old = rbac_read(h.store, fresh=True)
        if act == 'reset':
            new = rbac_clean({})
        elif act == 'save':
            roles = b.get('roles')
            if not isinstance(roles, dict):
                raise ApiError(400, 'roles: what each role may, switch by switch')
            for role, got in roles.items():
                if role not in RBAC_ROLES:
                    raise ApiError(400, 'no such role to narrow: %s (a full administrator may '
                                        'everything)' % role)
                if not isinstance(got, dict) or not all(isinstance(v, bool) for v in got.values()):
                    raise ApiError(400, 'each switch of %s is on or off' % role)
                bad = [k for k in got if k not in RBAC_BY_KEY or role not in RBAC_BY_KEY[k][2]]
                if bad:
                    raise ApiError(400, 'no such switch for %s: %s' % (role, ', '.join(bad[:5])))
            scope = b.get('scope', old['scope'])
            doms = odict(scope).get('tokenadmin') if isinstance(scope, dict) else None
            if doms is None:
                doms = []
            if not isinstance(doms, list) or len(doms) > 200:
                raise ApiError(400, 'scope: the domains a token administrator looks after, a list')
            bad = [str(x)[:60] for x in doms if not rbac_domain(x)]
            if bad:
                raise ApiError(400, 'not a domain: %s' % ', '.join(bad[:5]))
            merged = {r: dict(old['roles'].get(r, {}), **odict(roles.get(r))) for r in RBAC_ROLES}
            new = rbac_clean({'roles': merged, 'scope': {'tokenadmin': doms}})
        else:
            raise ApiError(400, 'no such thing to do with the roles: %s' % act)
        said = rbac_changes(old, new)
        if not said:
            return dict(rbac_view(h.store), message='nothing changed', may_change=True)
        new['at'] = int(time.time())
        new['by'] = s['name']
        h.store.set_meta(RBAC_META, json.dumps(new, sort_keys=True))
        RBAC_CACHE['got'] = None
    h.store.add_event('accounts', '%s changed what the roles may: %s' % (s['name'], '; '.join(said)),
                      'warn', who=s['name'])
    return dict(rbac_view(h.store), message='saved - in force at once, on both nodes within %d s'
                % int(RBAC_CACHE_S), may_change=True, said=said)
''')

print('p345 server ok')
