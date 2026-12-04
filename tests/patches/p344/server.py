"""1.0.344 (server, PARTS): the trash of tokens, many tokens at once, and every look written down."""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def edit(path, pairs):
    p = P / path
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


# ---- the setting: how long the trash keeps a token ------------------------------------------
edit('00_head.py', [
("""    'admin_show_key': 1,
    'high_security': 0,""",
 """    'admin_show_key': 1,
    # A token taken away waits in the trash this many days, to be put back (1.0.344); 0 - taken
    # away for good at once, as until now.
    'token_trash_days': 30,
    # How often each token owner's account is looked at in the directory (1.0.344), in hours:
    # in the background, at most 10 a second, a directory not answering left be. 0: never.
    'dir_check_hours': 4,
    'high_security': 0,"""),
("""    'totp_window': (0, 10), 'admin_show_key': (0, 1), 'high_security': (0, 1),""",
 """    'totp_window': (0, 10), 'admin_show_key': (0, 1), 'token_trash_days': (0, 3650), 'dir_check_hours': (0, 168), 'high_security': (0, 1),"""),
("""    'admin_show_key': 'Administrators may show a token\\'s QR code and key',
    'high_security': 'High security',""",
 """    'admin_show_key': 'Administrators may show a token\\'s QR code and key',
    'token_trash_days': 'Days a token taken away stays in the trash',
    'dir_check_hours': 'Look at the owners\\' accounts in the directory every (hours)',
    'high_security': 'High security',"""),
("""    'admin_show_key': 'A full administrator may open a token and show its QR code and key - '""",
 """    'token_trash_days': 'A token taken away - on these pages, one or many, or on the command line - '
                        'waits in the trash (Tokens - Trash) this many days, with its key, recovery '
                        'codes and settings, and is put back as it was with a click: the same QR '
                        'code, nobody enrols again. Who took it away and when is kept with it. '
                        'After that it is gone for good. 0: taken away for good at once, as '
                        'before 1.0.344.',
    'dir_check_hours': 'Whether each token\\'s owner is still in the directory, and whether their '
                       'account is switched off, locked out, or its password or itself expired - '
                       'shown as flags in the list of tokens and found by its ready-made filters. '
                       'Looked at in the background, gently: at most 10 accounts a second, only '
                       'those not looked at within these hours, a directory that does not answer '
                       'left be until the next hour (what was known stays). Signing in never '
                       'waits for it. 0: never looked at.',
    'admin_show_key': 'A full administrator may open a token and show its QR code and key - '"""),
("""               'lockout_after', 'lockout_min', 'admin_show_key',
               'scratch_count',""",
 """               'lockout_after', 'lockout_min', 'admin_show_key', 'token_trash_days', 'dir_check_hours',
               'scratch_count',"""),
])

