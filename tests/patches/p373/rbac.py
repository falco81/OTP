"""1.0.373 round 2: what a role may not see is not found by a search either."""
import os, sys
P = os.path.join(os.environ.get('PARTS', '/home/claude/build/parts'))


def sub(f, pairs):
    p = os.path.join(P, f)
    s = open(p).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(p, 'w').write(s)


sub('50_storage.py', [(
"""    def tokens(self, q='', state='', limit=100, offset=0, sort='name', desc=False, extra=None,
               kind=''):
        where, args = [], []""",
"""    def tokens(self, q='', state='', limit=100, offset=0, sort='name', desc=False, extra=None,
               kind='', blind=()):
        where, args = [], []""" ), (
"""        if q:
            where.append("(LOWER(name) LIKE ? ESCAPE '!' OR LOWER(note) LIKE ? ESCAPE '!' OR LOWER(display) LIKE ? ESCAPE '!' OR LOWER(COALESCE(dest, '')) LIKE ? ESCAPE '!')")
            like = '%' + like_pattern(str(q).lower()) + '%'
            args += [like, like, like, like]
            digits = phone_digits(q)
            if digits:""",
"""        if q:
            # A note or an address the role does not see is not searched either (1.0.373).
            cols = ['name', 'display'] + [c for c in ('note', "COALESCE(dest, '')") if
                                          c.split('(')[-1].split(',')[0] not in blind]
            where.append('(' + ' OR '.join("LOWER(%s) LIKE ? ESCAPE '!'" % c for c in cols) + ')')
            like = '%' + like_pattern(str(q).lower()) + '%'
            args += [like] * len(cols)
            digits = phone_digits(q) if 'dest' not in blind else ''
            if digits:"""),
])

sub('90_api.py', [(
"""RBAC_LIST = {'radius': 'see.requests', 'activity': 'see.requests', 'events': 'see.events',
             'enrolment': 'see.enrolment'}""",
"""RBAC_LIST = {'radius': 'see.requests', 'activity': 'see.requests', 'events': 'see.events',
             'enrolment': 'see.enrolment', 'otp': 'see.requests', 'mailq': 'see.mailq'}
# The columns of a token behind each view switch (1.0.373): not searched by a role not shown them.
RBAC_VIEW_COLS = {'view.note': ('note',), 'view.dest': ('dest',),
                  'view.used': ('last_from', 'last_how', 'last_client')}


def rbac_blind(store, role):
    \"\"\"The token columns a role neither sees nor searches (1.0.373).\"\"\"
    out = []
    for k in rbac_hidden(store, role):
        out += list(RBAC_VIEW_COLS.get(k, ()))
    return tuple(out)


def rbac_query_blind(lq, blind):
    \"\"\"Words saying a field of a search is one the role does not see, or ''.\"\"\"
    if not lq or not blind:
        return ''
    for t in lq.tokens:
        m = lq._field(t)
        if m and lq.fields[m.group(2).lower()][0] in blind:
            return 'your role does not see %s: it cannot be searched by' % m.group(2).lower()
    return ''"""), (
"""    rbac_need(h, s, RBAC_LIST.get(name))          # a list the role may not see (1.0.345)
    field = h.arg('field').lower()
    if not field:""",
"""    rbac_need(h, s, RBAC_LIST.get(name))          # a list the role may not see (1.0.345)
    field = h.arg('field').lower()
    if name == 'tokens' and field and (LIST_FIELDS['tokens'].get(field) or ('', ''))[0] in \\
            rbac_blind(h.store, s.get('role')):
        raise ApiError(403, 'your role does not see %s' % field[:40])     # (1.0.373)
    if not field:"""), (
"""def _tokens(h):
    s = h.me()
    lq, bad = list_query('tokens', h.arg('q'))
    if bad:""",
"""def _tokens(h):
    s = h.me()
    lq, bad = list_query('tokens', h.arg('q'))
    blind = rbac_blind(h.store, s.get('role'))
    bad = bad or rbac_query_blind(lq, blind)
    if bad:"""), (
"""        rows, total = h.store.tokens(q=lq.words, extra=lq_extra, state=h.arg('state'),
                                     limit=100000, kind=h.arg('kind'))""",
"""        rows, total = h.store.tokens(q=lq.words, extra=lq_extra, state=h.arg('state'),
                                     limit=100000, kind=h.arg('kind'), blind=blind)"""), (
"""                                 sort=h.arg('sort', 'name'), desc=h.arg('desc') == '1',
                                 kind=h.arg('kind'))""",
"""                                 sort=h.arg('sort', 'name'), desc=h.arg('desc') == '1',
                                 kind=h.arg('kind'), blind=blind)"""), (
"""def _tokens_trash(h):
    h.me()
    try:""",
"""def _tokens_trash(h):
    s = h.me()
    rbac_need(h, s, 'view.open')                   # as one token is (1.0.373)
    try:"""), (
"""    rows = token_trash_list(h.store)
    q = str(h.arg('q') or '').strip().lower()
    if q:
        rows = [r for r in rows if q in ('%s %s %s %s' % (r['name'], r['display'], r['note'],
                                                          r['by'])).lower()]""",
"""    rows = token_trash_list(h.store)
    hide = rbac_hidden(h.store, s.get('role'))
    rows = [rbac_strip(r, hide) for r in rows]
    q = str(h.arg('q') or '').strip().lower()
    if q:
        rows = [r for r in rows if q in ('%s %s %s %s' % (r['name'], r['display'], r.get('note') or '',
                                                          r['by'])).lower()]"""), (
"""        return {'groups': groups, 'capped': len(groups) >= 5000}
    if act == 'lookup':""",
"""        return {'groups': groups, 'capped': len(groups) >= 5000}
    if act == 'lookup':
        rbac_need(h, h.me('tokenadmin'), 'see.whois')      # a person in the directory (1.0.373)"""),
])

sub('90c_certlogin_api.py', [(
"""        # "Try my certificate": who it would sign in, and as what - nothing opened.
        s = h.me()""",
"""        # "Try my certificate": who it would sign in, and as what - nothing opened.
        # Any certificate can be pasted, and certificates are no secret: what the
        # directory says of its person is the whois switch's (1.0.373).
        s = h.me()
        rbac_need(h, s, 'see.whois')"""),
])
sub('90g_kerberos_api.py', [(
"""                'role': said.get('role') or '', 'groups': said.get('groups') or [],""",
"""                'role': said.get('role') or '',
                # Every group of the person, to a full administrator only (1.0.373).
                'groups': (said.get('groups') or []) if s.get('role') == 'fulladmin' else [],"""),
])
print('rbac 373 ok')
