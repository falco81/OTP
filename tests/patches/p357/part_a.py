"""1.0.357 (server, PARTS) part A: every action in the events, for a SIEM - 90_api.py. Sign-outs, codes
sent, RADIUS tests, tidying, tests and probes, personal settings, sensitive views (each look at a key,
a code, recovery codes, a token, the service log, the configuration, a person in the directory), the
fields a save changed, and refused attempts (coalesced: once a minute per person and thing)."""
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
    # ---- the helpers ------------------------------------------------------------------------------
    ("""def route(method, path):
    def wrap(fn):
        ROUTES[(method, path)] = fn
        return fn
    return wrap
""", """def route(method, path):
    def wrap(fn):
        ROUTES[(method, path)] = fn
        return fn
    return wrap


# ---- every action in the events, for a SIEM (1.0.357) --------------------------------------------
# What anybody did, set or looked at is an event, with who did it. What can come many times a minute
# - a refusal, a column dragged, a name typed letter by letter into a box that asks the directory -
# is written at most once a minute per person and thing, and the next one says how many were left
# out. Kept in this process's memory: each node of a cluster spares its own.
EVENT_SPARING = {}
EVENT_SPARING_LOCK = threading.Lock()
EVENT_SPARING_S = 60


def event_sparing(store, kind, key, words, level='info', who='', every=EVENT_SPARING_S):
    \"\"\"The event - unless one of the same `key` was written in the last `every` s: then only
    counted, and said with the next one. True when it was written.\"\"\"
    t = time.time()
    with EVENT_SPARING_LOCK:
        at, left = EVENT_SPARING.get(key, (0.0, 0))
        if t - at < every:
            EVENT_SPARING[key] = (at, left + 1)
            return False
        EVENT_SPARING[key] = (t, 0)
        if len(EVENT_SPARING) > 5000:
            for k in [k for k, v in EVENT_SPARING.items() if t - v[0] >= every and not v[1]]:
                EVENT_SPARING.pop(k, None)
            if len(EVENT_SPARING) > 10000:
                EVENT_SPARING.clear()
    if left:
        many = '%d more time%s' % (left, '' if left == 1 else 's')
        words += (' (and %s in the last minute)' % many if t - at < 2 * every else
                  ' (and %s in the minute after %s)' % (many, time.strftime('%H:%M', time.localtime(at))))
    store.add_event(kind, words, level, who=who)
    return True


def who_said(name):
    \"\"\"A name as somebody typed it, fit for an event's who (1.0.357): no line breaks or other
    control characters, 190 characters at most.\"\"\"
    return re.sub(r'[\\x00-\\x1f\\x7f]+', ' ', str(name or '')).strip()[:190]


def words_short(v, most=120):
    \"\"\"A value said in an event (1.0.357): on one line, cut to `most` characters.\"\"\"
    if isinstance(v, (list, tuple)):
        v = ', '.join(str(x) for x in v)
    v = re.sub(r'\\s+', ' ', str('' if v is None else v)).strip()
    return v if len(v) <= most else v[:most - 1] + '…'


def names_said(names, most=20):
    \"\"\"The first `most` names, and how many more (1.0.357).\"\"\"
    names = [str(n) for n in names]
    return ', '.join(names[:most]) + (' and %d more' % (len(names) - most) if len(names) > most else '')


ROW_SAME = ('id', 'created', 'last_seen', 'position', 'secret_set', 'secret_lost', 'bind_pw_set',
            'bind_pw_lost', 'ca_says', 'ca_list', 'ip_hosts', 'alias_tokens')


def row_changes(old, new, secret=None):
    \"\"\"What a save changed in a row (1.0.357): "field old -> new" for each plain field; for a
    secret (`secret`: field -> the words saying it changed) only that - never its value.\"\"\"
    secret = secret or {}
    old, new = old or {}, new or {}
    out = []
    for k in sorted(set(old) | set(new)):
        if k in ROW_SAME or k.startswith('_'):
            continue
        a, b = old.get(k), new.get(k)
        if a == b or (a in (None, '', []) and b in (None, '', [])):
            continue
        if k in secret:
            out.append(secret[k])
        else:
            out.append('%s %s -> %s' % (k, words_short(a, 60) or '(empty)', words_short(b, 60) or '(empty)'))
    return out


# Asked for by a person, not by the page on its own (1.0.357): a refused GET of one of these is
# written down; the lists, counts and states the pages ask every few seconds are not - a role that
# may not see them would write an event a minute for as long as the page stays open.
REFUSAL_VIEWS = frozenset(('/api/token', '/api/export', '/api/log', '/api/radius/row',
                           '/api/mailq/one', '/api/db/download', '/api/rbackup/download'))


def refusal_note(h, method, path, status, why):
    \"\"\"A refused request in the events (1.0.357): who, what, from where and why - a 'warn', at most
    once a minute per person and thing (event_sparing). Never in the way of the answer.\"\"\"
    try:
        if method == 'GET' and path not in REFUSAL_VIEWS:
            return
        b = getattr(h, '_body', None)
        if b is None and method == 'POST':
            try:
                b = h.body()        # refused before it was read: read now, to say what was asked
            except Exception:                           # noqa: BLE001
                b = {}
        b = b if isinstance(b, dict) else {}
        args = getattr(h, 'args', None) or {}
        portal = path.startswith('/api/portal')
        who, signed = '', False
        token = str(h.headers.get('X-Otp-Session') or '')
        if token:
            idle = (int(CONFIG.get('portal_session_min') or 15) if portal else
                    int(CONFIG.get('session_idle_min') or 120)) * 60
            s = h.store.session_get(token, 'portal' if portal else 'admin', idle, touch=False)
            if s:
                who, signed = who_said(s.get('name')), True
        if not who:
            who = who_said(b.get('name') or b.get('user') or '')       # the name a sign-in tried
        what = '%s %s' % (method, path)
        act = words_short(b.get('action') or args.get('action') or '', 40)
        if act:
            what += ' ' + act
        of = words_short(b.get('name') or args.get('name') or '', 120) if signed and not portal else ''
        if of:
            what += ' of ' + of
        kind = 'enrolment' if portal else ('sign-ins' if path.startswith('/api/auth/') else 'security')
        event_sparing(h.store, kind, ('refused', who or h.client_ip(), what, status),
                      '%s was refused %s from %s: %s' % (who or 'somebody not signed in', what,
                                                          h.client_ip(), words_short(why, 300)),
                      'warn', who=who)
    except Exception as e:                              # noqa: BLE001
        log('a refusal could not be written down: %s' % e, 'warn')


# Each node's answer to a test asked of every node, written down once - when the page first fetches
# it (1.0.357). In this process's memory: a page behind a balancer may fetch it from both nodes.
ASK_SAID = set()
ASK_SAID_LOCK = threading.Lock()


def ask_results_said(h, s, what, ident, nodes, kind='settings'):
    for n, got in sorted((nodes or {}).items()):
        if not isinstance(got, dict) or not ident:
            continue
        with ASK_SAID_LOCK:
            if (what, ident, n) in ASK_SAID:
                continue
            if len(ASK_SAID) > 5000:
                ASK_SAID.clear()
            ASK_SAID.add((what, ident, n))
        ok = bool(got.get('ok'))
        h.store.add_event(kind, '%s tested %s on %s: %s' % (
            s['name'], what, n, 'it works' if ok else 'it failed - %s' % words_short(
                got.get('error') or got.get('said') or 'nothing answered', 200)),
            'info' if ok else 'warn', who=s['name'])
    return nodes
"""),
    # ---- refusals: one place, for every route ---------------------------------------------------
    ("""        except ApiError as e:
            # What went wrong in detail - a domain controller's name, a bind""",
     """        except ApiError as e:
            # A refusal written down (1.0.357): a role, a switch, high security, too many tries.
            if e.status in (403, 429) or 'high security is on' in str(e):
                refusal_note(self, method, path, e.status, str(e))
            # What went wrong in detail - a domain controller's name, a bind"""),
    ("""        except (ValueError, BadSetting, RadiusError) as e:
            said = str(e)
""", """        except (ValueError, BadSetting, RadiusError) as e:
            said = str(e)
            if 'high security is on' in said:
                refusal_note(self, method, path, 400, said)     # (1.0.357)
"""),
    # ---- failed sign-ins: who= the name tried -----------------------------------------------------
    ("""        h.store.add_event('sign-ins', 'the directory did not sign %s in from %s: %s'
                          % (name, h.client_ip(), said.get('said') or '?'), 'warn')""",
     """        h.store.add_event('sign-ins', 'the directory did not sign %s in from %s: %s'
                          % (name, h.client_ip(), said.get('said') or '?'), 'warn',
                          who=who_said(name))                   # the name tried (1.0.357)"""),
    ("""                          'role here holds them (from %s)' % (said['name'], h.client_ip()), 'warn')""",
     """                          'role here holds them (from %s)' % (said['name'], h.client_ip()), 'warn',
                          who=who_said(said['name']))           # (1.0.357)"""),
    ("""        h.store.add_event('sign-ins', 'the directory signed %s in, refused here: %s'
                          % (name, bad), 'warn')""",
     """        h.store.add_event('sign-ins', 'the directory signed %s in, refused here: %s'
                          % (name, bad), 'warn', who=who_said(name))      # (1.0.357)"""),
    ("""                              '%s (was %s)' % (name, entry['dn'], acc['dn']), 'warn')""",
     """                              '%s (was %s)' % (name, entry['dn'], acc['dn']), 'warn',
                              who=who_said(name))               # signing in (1.0.357)"""),
    ("""            h.store.add_event('sign-ins', '%s could not sign in from %s: %s'
                              % (name, h.client_ip(), e), 'warn')""",
     """            h.store.add_event('sign-ins', '%s could not sign in from %s: %s'
                              % (name, h.client_ip(), e), 'warn', who=who_said(name))   # (1.0.357)"""),
    ("""        h.store.add_event('sign-ins', 'a wrong password for %s from %s'
                          % (name or '(nobody)', h.client_ip()), 'warn')""",
     """        h.store.add_event('sign-ins', 'a wrong password for %s from %s'
                          % (name or '(nobody)', h.client_ip()), 'warn', who=who_said(name))   # (1.0.357)"""),
    ("""        h.store.add_event('sign-ins', '%s, switched off, tried to sign in from %s'
                          % (ok['name'], h.client_ip()), 'warn')""",
     """        h.store.add_event('sign-ins', '%s, switched off, tried to sign in from %s'
                          % (ok['name'], h.client_ip()), 'warn', who=who_said(ok['name']))     # (1.0.357)"""),
    # ---- signing out --------------------------------------------------------------------------------
    ("""def _logout(h):
    token = h.headers.get('X-Otp-Session')
    h.store.session_end(token)
    set_cols_editing(token, False)
    return {}
""", """def _logout(h):
    token = h.headers.get('X-Otp-Session')
    # Who signed out, written down (1.0.357) - read before the sign-in is gone.
    row = h.store.db.row('SELECT name FROM sessions WHERE token_hash = ? AND kind = ?', (
        hashlib.sha256(str(token).encode()).hexdigest(), 'admin')) if token else None
    h.store.session_end(token)
    set_cols_editing(token, False)
    if row:
        h.store.add_event('sign-ins', '%s signed out from %s' % (row['name'], h.client_ip()),
                          who=row['name'])
    return {}


# What a layout of the columns holds, in words (1.0.357).
COLS_PARTS = (('w', 'widths'), ('o', 'order'), ('h', 'hidden'), ('v', 'shown'), ('s', 'empty columns'))


def cols_said(store, who, was, now):
    \"\"\"The tables whose columns somebody changed, each at most once a minute (1.0.357): the page
    saves on every column let go of.\"\"\"
    for table in sorted(set(was or {}) | set(now or {}))[:20]:
        a, b = odict((was or {}).get(table)), odict((now or {}).get(table))
        what = [words for k, words in COLS_PARTS if a.get(k) != b.get(k)]
        if not what:
            continue
        event_sparing(store, 'accounts', ('cols', who, table), '%s changed the columns of the table '
                      '%s: %s' % (who, words_short(table, 80), ', '.join(what) if b else
                                  'put back as it comes'), who=who)
"""),
    ("""    if 'edit' in b:
        set_cols_editing(token, bool(b.get('edit')))
        if 'cols' not in b:""",
     """    if 'edit' in b:
        was_on = cols_editing(token)
        set_cols_editing(token, bool(b.get('edit')))
        if was_on != cols_editing(token):
            h.store.add_event('accounts', '%s switched editing the columns %s' % (
                s['name'], 'on' if cols_editing(token) else 'off'), who=s['name'])     # (1.0.357)
        if 'cols' not in b:"""),
    ("""    try:
        kept = h.store.put_user_cols(s['name'], {} if reset else odict(b.get('cols')))
    except ValueError as e:
        raise ApiError(400, str(e))
    if reset:""",
     """    was = h.store.user_cols(s['name'])
    try:
        kept = h.store.put_user_cols(s['name'], {} if reset else odict(b.get('cols')))
    except ValueError as e:
        raise ApiError(400, str(e))
    if not reset:
        cols_said(h.store, s['name'], was, kept)        # (1.0.357)
    if reset:"""),
    # ---- own password, own choices ----------------------------------------------------------------
    ("""    if not password_ok(str(b.get('old') or ''), acc.get('pw')):
        h.failed(key)
        raise ApiError(400, 'the password you have now is not right')""",
     """    if not password_ok(str(b.get('old') or ''), acc.get('pw')):
        h.failed(key)
        # Written down (1.0.357), at most once a minute.
        event_sparing(h.store, 'accounts', ('password-wrong', acc['name']), '%s typed a wrong '
                      'current password changing their own password, from %s'
                      % (acc['name'], h.client_ip()), 'warn', who=acc['name'])
        raise ApiError(400, 'the password you have now is not right')"""),
    ("""    acc = s['account']
    prefs = json_obj(acc.get('prefs')) or {}
    b = h.body()
    if 'lang' in b:""",
     """    acc = s['account']
    prefs = json_obj(acc.get('prefs')) or {}
    was = dict(prefs)
    b = h.body()
    if 'lang' in b:"""),
    ("""    h.store.set_account(acc['name'], prefs=json.dumps(prefs))
    return {'prefs': prefs}""",
     """    h.store.set_account(acc['name'], prefs=json.dumps(prefs))
    # What changed, each choice at most once a minute (1.0.357).
    for k in sorted(set(was) | set(prefs)):
        if was.get(k) != prefs.get(k):
            event_sparing(h.store, 'accounts', ('prefs', acc['name'], k), '%s changed their own %s: '
                          '%s -> %s' % (acc['name'], {'lang': 'language of the pages',
                                                      'hload': 'look of the performance meter',
                                                      'hpanel': 'panel of the performance meter'}
                                        .get(k, k), words_short(was.get(k), 40) or '(as it comes)',
                                        words_short(prefs.get(k), 40) or '(as it comes)'),
                          who=acc['name'])
    return {'prefs': prefs}"""),
    # ---- a token opened, each time ------------------------------------------------------------------
    ("""    if tok:
        token_look_note(h.store, s['name'], name, '%(who)s opened the token of %(name)s')""",
     """    if tok:
        # Each time (1.0.357; once in ten minutes before): the page opens it only when asked.
        h.store.add_event('tokens', '%s opened the token of %s' % (s['name'], name), who=s['name'])"""),
    # ---- the code now: every look ------------------------------------------------------------------
    ("""        # Written down whatever the page says (1.0.44): once per person and
        # token in five minutes, so the page asking for the next code every
        # half minute does not fill the events.
        seen_key = (who, name)
        with CODE_NOW_LOCK:
            last = CODE_NOW_SEEN.get(seen_key, 0)
            if b.get('first') or now - last > 300:
                CODE_NOW_SEEN[seen_key] = now
                fresh = True
            else:
                fresh = False
            if len(CODE_NOW_SEEN) > 2000:
                CODE_NOW_SEEN.clear()
        if fresh:
            h.store.add_event('tokens', '%s looked at the code the token of %s shows now'
                              % (who, name), 'warn', who=who)""",
     """        # Every look written down (1.0.357; once in five minutes before) - the next code the open
        # window asks for each half minute too: each is a code that signs that person in.
        h.store.add_event('tokens', '%s looked at the code the token of %s shows now%s'
                          % (who, name, '' if b.get('first') else ' (the next one, its window still open)'),
                          'warn', who=who)"""),
    # ---- a note: what it says now -------------------------------------------------------------------
    ("""        h.store.add_event('tokens', '%s changed the note of %s' % (who, name), who=who)""",
     """        h.store.add_event('tokens', '%s changed the note of %s: %s' % (
            who, name, words_short(b.get('note'), 120) or '(emptied)'), who=who)      # its words (1.0.357)"""),
    # ---- a code tried: every one --------------------------------------------------------------------
    ("""        token_look_note(h.store, who, name, '%(who)s tried a code of the token of %(name)s: '
                        + ('right' if ok else 'wrong'), every=60)""",
     """        # Every one (1.0.357; once a minute before) - never the code.
        h.store.add_event('tokens', '%s tried a code of the token of %s: %s' % (
            who, name, 'right' if ok else 'wrong'), who=who)"""),
    # ---- many tokens' note ---------------------------------------------------------------------------
    ("""        h.store.add_event('tokens', '%s %s %d token(s) at once%s%s' % (
            who, words, len(done), (' - %d left as they were' % len(skipped)) if skipped else '',
            (', %d refused' % len(failed)) if failed else ''),""",
     """        h.store.add_event('tokens', '%s %s %d token(s) at once%s%s%s' % (
            who, words, len(done), (' - %d left as they were' % len(skipped)) if skipped else '',
            (', %d refused' % len(failed)) if failed else '',
            # The note's words (1.0.357).
            (' (%s: %s)' % ('set to' if how == 'set' else 'added', words_short(text, 120) or '(nothing)'))
            if act == 'note' else ''),"""),
    # ---- tokens imported: which ----------------------------------------------------------------------
    ("""        h.store.add_event('tokens', '%s restored %d token(s) from a backup' % (
            s['name'], len([o for o in out if str(o['said']).startswith('restored')])),
            'warn', who=s['name'])""",
     """        back = [o['name'] for o in out if str(o['said']).startswith('restored')]
        h.store.add_event('tokens', '%s restored %d token(s) from a backup%s' % (
            s['name'], len(back), (': ' + names_said(back)) if back else ''),      # which (1.0.357)
            'warn', who=s['name'])"""),
    ("""    h.store.add_event('tokens', '%s imported %d token file(s)' % (s['name'], len(out)),
                      who=s['name'])""",
     """    took = [o['name'] for o in out if str(o['said']).startswith('imported')]
    h.store.add_event('tokens', '%s imported %d token file(s)%s' % (
        s['name'], len(out), ('; imported: ' + names_said(took)) if took else ''),      # which (1.0.357)
        who=s['name'])"""),
    # ---- clients, realms, directories: what a save changed ----------------------------------------------
    ("""        c = b.get('client') or {}
        ident = h.store.client_save(c, s['name'])
        h.store.add_event('clients', '%s saved the RADIUS client %s (%s)' % (
            s['name'], c.get('name'), c.get('address')), who=s['name'])""",
     """        c = b.get('client') or {}
        old = next((x for x in h.store.clients(with_secret=True) if c.get('id') and
                    str(x['id']) == str(c.get('id'))), None)
        ident = h.store.client_save(c, s['name'])
        # What changed (1.0.357) - of the secret, only that it did.
        new = next((x for x in h.store.clients(with_secret=True) if str(x['id']) == str(ident)), None)
        what = row_changes(old, new, {'secret': 'the shared secret was changed'}) if old else []
        h.store.add_event('clients', '%s %s the RADIUS client %s (%s)%s' % (
            s['name'], 'saved' if old else 'made', c.get('name'), c.get('address'),
            (': ' + '; '.join(what)) if what else ('' if not old else ': nothing changed')),
            who=s['name'])"""),
    ("""        before = {x['name'] for x in h.store.realms()}
        ident = h.store.realm_save(r, s['name'], absorb=absorb)
        gone = sorted(before - {x['name'] for x in h.store.realms()} - {r.get('name')})
        h.store.add_event('realms', '%s saved the realm %s%s' % (
            s['name'], r.get('name'), ('; taken into it: %s - their suffixes are its own now, '
                                       'their groups follow its own' % ', '.join(gone))
            if gone else ''), 'warn' if gone else 'info', who=s['name'])""",
     """        before = {x['name'] for x in h.store.realms()}
        old = next((x for x in h.store.realms() if r.get('id') and str(x['id']) == str(r.get('id'))),
                   None)
        ident = h.store.realm_save(r, s['name'], absorb=absorb)
        gone = sorted(before - {x['name'] for x in h.store.realms()} - {r.get('name')})
        # What changed (1.0.357).
        what = row_changes(old, next((x for x in h.store.realms() if str(x['id']) == str(ident)), None)) \\
            if old else []
        h.store.add_event('realms', '%s %s the realm %s%s%s' % (
            s['name'], 'saved' if old else 'made', r.get('name'),
            (': ' + '; '.join(what)) if what else ('' if not old else ': nothing changed'),
            ('; taken into it: %s - their suffixes are its own now, '
             'their groups follow its own' % ', '.join(gone))
            if gone else ''), 'warn' if gone else 'info', who=s['name'])"""),
    ("""            one = b.get('directory') or {}
            ident = h.store.directory_save(one, s['name'])
            h.store.add_event('directories', '%s saved the directory %s' % (
                s['name'], one.get('name')), who=s['name'])""",
     """            one = b.get('directory') or {}
            old = next((x for x in h.store.directories(with_secret=True) if one.get('id') and
                        str(x['id']) == str(one.get('id'))), None)
            ident = h.store.directory_save(one, s['name'])
            # What changed (1.0.357) - of the bind password and the authorities, only that they did.
            new = next((x for x in h.store.directories(with_secret=True) if str(x['id']) == str(ident)), None)
            what = row_changes(old, new, {'bind_pw': 'the bind password was changed',
                                          'ca': 'the certificate authorities were changed'}) if old else []
            h.store.add_event('directories', '%s %s the directory %s%s' % (
                s['name'], 'saved' if old else 'made', one.get('name'),
                (': ' + '; '.join(what)) if what else ('' if not old else ': nothing changed')),
                who=s['name'])"""),
    # ---- a person in the directory --------------------------------------------------------------------
    ("""        acc = h.store.account(who) if b.get('kind') == 'account' else None
        tok = h.store.token(who) if b.get('kind') != 'account' else None
        return {'entry': entry,""",
     """        acc = h.store.account(who) if b.get('kind') == 'account' else None
        tok = h.store.token(who) if b.get('kind') != 'account' else None
        # Personal data looked at (1.0.357).
        me_ = h.me('tokenadmin')['name']
        h.store.add_event('directories', '%s looked at %s in the directory %s%s' % (
            me_, words_short(who, 120), ad.name, '' if entry else ' (nobody by that name)'), who=me_)
        return {'entry': entry,"""),
    ("""    if act == 'people':
        # People in the directory of a realm whose names hold what is typed -
        # what the boxes offer while somebody types a name (1.0.19).
        h.me('tokenadmin')
        like = str(b.get('like') or '').strip()""",
     """    if act == 'people':
        # People in the directory of a realm whose names hold what is typed -
        # what the boxes offer while somebody types a name (1.0.19).
        me_ = h.me('tokenadmin')['name']
        like = str(b.get('like') or '').strip()
        # Written down at most once a minute per person and box (1.0.357): asked at every letter.
        event_sparing(h.store, 'directories', ('people', me_, str(b.get('directory') or b.get('realm') or '')),
                      '%s looked up people in the directory%s: "%s"' % (
                          me_, (' ' + words_short(b.get('directory'), 60)) if b.get('directory') else
                          (' of the realm ' + words_short(b.get('realm'), 60)) if b.get('realm') else '',
                          words_short(like, 60)), who=me_)"""),
    ("""        h.store.add_event('accounts', '%s tried the directory sign-in of %s: %s' % (
            who, user[:120], 'it would sign in' if said.get('ok') else 'refused'), who=who)
        return {'tried': said}
    h.me('tokenadmin')""",
     """        h.store.add_event('accounts', '%s tried the directory sign-in of %s: %s' % (
            who, user[:120], 'it would sign in' if said.get('ok') else 'refused'), who=who)
        return {'tried': said}
    me_ = h.me('tokenadmin')['name']"""),
    ("""        try:
            return {'policy': dir_policy_read(h.store, ad)}
        except LdapUnreachable as e:""",
     """        try:
            got = {'policy': dir_policy_read(h.store, ad)}
            h.store.add_event('directories', '%s read the password policy of the directory %s' % (
                s['name'], ad.name), who=s['name'])     # (1.0.357)
            return got
        except LdapUnreachable as e:"""),
    ("""        return node_ask(h.d, 'dircheck', {'name': str(b.get('name') or '')}, h.me()['name'])
    if act == 'result':
        return {'nodes': node_ask_results(h.store, 'dircheck', str(b.get('id') or ''))}""",
     """        got = node_ask(h.d, 'dircheck', {'name': str(b.get('name') or '')}, h.me()['name'])
        h.store.add_event('directories', '%s tested the directory %s from every node' % (
            me_, words_short(b.get('name'), 80)), who=me_)        # (1.0.357)
        return got
    if act == 'result':
        # Each node's answer written down once (1.0.357).
        return {'nodes': ask_results_said(h, {'name': me_}, 'the directory', str(b.get('id') or ''),
                                          node_ask_results(h.store, 'dircheck', str(b.get('id') or '')),
                                          'directories')}"""),
    ("""    if act == 'check':
        return {'check': ad.check()}
    if act == 'groups':
        groups = ad.find_groups(str(b.get('like') or ''), limit=5000)
        return {'groups': groups, 'capped': len(groups) >= 5000}""",
     """    if act == 'check':
        got = ad.check()
        # Written down (1.0.357).
        h.store.add_event('directories', '%s tested the directory %s from %s: %s' % (
            me_, ad.name, node_name(), '%d of %d server(s) answer as they should' % (
                len([x for x in got.get('servers') or [] if x.get('ok')]), len(got.get('servers') or []))),
            'info' if got.get('ok') else 'warn', who=me_)
        return {'check': got}
    if act == 'groups':
        groups = ad.find_groups(str(b.get('like') or ''), limit=5000)
        # At most once a minute per person and directory (1.0.357): asked as a name is typed.
        event_sparing(h.store, 'directories', ('groups', me_, ad.name), '%s looked up groups in the '
                      'directory %s: "%s" (%d found)' % (me_, ad.name, words_short(b.get('like'), 60),
                                                        len(groups)), who=me_)
        return {'groups': groups, 'capped': len(groups) >= 5000}"""),
    ("""        entry = ad.find_user(who, how)
        groups = ad.groups_of(entry, True) if entry else []
        return {'entry': entry, 'groups': [cn for _, cn in groups],""",
     """        entry = ad.find_user(who, how)
        groups = ad.groups_of(entry, True) if entry else []
        # Personal data looked at (1.0.357).
        h.store.add_event('directories', '%s looked up %s in the directory %s%s' % (
            me_, words_short(who, 120), ad.name, '' if entry else ' (nobody by that name)'), who=me_)
        return {'entry': entry, 'groups': [cn for _, cn in groups],"""),
    # ---- RADIUS tests ----------------------------------------------------------------------------------
    ("""        got = radtest_elsewhere(h.store, node, s['name'], h.client_ip(), b)
        if not (isinstance(got, dict) and got.get('result') in ('accept', 'challenge')):
            h.failed(rkey)
        return got""",
     """        try:
            got = radtest_elsewhere(h.store, node, s['name'], h.client_ip(), b)
        except Exception as e:
            radtest_said(h, s, b, node, err=e)          # (1.0.357)
            raise
        radtest_said(h, s, b, node, got)
        if not (isinstance(got, dict) and got.get('result') in ('accept', 'challenge')):
            h.failed(rkey)
        return got"""),
    ("""    got = radtest_do(h.store, h.d, s['name'], h.client_ip(), b)
    # The first step of a mail or SMS token is a challenge, not a wrong""",
     """    try:
        got = radtest_do(h.store, h.d, s['name'], h.client_ip(), b)
    except Exception as e:
        radtest_said(h, s, b, node_name(), err=e)       # (1.0.357)
        raise
    radtest_said(h, s, b, node_name(), got)
    # The first step of a mail or SMS token is a challenge, not a wrong"""),
    ("""def radtest_do(store, daemon, by, src, b):""",
     """def radtest_said(h, s, b, node, got=None, err=None):
    \"\"\"A RADIUS test in the events (1.0.357): who tried which name, on which node, how, and what came
    of it - never the password or the code.\"\"\"
    if str(b.get('how') or 'udp') == 'direct':
        way = 'straight to the checks'
    else:
        way = 'over RADIUS to %s' % words_short(b.get('server') or '127.0.0.1', 80)
        if b.get('port'):
            way += ':%s' % words_short(b.get('port'), 6)
    if err is not None:
        said, level = 'it could not be made - %s' % words_short(err, 200), 'warn'
    else:
        got = got if isinstance(got, dict) else {}
        why = got.get('reason') or got.get('message') or ''
        said = '%s%s' % (got.get('result') or '?', (' - ' + words_short(why, 160)) if why else '')
        level = 'info'
    h.store.add_event('radius', '%s tested a sign-in of %s on %s, %s%s: %s' % (
        s['name'], words_short(b.get('user'), 120) or '(no name)', node, way,
        ' (the answer to a challenge)' if b.get('state') else '', said), level, who=s['name'])


def radtest_do(store, daemon, by, src, b):"""),
    # ---- isemon tests ---------------------------------------------------------------------------------
    ("""    act = str(b.get('action') or '')
    if act == 'result':
        return {'nodes': node_ask_results(h.store, 'isemon', str(b.get('id') or ''))}""",
     """    act = str(b.get('action') or '')
    if act == 'result':
        # Each node's answer written down once (1.0.357).
        return {'nodes': ask_results_said(h, s, 'a line to isemon', str(b.get('id') or ''),
                                          node_ask_results(h.store, 'isemon', str(b.get('id') or '')))}"""),
    ("""    return node_ask(h.d, 'isemon', {'by': s['name'], 'only': str(b.get('node') or ''),
                                    'as_user': who, 'ok': bool(b.get('ok', True))}, s['name'])""",
     """    got = node_ask(h.d, 'isemon', {'by': s['name'], 'only': str(b.get('node') or ''),
                                   'as_user': who, 'ok': bool(b.get('ok', True))}, s['name'])
    h.store.add_event('settings', '%s sent a test line to isemon from %s%s' % (
        s['name'], str(b.get('node') or '') or 'every node', (' as a %s sign-in of %s' % (
            'right' if b.get('ok', True) else 'wrong', who)) if who else ''), who=s['name'])     # (1.0.357)
    return got"""),
    ("""    if act == 'tls_result':
        return {'nodes': node_ask_results(store, 'isemon_tls', str(b.get('id') or '')),
                'tls': isemon_tls_view(store)}""",
     """    if act == 'tls_result':
        # Each node's answer written down once (1.0.357).
        return {'nodes': ask_results_said(h, s, 'TLS to isemon', str(b.get('id') or ''),
                                          node_ask_results(store, 'isemon_tls', str(b.get('id') or ''))),
                'tls': isemon_tls_view(store)}"""),
    ("""        host, port = _isemon_tls_target(b)
        return node_ask(h.d, 'isemon_tls', {'host': host, 'port': port, 'ca_source': src,
                                            'ca_pem': pem if src == 'given' else '',
                                            'verify': bool(b.get('verify', True)),
                                            'mtls': bool(b.get('mtls'))}, s['name'])""",
     """        host, port = _isemon_tls_target(b)
        got = node_ask(h.d, 'isemon_tls', {'host': host, 'port': port, 'ca_source': src,
                                           'ca_pem': pem if src == 'given' else '',
                                           'verify': bool(b.get('verify', True)),
                                           'mtls': bool(b.get('mtls'))}, s['name'])
        store.add_event('settings', '%s tried TLS to isemon at %s:%d from every node' % (
            s['name'], host, port), who=s['name'])     # (1.0.357)
        return got"""),
    # ---- an account's role: from what to what ---------------------------------------------------------
    ("""        h.store.add_event('accounts', '%s made %s %s' % (who, name,
                                                         ROLE_WORDS.get(b.get('role'))), who=who)""",
     """        h.store.add_event('accounts', '%s made %s %s (was %s)' % (
            who, name, ROLE_WORDS.get(b.get('role')), ROLE_WORDS.get(acc.get('role'), acc.get('role'))),
            'warn' if 'fulladmin' in (b.get('role'), acc.get('role')) else 'info', who=who)   # (1.0.357)"""),
    # ---- mail: a person's address from the directory, the gateway's certificates -------------------------
    ("""        h.me('tokenadmin')
        who = str(b.get('user') or '').strip()
        realm = h.store.realm_for(who)
        ad = h.d.dirs.get(str((realm or {}).get('directory') or '').lower())
        if not ad:
            return {'mail': '', 'display': ''}""",
     """        me_ = h.me('tokenadmin')['name']
        who = str(b.get('user') or '').strip()
        realm = h.store.realm_for(who)
        ad = h.d.dirs.get(str((realm or {}).get('directory') or '').lower())
        if not ad:
            return {'mail': '', 'display': ''}
        # Personal data looked at (1.0.357): once a minute per person asked about - the box asks
        # again as it is left.
        event_sparing(h.store, 'directories', ('mail_of', me_, who.lower()), '%s looked up the mail '
                      'address and mobile number of %s in the directory %s' % (
                          me_, words_short(who, 120), ad.name), who=me_)"""),
    ("""        try:
            pem = tel_peer_chain()
        except SmsError as e:
            raise ApiError(502, str(e))
        return {'pem': pem, 'certs': describe_certificates(pem)}""",
     """        try:
            pem = tel_peer_chain()
        except SmsError as e:
            raise ApiError(502, str(e))
        certs = describe_certificates(pem)
        me_ = h.me('fulladmin')['name']
        h.store.add_event('settings', '%s fetched the certificates the SMS gateway shows (%d)' % (
            me_, len(certs or [])), who=me_)           # (1.0.357)
        return {'pem': pem, 'certs': certs}"""),
    # ---- the service's log, the configuration ------------------------------------------------------------
    ("""def _log(h):
    h.me('fulladmin')
    return {'lines': log_tail(h.num('lines', 400, 10, 5000)), 'file': str(LOG_DIR / 'otp.log')}""",
     """def _log(h):
    s = h.me('fulladmin')
    n = h.num('lines', 400, 10, 5000)
    # Each read (1.0.357): the page asks only when Read is pressed.
    h.store.add_event('settings', '%s read the last %d lines of the log of the service' % (s['name'], n),
                      who=s['name'])
    return {'lines': log_tail(n), 'file': str(LOG_DIR / 'otp.log')}"""),
    ("""        return {'bundle': bundle_lock({'config': out}, phrase, kind=CONFIG_BUNDLE_KIND),
                'passphrase': phrase}
    return {'config': out}""",
     """        return {'bundle': bundle_lock({'config': out}, phrase, kind=CONFIG_BUNDLE_KIND),
                'passphrase': phrase}
    h.store.add_event('settings', '%s exported the configuration (without the secrets)' % s['name'],
                      who=s['name'])                    # (1.0.357)
    return {'config': out}"""),
    # ---- the database: tidied, a dump, a try ----------------------------------------------------------
    ("""    if act == 'tidy':
        return {'message': 'tidied: %s' % h.store.tidy()}""",
     """    if act == 'tidy':
        got = h.store.tidy()
        # What was deleted - events among it (1.0.357).
        h.store.add_event('settings', '%s tidied the database: %s' % (s['name'], ', '.join(
            '%d row(s) of %s' % (n, t) for t, n in sorted(got.items())) or 'nothing kept long enough to go'),
            'warn' if got.get('events') else 'info', who=s['name'])
        return {'message': 'tidied: %s' % got}"""),
    ("""        try:
            out = make_dump(h.store, 'by-hand')
        except ValueError as e:
            raise ApiError(400, str(e))
        return {'name': out.name, 'bytes': out.stat().st_size,""",
     """        try:
            out = make_dump(h.store, 'by-hand')
        except ValueError as e:
            raise ApiError(400, str(e))
        h.store.add_event('backups', '%s made a dump of the database: %s (%d bytes)' % (
            s['name'], out.name, out.stat().st_size), who=s['name'])      # (1.0.357)
        return {'name': out.name, 'bytes': out.stat().st_size,"""),
    ("""            if act == 'try':
                got = db_try(c)
                got['in_use'] = db_same_place(h.store, c)""",
     """            if act == 'try':
                got = db_try(c)
                # Written down (1.0.357) - where, never the password.
                h.store.add_event('settings', '%s tried %s at %s: %s' % (
                    s['name'], words, db_where(c), 'it answers%s' % ('' if got.get('writable') else
                                                                    ' - ' + words_short(got.get('trouble'), 200))
                    if got.get('reached') else 'not reached - %s' % words_short(got.get('trouble'), 200)),
                    'info' if got.get('reached') and got.get('writable') else 'warn', who=s['name'])
                got['in_use'] = db_same_place(h.store, c)"""),
    # ---- upgrades: hidden, forgotten -----------------------------------------------------------------
    ("""            if plan:
                h.store.set_meta('upgrade:seen', str(plan.get('id') or plan.get('at')))
            return _upgrade_view(h)""",
     """            if plan:
                h.store.set_meta('upgrade:seen', str(plan.get('id') or plan.get('at')))
                h.store.add_event('settings', '%s hid the result of the last upgrade' % s['name'],
                                  who=s['name'])        # (1.0.357)
            return _upgrade_view(h)"""),
    ("""            h.store.db.run("DELETE FROM meta WHERE k = 'upgrade:pkg'")
            return dict(_upgrade_view(h), message='the package is forgotten')""",
     """            h.store.db.run("DELETE FROM meta WHERE k = 'upgrade:pkg'")
            h.store.add_event('settings', '%s threw away the package fetched for an upgrade' % s['name'],
                              who=s['name'])            # (1.0.357)
            return dict(_upgrade_view(h), message='the package is forgotten')"""),
    # ---- web: a certificate request thrown away, nginx asked again ---------------------------------------
    ("""        prof.pop('pending_key', None)
        prof.pop('csr', None)
        tls_save(store, target, prof, who)
        return {'message': 'the request and its waiting key are gone', 'tls': tls_view(prof)}""",
     """        had = bool(prof.get('csr') or prof.get('pending_key'))
        prof.pop('pending_key', None)
        prof.pop('csr', None)
        tls_save(store, target, prof, who)
        store.add_event('settings', '%s threw away the certificate request%s of %s and its waiting key' % (
            who, '' if had else ' (there was none)', words), who=who)        # (1.0.357)
        return {'message': 'the request and its waiting key are gone', 'tls': tls_view(prof)}"""),
    ("""        store.set_meta('web:retry:' + node, str(time.time()))
        return {'message': '%s tries again within a few seconds' % node}""",
     """        store.set_meta('web:retry:' + node, str(time.time()))
        store.add_event('settings', '%s asked %s to put in the settings of its web server again' % (
            who, node), who=who)                        # (1.0.357)
        return {'message': '%s tries again within a few seconds' % node}"""),
    # ---- the firewall: which rule went --------------------------------------------------------------
    ("""        rules = [x for x in c.get('rules') or [] if x.get('id') != b.get('id')]
        fw_set(store, who, rules=rules)
        store.add_event('settings', '%s took a firewall rule away' % who, 'warn', who=who)""",
     """        rules = [x for x in c.get('rules') or [] if x.get('id') != b.get('id')]
        r = next((x for x in c.get('rules') or [] if x.get('id') == b.get('id')), None)
        fw_set(store, who, rules=rules)
        # Which one (1.0.357), as an added one is said.
        store.add_event('settings', '%s took a firewall rule away%s' % (who, (': %s %s%s%s (%s)' % (
            r.get('action'), r.get('proto'), ' ' + r['port'] if r.get('port') else '',
            ' from ' + r['source'] if r.get('source') else '', r.get('scope'))) if r else ' (none had that id)'),
            'warn', who=who)"""),
    # ---- the enrolment pages: signed out, a code sent, a confirm that failed -------------------------------
    ("""def _portal_logout(h):
    h.store.session_end(h.headers.get('X-Otp-Session'))
    return {}""",
     """def _portal_logout(h):
    token = h.headers.get('X-Otp-Session')
    # Who signed out, written down (1.0.357) - read before the sign-in is gone.
    row = h.store.db.row('SELECT name FROM sessions WHERE token_hash = ? AND kind = ?', (
        hashlib.sha256(str(token).encode()).hexdigest(), 'portal')) if token else None
    h.store.session_end(token)
    if row:
        h.store.add_event('enrolment', '%s signed out of the enrolment pages from %s' % (
            row['name'], h.client_ip()), who=row['name'])
    return {}"""),
    ("""    portal_data_set(h, s, old={'code': code_hash(s['name'], code), 'mark': portal_token_mark(tok),
                                   'mark2': portal_token_mark2(tok),
                               'exp': time.time() + int(CONFIG.get('code_ttl_s') or 300)})
    return {'sent_to': dest_masked(kind, tok.get('dest'))}""",
     """    portal_data_set(h, s, old={'code': code_hash(s['name'], code), 'mark': portal_token_mark(tok),
                                   'mark2': portal_token_mark2(tok),
                               'exp': time.time() + int(CONFIG.get('code_ttl_s') or 300)})
    # Sent, written down (1.0.357) - where, as the page says it; never the code.
    h.store.add_event('enrolment', '%s had a code sent by %s to %s, to replace their token' % (
        s['name'], 'mail' if kind == 'mail' else 'SMS', dest_masked(kind, tok.get('dest'))), who=s['name'])
    return {'sent_to': dest_masked(kind, tok.get('dest'))}"""),
    ("""    if ok:
        h.store.add_event('enrolment', '%s confirmed their token' % s['name'], who=s['name'])
    else:
        h.failed(key)
    return {'good': ok, 'said': said, 'me': portal_state(h, s)}""",
     """    if ok:
        h.store.add_event('enrolment', '%s confirmed their token' % s['name'], who=s['name'])
    else:
        h.failed(key)
        # Refused, written down (1.0.357) - at most once a minute.
        event_sparing(h.store, 'enrolment', ('refused', s['name'], 'portal-confirm'), '%s could not '
                      'confirm their token from %s: %s' % (s['name'], h.client_ip(), words_short(said, 200)),
                      'warn', who=s['name'])
    return {'good': ok, 'said': said, 'me': portal_state(h, s)}"""),
])