# ---- the trash, many at once, the looks written down --------------------------------------
TRASH = r'''

# ---- the trash of tokens (1.0.344) ---------------------------------------------------------
# A token taken away is kept a while - its whole row, its key still sealed and tied to its name,
# what was kept beside it - in meta under trash:<when>:<hash of the name>, which goes over to the
# other node as every row of meta does. Put back under the same name only, as it was: the same
# key, the same recovery codes, the last code used (no code is good twice for it).
TOKEN_TRASH = 'trash:'
TOKEN_TRASH_META = ('staged:', 'mailed:', 'disabled_from:')


def token_trash_days():
    try:
        return max(0, min(3650, int(CONFIG.get('token_trash_days', 30))))
    except (TypeError, ValueError):
        return 30


def token_trash_put(store, name, who, how=''):
    """The token of `name` kept in the trash before it is taken away; the key it is kept under,
    or '' when the trash is switched off (0 days) or there is no token."""
    days = token_trash_days()
    name = norm_name(name)
    if not days:
        return ''
    row = store.token(name)
    if not row:
        return ''
    row = {k: v for k, v in dict(row).items() if k != 'id'}
    beside = {}
    for p in TOKEN_TRASH_META:
        v = store.get_meta(p + name)
        if v is not None:
            beside[p] = v
    at = time.time()
    key = '%s%d:%s' % (TOKEN_TRASH, int(at * 1000),
                       hashlib.sha256(name.encode('utf-8')).hexdigest()[:20])
    entry = {'name': name, 'row': row, 'beside': beside, 'by': str(who or '')[:190],
             'at': at, 'how': str(how or '')[:200], 'ends': at + days * 86400}
    store.set_meta(key, json.dumps(entry, default=str))
    return key


def _token_trash_read(store, key):
    got = store.get_meta(key)
    if not got:
        return None
    try:
        e = json.loads(got)
    except ValueError:
        return None
    if not isinstance(e, dict) or not isinstance(e.get('row'), dict) or not e.get('name'):
        return None
    return e


def token_trash_list(store):
    """What the trash holds, newest first: never a key, never a code."""
    out = []
    for r in store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'trash:%'"):
        try:
            e = json.loads(r['v'])
        except (TypeError, ValueError):
            continue
        if not isinstance(e, dict) or not isinstance(e.get('row'), dict):
            continue
        row = e['row']
        out.append({'key': r['k'], 'name': e.get('name'), 'display': row.get('display') or '',
                    'state': row.get('state') or 'active', 'kind': token_kind(row),
                    'dest': row.get('dest') or '', 'note': row.get('note') or '',
                    'created': row.get('created'), 'created_by': row.get('created_by') or '',
                    'last_used': row.get('last_used'), 'scratch_left': row.get('scratch_left') or 0,
                    'by': e.get('by') or '', 'at': e.get('at'), 'ends': e.get('ends'),
                    'how': e.get('how') or '',
                    'taken': bool(store.token(e.get('name') or ''))})
    out.sort(key=lambda x: -(fnum(x.get('at')) or 0))
    return out


def token_trash_back(store, key, who, daemon=None):
    """A token in the trash put back as it was. ValueError says why not."""
    e = _token_trash_read(store, key)
    if not e:
        raise ValueError('that is not in the trash (any more)')
    name = norm_name(e['name'])
    if store.token(name):
        raise ValueError('%s has a token again - take that one away first, or leave this one '
                         'in the trash' % name)
    row = dict(e['row'])
    row.pop('id', None)
    row['name'] = name
    # Only what otp sealed, tied to this name: a row written into the trash by hand opens nothing.
    sec = row.get('secret') or ''
    if sec and (not sec.startswith(SEALED2) or unseal_secret(sec, token_bind(name)) is None):
        raise ValueError('the key of this token cannot be opened on this machine - it cannot be '
                         'put back')
    for c in ('pending_secret', 'scratch_sealed', 'pending_scratch'):
        v = row.get(c)
        if isinstance(v, str) and v and not v.startswith(SEALED2):
            raise ValueError('this token was not kept by otp - it cannot be put back')
    bad = name_letters_problem(name)
    if bad:
        raise ValueError(bad)
    store._token_new(name, row)
    store.token_counts_stale()
    for p, v in odict(e.get('beside')).items():
        if p in TOKEN_TRASH_META and isinstance(v, str):
            store.set_meta(p + name, v)
    store.drop_meta(key)
    return name


def token_trash_drop(store, key):
    return bool(store.drop_meta(key))


def token_trash_tidy(store):
    """What is over its days gone for good; with the trash switched off, everything."""
    days = token_trash_days()
    now = time.time()
    gone = 0
    for r in store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'trash:%'"):
        try:
            e = json.loads(r['v'])
            ends = fnum(e.get('ends')) if isinstance(e, dict) else 0
            at = fnum(e.get('at')) if isinstance(e, dict) else 0
        except (TypeError, ValueError):
            ends = at = 0
        # Shortened since: the setting now, not the one when it was taken away.
        if not days or not ends or now >= ends or (at and now >= at + days * 86400):
            if store.drop_meta(r['k']):
                gone += 1
    if gone:
        store.add_event('tokens', '%d token(s) left the trash for good - %s' % (
            gone, 'their days were over' if days else 'the trash is switched off'))
    return gone


# The looks at a token written down (1.0.344): once per administrator and token in ten minutes.
TOKEN_LOOK_SEEN = {}
TOKEN_LOOK_LOCK = threading.Lock()


def token_look_note(store, who, name, what, level='info', every=600):
    now = time.time()
    k = (who, name, what)
    with TOKEN_LOOK_LOCK:
        if now - TOKEN_LOOK_SEEN.get(k, 0) < every:
            return False
        TOKEN_LOOK_SEEN[k] = now
        if len(TOKEN_LOOK_SEEN) > 5000:
            TOKEN_LOOK_SEEN.clear()
    store.add_event('tokens', what % {'who': who, 'name': name}, level, who=who)
    return True


TOKEN_BULK = ('disable', 'enable', 'unlock', 'delete', 'note', 'window', 'lang', 'mail_fmt')


@route('POST', '/api/tokens/bulk')
def _tokens_bulk(h):
    """One thing done to many tokens (1.0.344): each as the same thing done to one is - its own
    rules, its own lock, its own event - and one event for them all."""
    s = h.me('tokenadmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act not in TOKEN_BULK:
        raise ApiError(400, 'no such thing to do to many tokens: %s' % act)
    names = b.get('names')
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise ApiError(400, 'which tokens?')
    if len(names) > 1000:
        raise ApiError(400, 'at most 1000 at a time')
    who = s['name']
    one = {'action': act}
    if act == 'note':
        how = str(b.get('how') or 'set')
        if how not in ('set', 'add'):
            raise ApiError(400, 'a note is set or added to')
        text = b.get('note')
        if not isinstance(text, str):
            raise ApiError(400, 'note is a piece of text here')
    elif act == 'window':
        try:
            w = int(b.get('window', -1))
        except (TypeError, ValueError):
            raise ApiError(400, 'the window is a number')
        if not -1 <= w <= 20:
            raise ApiError(400, 'the window is -1 (the setting) or 0 to 20 steps')
        one['window'] = w
    elif act in ('lang', 'mail_fmt'):
        v = b.get('value')
        if not isinstance(v, str) or v not in (('', 'cs', 'en') if act == 'lang' else ('', 'html', 'text')):
            raise ApiError(400, 'no such choice: %s' % v)
        one['value'] = v
    done, skipped, failed = [], [], []
    seen = set()
    for raw in names:
        name = norm_name(raw)
        if not name or name in seen:
            continue
        seen.add(name)
        tok = h.store.token(name)
        if not tok:
            skipped.append({'name': name, 'why': 'no token (any more)'})
            continue
        if act == 'mail_fmt' and token_kind(tok) != 'mail':
            skipped.append({'name': name, 'why': 'its codes do not come by mail'})
            continue
        if act == 'enable' and tok.get('state') != 'disabled':
            skipped.append({'name': name, 'why': 'it is not switched off'})
            continue
        if act == 'disable' and tok.get('state') == 'disabled':
            skipped.append({'name': name, 'why': 'it is switched off already'})
            continue
        bb = dict(one, name=name)
        if act == 'note':
            old = str(tok.get('note') or '')
            bb['note'] = (text if how == 'set' or not old.strip()
                          else (old.rstrip() + ' · ' + text) if text.strip() else old)[:400]
        try:
            with h.d.tokens.lock_of(name):
                h._token_locks = [h.d.tokens.lock_of(name)]
                try:
                    _token_act(h, s, bb, act, name, who)
                finally:
                    h._token_locks = []
            done.append(name)
        except ApiError as e:
            failed.append({'name': name, 'why': str(getattr(e, 'msg', '') or e)})
        except Exception as e:                          # noqa: BLE001
            failed.append({'name': name, 'why': str(e)[:200]})
    words = {'disable': 'switched off', 'enable': 'switched on', 'unlock': 'let try again',
             'delete': 'took away' + (' (to the trash)' if token_trash_days() else ' for good'),
             'note': 'changed the note of', 'window': 'set the clock drift of',
             'lang': 'set the language of', 'mail_fmt': 'set the mail format of'}[act]
    if done:
        h.store.add_event('tokens', '%s %s %d token(s) at once%s%s' % (
            who, words, len(done), (' - %d left as they were' % len(skipped)) if skipped else '',
            (', %d refused' % len(failed)) if failed else ''),
            'warn' if act in ('delete', 'disable') else 'info', who=who)
    return {'done': done, 'skipped': skipped, 'failed': failed,
            'message': '%d done%s%s' % (len(done), (', %d left as they were' % len(skipped))
                                        if skipped else '',
                                        (', %d refused' % len(failed)) if failed else '')}


@route('GET', '/api/tokens/trash')
def _tokens_trash(h):
    h.me()
    try:
        token_trash_tidy(h.store)
    except Exception:                                   # noqa: BLE001
        pass
    rows = token_trash_list(h.store)
    q = str(h.arg('q') or '').strip().lower()
    if q:
        rows = [r for r in rows if q in ('%s %s %s %s' % (r['name'], r['display'], r['note'],
                                                          r['by'])).lower()]
    return {'rows': rows, 'days': token_trash_days(), 'total': len(rows)}


@route('POST', '/api/tokens/trash')
def _tokens_trash_do(h):
    s = h.me('tokenadmin')
    b = h.body()
    act = str(b.get('action') or '')
    keys = b.get('keys')
    if act == 'empty':
        h.me('fulladmin')
        keys = [r['key'] for r in token_trash_list(h.store)]
    elif not isinstance(keys, list) or not keys or not all(isinstance(k, str) and
                                                          k.startswith(TOKEN_TRASH) for k in keys):
        raise ApiError(400, 'which ones in the trash?')
    if len(keys) > 1000:
        raise ApiError(400, 'at most 1000 at a time')
    who = s['name']
    done, failed = [], []
    if act in ('purge', 'empty'):
        # For good: a full administrator's, as taking away a token in use is.
        h.me('fulladmin')
        names = []
        for k in keys:
            e = _token_trash_read(h.store, k)
            if token_trash_drop(h.store, k):
                done.append(k)
                names.append((e or {}).get('name') or '?')
        if done:
            h.store.add_event('tokens', '%s took %d token(s) out of the trash for good: %s' % (
                who, len(done), ', '.join(names[:30]) + (' ...' if len(names) > 30 else '')),
                'warn', who=who)
        return {'done': done, 'failed': failed, 'message': '%d gone for good' % len(done)}
    if act != 'restore':
        raise ApiError(400, 'no such thing to do in the trash: %s' % act)
    names = []
    for k in keys:
        e = _token_trash_read(h.store, k)
        if not e:
            failed.append({'key': k, 'why': 'not in the trash (any more)'})
            continue
        name = norm_name(e['name'])
        # A token in use put back is a working key handed out again: a full administrator's,
        # as taking one away is; a token administrator puts back one that was waiting.
        if (e['row'].get('state') or 'active') != 'pending' and s['role'] != 'fulladmin':
            failed.append({'key': k, 'name': name, 'why': 'only a full administrator puts back '
                                                          'a token that was in use'})
            continue
        try:
            with h.d.tokens.lock_of(name):
                token_trash_back(h.store, k, who, h.d)
            done.append(k)
            names.append(name)
            h.store.add_event('tokens', '%s put the token of %s back from the trash (taken away '
                              'by %s on %s)' % (who, name, e.get('by') or '?',
                                                time.strftime('%Y-%m-%d %H:%M',
                                                              time.localtime(fnum(e.get('at'))))),
                              'warn', who=who)
        except ValueError as x:
            failed.append({'key': k, 'name': name, 'why': str(x)})
    return {'done': done, 'names': names, 'failed': failed,
            'message': '%d put back%s' % (len(done), (', %d not' % len(failed)) if failed else '')}
'''

edit('90_api.py', [
# the helpers, after token_meta_forget
("""def token_meta_forget(store, name):
    \"\"\"What was kept beside a token that is gone (1.0.61).\"\"\"
    try:
        store.drop_meta('disabled_from:' + norm_name(name))
    except Exception:                                   # noqa: BLE001
        pass
""",
 """def token_meta_forget(store, name):
    \"\"\"What was kept beside a token that is gone (1.0.61).\"\"\"
    try:
        store.drop_meta('disabled_from:' + norm_name(name))
    except Exception:                                   # noqa: BLE001
        pass
""" + TRASH),
# delete -> the trash first
("""        h.store.token_drop(name)
        mailed_drop(h.store, name)
        tk._staged_forget(name)
        token_meta_forget(h.store, name)
        h.store.add_event('tokens', '%s took away the token of %s' % (who, name), 'warn',
                          who=who)
        return {'message': 'the token of %s is gone' % name}""",
 """        # Kept in the trash first (1.0.344), unless that is switched off.
        kept = token_trash_put(h.store, name, who)
        h.store.token_drop(name)
        mailed_drop(h.store, name)
        tk._staged_forget(name)
        token_meta_forget(h.store, name)
        h.store.add_event('tokens', '%s took away the token of %s%s' % (
            who, name, (' - in the trash for %d day(s)' % token_trash_days()) if kept else ''),
            'warn', who=who)
        return {'message': ('the token of %s is in the trash' if kept else
                            'the token of %s is gone') % name, 'trash': bool(kept)}"""),
# the token's window opened is written down
("""@route('GET', '/api/token')
def _token(h):
    h.me()
    name = norm_name(h.arg('name'))
    tok = h.store.token(name)
""",
 """@route('GET', '/api/token')
def _token(h):
    s = h.me()
    name = norm_name(h.arg('name'))
    tok = h.store.token(name)
    if tok:
        token_look_note(h.store, s['name'], name, '%(who)s opened the token of %(name)s')
"""),
# a code tried is written down
("""        h.throttle('code-test', 10, 5, name='%s>%s' % (who, name), name_tries=10)
        ok, said, facts = tk.check(name, code_typed(b.get('code') or ''), how='test',
                                   src=h.client_ip(), dry=not b.get('use'))
        if not ok:
            h.failed('code-test')""",
 """        h.throttle('code-test', 10, 5, name='%s>%s' % (who, name), name_tries=10)
        ok, said, facts = tk.check(name, code_typed(b.get('code') or ''), how='test',
                                   src=h.client_ip(), dry=not b.get('use'))
        if not ok:
            h.failed('code-test')
        token_look_note(h.store, who, name, '%(who)s tried a code of the token of %(name)s: '
                        + ('right' if ok else 'wrong'), every=60)"""),
# the names a filter finds, for "every one the filter finds"
("""    rows, total = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=h.arg('state'),
                                 limit=h.num('limit', 100, 1, 5000), offset=h.num('offset', 0),
                                 sort=h.arg('sort', 'name'), desc=h.arg('desc') == '1',
                                 kind=h.arg('kind'))
    for r in rows:""",
 """    if h.arg('names_only') == '1':
        # Every token the filter finds, by name (1.0.344): what is chosen with "every one".
        rows, total = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=h.arg('state'),
                                     limit=100000, kind=h.arg('kind'))
        return {'names': [{'name': r['name'], 'state': r['state'], 'kind': r['kind'],
                           'display': r.get('display') or ''} for r in rows], 'total': total}
    rows, total = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=h.arg('state'),
                                 limit=h.num('limit', 100, 1, 5000), offset=h.num('offset', 0),
                                 sort=h.arg('sort', 'name'), desc=h.arg('desc') == '1',
                                 kind=h.arg('kind'))
    for r in rows:"""),
# the export of the ones chosen
("""    lq, bad = list_query('tokens', arg('q'))
    if bad:
        raise ApiError(400, bad)
    rows, _ = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=arg('state'),
                             limit=100000)
    files = []""",
 """    lq, bad = list_query('tokens', arg('q'))
    if bad:
        raise ApiError(400, bad)
    picked = b.get('names')
    if picked is not None:
        # The ones chosen on the page (1.0.344).
        if not isinstance(picked, list) or not all(isinstance(n, str) for n in picked) or \\
                len(picked) > 100000:
            raise ApiError(400, 'names is a list of names')
        rows = [{'name': norm_name(n)} for n in dict.fromkeys(picked) if h.store.token(n)]
    else:
        rows, _ = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=arg('state'),
                                 limit=100000)
    files = []"""),
("""                            '%d token(s) as .totp files%s' % (
                                done, (' (filter: %s)' % arg('q')) if arg('q') else ''),""",
 """                            '%d token(s) as .totp files%s' % (
                                done, ' (chosen on the page)' if picked is not None else
                                (' (filter: %s)' % arg('q')) if arg('q') else ''),"""),
# the body of POST /api/token, also for many
("""@route('POST', '/api/token')
def _token_do(h):
    s = h.me('tokenadmin')
    b = h.body()
    act = str(b.get('action') or '')""",
 """@route('POST', '/api/token')
def _token_do(h):
    s = h.me('tokenadmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act == 'dir_check':
        # The owners' accounts looked at now, in the background and as gently (1.0.344).
        if h.d.DIR_STATE_LOCK.locked():
            return {'message': 'the accounts are being looked at already'}
        h.d.dir_states_later(by=s['name'], force=True)
        h.store.add_event('tokens', '%s asked for the owners\\' accounts to be looked at in the '
                          'directory' % s['name'], who=s['name'])
        return {'message': 'the accounts are being looked at - at most 10 a second, in the '
                           'background', 'busy': True}"""),
])

# hourly: the trash kept to its days
edit('80_daemon.py', [
("""        try:
            once_tidy(self.store)                       # used once, long ago (1.0.101)
        except Exception as e:                          # noqa: BLE001
            log('the codes used once could not be tidied: %s' % e, 'warn')""",
 """        try:
            once_tidy(self.store)                       # used once, long ago (1.0.101)
        except Exception as e:                          # noqa: BLE001
            log('the codes used once could not be tidied: %s' % e, 'warn')
        try:
            token_trash_tidy(self.store)                # the trash kept to its days (1.0.344)
        except Exception as e:                          # noqa: BLE001
            log('the trash of tokens could not be tidied: %s' % e, 'warn')"""),
])

# the command line: into the trash too, --for-good, --trash, --restore-token
edit('95_cli.py', [
("""    g.add_argument('--delete-token', metavar='NAME', help='take a token away for good')""",
 """    g.add_argument('--delete-token', metavar='NAME', help='take a token away - into the trash '
                   '(Settings - Tokens: its days), or with --for-good for good')
    g.add_argument('--for-good', action='store_true', help='with --delete-token(s): not into the '
                   'trash, gone at once')
    g.add_argument('--trash', action='store_true', help='the tokens in the trash: who took each '
                   'away, when, until when it is kept')
    g.add_argument('--restore-token', metavar='NAME', help='put the token of NAME back from the '
                   'trash, as it was (the last one taken away)')"""),
("""    if args.delete_token:
        if not store.token(args.delete_token):
            raise SystemExit('%s has no token' % norm_name(args.delete_token))
        cli_sure(args, 'the token of %s is taken away for good' % norm_name(args.delete_token))
        store.token_drop(args.delete_token)""",
 """    if getattr(args, 'trash', False):
        rows = token_trash_list(store)
        if args.json:
            out({'days': token_trash_days(), 'rows': rows})
            return 0
        if not rows:
            print(pal.dim('  the trash is empty (it keeps a token %d day(s))' % token_trash_days()))
            return 0
        for r in rows:
            print('  %-40s taken away %s by %s, kept until %s%s' % (
                r['name'], time.strftime('%Y-%m-%d %H:%M', time.localtime(fnum(r['at']))),
                r['by'] or '?', time.strftime('%Y-%m-%d', time.localtime(fnum(r['ends']))),
                ' (has a token again)' if r['taken'] else ''))
        return 0

    if getattr(args, 'restore_token', None):
        want = norm_name(args.restore_token)
        hits = [r for r in token_trash_list(store) if norm_name(r['name']) == want]
        if not hits:
            raise SystemExit('otp: the token of %s is not in the trash' % want)
        try:
            token_trash_back(store, hits[0]['key'], who)
        except ValueError as e:
            raise SystemExit('otp: %s' % e)
        store.add_event('tokens', 'the token of %s was put back from the trash on the command line'
                        % want, 'warn', who=who)
        print(pal.ok_line('the token of %s is back, as it was' % want))
        return 0

    if args.delete_token:
        if not store.token(args.delete_token):
            raise SystemExit('%s has no token' % norm_name(args.delete_token))
        good = getattr(args, 'for_good', False) or not token_trash_days()
        cli_sure(args, 'the token of %s is taken away %s' % (
            norm_name(args.delete_token), 'for good' if good else
            'into the trash (%d day(s))' % token_trash_days()))
        if not good:
            token_trash_put(store, args.delete_token, who, 'the command line')
        store.token_drop(args.delete_token)"""),
("""        store.add_event('tokens', 'the token of %s was taken away on the command line'
                        % norm_name(args.delete_token), 'warn', who=who)
        print(pal.ok_line('gone'))""",
 """        store.add_event('tokens', 'the token of %s was taken away on the command line%s'
                        % (norm_name(args.delete_token), '' if good else ' - into the trash'),
                        'warn', who=who)
        print(pal.ok_line('gone' if good else 'in the trash: otp --restore-token %s puts it back'
                          % norm_name(args.delete_token)))"""),
("""        cli_sure(args, '%d token(s)%s%s are taken away for good' % (
            len(names), gone_from, ' holding "%s"' % args.search if args.search else
            ('' if gone_from else ', every one')))
        gone = 0
        for n in names:
            if store.token_drop(n):""",
 """        good = getattr(args, 'for_good', False) or not token_trash_days()
        cli_sure(args, '%d token(s)%s%s are taken away %s' % (
            len(names), gone_from, ' holding "%s"' % args.search if args.search else
            ('' if gone_from else ', every one'),
            'for good' if good else 'into the trash (%d day(s))' % token_trash_days()))
        gone = 0
        for n in names:
            if not good:
                token_trash_put(store, n, who, 'the command line')
            if store.token_drop(n):"""),
("""        store.add_event('tokens', '%d token(s) taken away on the command line%s%s' % (
            gone, ' -' + gone_from if gone_from else '',""",
 """        store.add_event('tokens', '%d token(s) taken away on the command line%s%s%s' % (
            gone, '' if good else ' into the trash', ' -' + gone_from if gone_from else '',"""),
])

# ---- the state of each owner's account in the directory (1.0.344) ------------------------------
edit('80_daemon.py', [
("""    def fill_names_later(self, names=None, by=''):""",
 """    DIR_STATE_LOCK = threading.Lock()

    def dir_states(self, by='', quiet=True, force=False):
        \"\"\"Each token's owner as the directory of its realm has them now (1.0.344): gone from it,
        the account switched off, locked out, its password or the account itself expired. Kept in
        meta as dirstate:<name> {f: the flags, at}; a directory not reached keeps what was known
        (never taken for gone); a token whose realm has no directory has none.\"\"\"
        if not self.DIR_STATE_LOCK.acquire(blocking=False):
            return None                                 # one look at a time
        try:
            return self._dir_states(by, quiet, force)
        finally:
            self.DIR_STATE_LOCK.release()

    def _dir_states(self, by, quiet, force):
        got = {'checked': 0, 'problems': 0, 'no_directory': 0, 'trouble': 0, 'fresh': 0}
        try:
            every = max(0, min(168, int(CONFIG.get('dir_check_hours', 4)))) * 3600
        except (TypeError, ValueError):
            every = 4 * 3600
        if not every and not force:
            return got
        dead = set()
        now = time.time()
        old = {}
        for r in self.store.db.rows('SELECT k, v FROM meta WHERE k LIKE ?', (DIR_STATE + '%',)):
            old[r['k'][len(DIR_STATE):]] = r['v']
        names = [r['name'] for r in self.store.db.rows('SELECT name FROM tokens ORDER BY id LIMIT 50000')]
        for name in names:
            realm = self.store.realm_for(name)
            ad = self.dirs.get(str((realm or {}).get('directory') or '').lower())
            if not realm or not ad:
                got['no_directory'] += 1
                if name in old:
                    self.store.drop_meta(DIR_STATE + name)
                continue
            if ad.name in dead:
                got['trouble'] += 1
                continue
            was = dir_state_read(old.get(name))
            # Only those not looked at within the hours set (a little less, so the hour's tick
            # that falls just short does not leave them for another hour).
            if not force and was is not None and now - was['at'] < every * 0.9:
                got['fresh'] += 1
                continue
            lookup = realm.get('lookup') or ''
            if lookup not in ('upn', 'sam'):
                lookup = 'upn' if '@' in name else 'sam'
            # Gently: at most 10 a second, so the directory and the sign-ins asking it now
            # never feel it.
            time.sleep(0.1)
            try:
                entry = ad.find_user(name, lookup)
            except Exception:                           # noqa: BLE001
                dead.add(ad.name)
                got['trouble'] += 1
                continue
            now = time.time()
            flags = dir_state_flags(entry, now)
            got['checked'] += 1
            got['problems'] += bool(flags)
            try:
                self.store.set_meta(DIR_STATE + name, json.dumps(
                    {'f': ' '.join(flags), 'at': int(now),
                     'since': int(was['since']) if was and was['f'] == flags and was.get('since')
                     else int(now)}))
            except Exception:                           # noqa: BLE001
                pass
        have = set(names)
        for n in old:
            if n not in have:
                try:
                    self.store.drop_meta(DIR_STATE + n)
                except Exception:                       # noqa: BLE001
                    pass
        dir_state_counts_stale()
        if by and not quiet:
            self.store.add_event('tokens', 'the accounts in the directory: %d checked, %d with '
                                 'something wrong, %d with no directory, %d could not be asked'
                                 % (got['checked'], got['problems'], got['no_directory'],
                                    got['trouble']), who=by)
        return got

    def dir_states_later(self, by='', force=False):
        threading.Thread(target=lambda: self.dir_states(by=by, quiet=not by, force=force), name='dir-states',
                         daemon=True).start()

    def fill_names_later(self, names=None, by=''):"""),
("""        try:
            token_trash_tidy(self.store)                # the trash kept to its days (1.0.344)""",
 """        try:
            # The owners' accounts looked at once an hour (1.0.344), by one node of two.
            if CONFIG.get('ha_mode') != 'replicated' or claim_once(
                    self.store, 'dirstate_hour', time.strftime('%Y-%m-%d %H')):
                self.dir_states_later()
        except Exception as e:                          # noqa: BLE001
            log('the accounts in the directory could not be looked at: %s' % e, 'warn')
        try:
            token_trash_tidy(self.store)                # the trash kept to its days (1.0.344)"""),
])

edit('60_engine.py', [
("""AD_UACC_LOCKED = 0x10
AD_UACC_PW_EXPIRED = 0x800000
""",
 """AD_UACC_LOCKED = 0x10
AD_UACC_PW_EXPIRED = 0x800000
# What is wrong with a token owner's account in the directory (1.0.344), in meta per token.
DIR_STATE = 'dirstate:'
DIR_FLAGS = ('missing', 'disabled', 'locked', 'pw_expired', 'expired')


def dir_state_flags(entry, now=None):
    \"\"\"The flags of an entry as find_user gives it: [] when all is well.\"\"\"
    now = now or time.time()
    if not entry:
        return ['missing']
    if entry.get('many'):
        return []
    out = []
    if entry.get('disabled'):
        out.append('disabled')
    if entry.get('locked'):
        out.append('locked')
    if entry.get('pw_expired'):
        out.append('pw_expired')
    exp = entry.get('expires')
    if exp and exp < now:
        out.append('expired')
    return out


def dir_state_read(v):
    try:
        e = json.loads(v) if v else None
    except (TypeError, ValueError):
        return None
    if not isinstance(e, dict):
        return None
    return {'f': [f for f in str(e.get('f') or '').split() if f in DIR_FLAGS],
            'at': float(e.get('at') or 0), 'since': float(e.get('since') or e.get('at') or 0)}


DIR_COUNTS = {'at': 0.0, 'db': None, 'got': None}


def dir_state_counts_stale():
    DIR_COUNTS['at'] = 0.0
"""),
])

edit('90_api.py', [
("""    shown = h.store.token_shown(tok) if tok else None
    if shown:
        shown['last_client'] = h.store.client_name_of(tok)
    return {'token': shown, 'checks': checks, 'requests': reqs,""",
 """    shown = h.store.token_shown(tok) if tok else None
    if shown:
        shown['last_client'] = h.store.client_name_of(tok)
        shown['dir'] = dir_state_read(h.store.get_meta(DIR_STATE + name))      # 1.0.344
    return {'token': shown, 'checks': checks, 'requests': reqs,"""),
("""        got = h.d.fill_names(by=who, refresh=True)""",
 """        got = h.d.fill_names(by=who, refresh=True)
        # ...and the state of each account, looked at again in the background (1.0.344).
        try:
            h.d.dir_states_later(by=who, force=True)
        except Exception:                               # noqa: BLE001
            pass"""),
("""@route('GET', '/api/tokens')
def _tokens(h):
    h.me()
    lq, bad = list_query('tokens', h.arg('q'))
    if bad:
        return {'rows': [], 'total': 0, 'q_error': bad, 'counts': h.store.token_counts()}
""",
 """TOKEN_PICKS = {
    # The ready-made filters of the list (1.0.344): a name, and its SQL.
    'never': ('last_used IS NULL', ()),
    'idle90': ('last_used IS NOT NULL AND last_used < ?', (lambda: time.time() - 90 * 86400,)),
    'wrong': ('COALESCE(failures, 0) > 0', ()),
    'locked': ('locked_until > ?', (lambda: time.time(),)),
    'fewcodes': ("COALESCE(scratch_left, 0) <= 1 AND (kind IS NULL OR kind NOT IN ('mail', 'sms'))", ()),
    'noname': ("COALESCE(display, '') = ''", ()),
    'staged': ("COALESCE(pending_secret, '') <> ''", ()),
}
for _f in ('missing', 'disabled', 'locked', 'pw_expired', 'expired'):
    # The flag as a word of its own (pw_expired is not expired), with no || - on MariaDB an OR.
    TOKEN_PICKS['dir_' + _f] = ('name IN (SELECT SUBSTR(k, %d) FROM meta WHERE k LIKE ? AND '
                                '(v LIKE ? OR v LIKE ?))' % (len(DIR_STATE) + 1),
                                (DIR_STATE + '%', '%"f": "' + _f + '%', '%"f": "% ' + _f + '%'))
TOKEN_PICKS['dir_any'] = ('name IN (SELECT SUBSTR(k, %d) FROM meta WHERE k LIKE ? AND '
                          'v NOT LIKE ?)' % (len(DIR_STATE) + 1), (DIR_STATE + '%', '%"f": ""%'))
TOKEN_PICKS['dir_ok'] = ('name IN (SELECT SUBSTR(k, %d) FROM meta WHERE k LIKE ? AND '
                         'v LIKE ?)' % (len(DIR_STATE) + 1), (DIR_STATE + '%', '%"f": ""%'))
TOKEN_PICKS['dir_none'] = ('name NOT IN (SELECT SUBSTR(k, %d) FROM meta WHERE k LIKE ?)'
                           % (len(DIR_STATE) + 1), (DIR_STATE + '%',))
del _f


def token_pick_sql(pick):
    if not pick:
        return '', []
    got = TOKEN_PICKS.get(pick)
    if not got:
        raise ApiError(400, 'no such ready-made filter: %s' % pick)
    return got[0], [a() if callable(a) else a for a in got[1]]


def token_with_pick(lq, pick):
    \"\"\"The search's SQL and a ready-made filter's, together.\"\"\"
    ps, pa = token_pick_sql(pick)
    if not ps:
        return (lq.sql, lq.args)
    if not lq.sql:
        return (ps, pa)
    return ('(%s) AND (%s)' % (lq.sql, ps), list(lq.args) + pa)


def token_pick_counts(store):
    \"\"\"How many each ready-made filter finds, kept 20 s.\"\"\"
    c = DIR_COUNTS
    # Kept 20 s, and made again at once when a token is made, taken away or switched here.
    gen = Storage.TOKEN_COUNTS['gen']
    if c['got'] is not None and c['db'] == id(store.db) and c.get('gen') == gen and \
            0 <= time.time() - c['at'] < 20:
        return dict(c['got'])
    out = {}
    for k in TOKEN_PICKS:
        sql, args = token_pick_sql(k)
        try:
            out[k] = int(store.db.value('SELECT COUNT(*) AS n FROM tokens WHERE ' + sql, args, 0) or 0)
        except Exception:                               # noqa: BLE001
            out[k] = None
    try:
        out['dir_at'] = max([dir_state_read(r['v'])['at'] for r in store.db.rows(
            'SELECT v FROM meta WHERE k LIKE ?', (DIR_STATE + '%',)) if dir_state_read(r['v'])] or [0])
    except Exception:                                   # noqa: BLE001
        out['dir_at'] = 0
    c.update(at=time.time(), db=id(store.db), got=out, gen=gen)
    return dict(out)


@route('GET', '/api/tokens/picks')
def _tokens_picks(h):
    h.me()
    try:
        trash = int(h.store.db.value('SELECT COUNT(*) AS n FROM meta WHERE k LIKE ?',
                                     (TOKEN_TRASH + '%',), 0) or 0)
    except Exception:                                   # noqa: BLE001
        trash = 0
    try:
        every = int(CONFIG.get('dir_check_hours', 4))
    except (TypeError, ValueError):
        every = 4
    return {'counts': token_pick_counts(h.store), 'all': h.store.token_counts(),
            'trash': trash, 'trash_days': token_trash_days(), 'dir_every': every,
            'dir_busy': h.d.DIR_STATE_LOCK.locked() if hasattr(h.d, 'DIR_STATE_LOCK') else False}


@route('GET', '/api/tokens')
def _tokens(h):
    h.me()
    lq, bad = list_query('tokens', h.arg('q'))
    if bad:
        return {'rows': [], 'total': 0, 'q_error': bad, 'counts': h.store.token_counts()}
    lq_extra = token_with_pick(lq, h.arg('pick'))
"""),
("""        rows, total = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=h.arg('state'),
                                     limit=100000, kind=h.arg('kind'))""",
 """        rows, total = h.store.tokens(q=lq.words, extra=lq_extra, state=h.arg('state'),
                                     limit=100000, kind=h.arg('kind'))"""),
("""    rows, total = h.store.tokens(q=lq.words, extra=(lq.sql, lq.args), state=h.arg('state'),
                                 limit=h.num('limit', 100, 1, 5000), offset=h.num('offset', 0),
                                 sort=h.arg('sort', 'name'), desc=h.arg('desc') == '1',
                                 kind=h.arg('kind'))
    for r in rows:
        r['last_client'] = h.store.client_name_of(r)""",
 """    rows, total = h.store.tokens(q=lq.words, extra=lq_extra, state=h.arg('state'),
                                 limit=h.num('limit', 100, 1, 5000), offset=h.num('offset', 0),
                                 sort=h.arg('sort', 'name'), desc=h.arg('desc') == '1',
                                 kind=h.arg('kind'))
    states = {}
    if rows:
        # Each owner's account as last looked at (1.0.344), for the flags in the list.
        try:
            for r in h.store.db.rows('SELECT k, v FROM meta WHERE k IN (%s)' % ','.join(
                    '?' * len(rows)), [DIR_STATE + r['name'] for r in rows]):
                states[r['k'][len(DIR_STATE):]] = dir_state_read(r['v'])
        except Exception:                               # noqa: BLE001
            states = {}
    for r in rows:
        r['dir'] = states.get(r['name'])
        r['last_client'] = h.store.client_name_of(r)"""),
])

print('p344 server ok')
