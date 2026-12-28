

# ---------------------------------------------------------------------------
# Bringing an old token server over: totpcgi and its FreeRADIUS
# ---------------------------------------------------------------------------
# The server this replaces kept a file per person (`name@realm.totp`, the
# google-authenticator format: the key, a few `" OPTION` lines, the recovery
# codes), its RADIUS clients in clients.conf, the realm a client's names
# belong to in hints, and the directory and its groups in a YAML file beside
# the Perl handler. All of it is read here so that nobody has to enrol again.

def parse_totp_file(text):
    """(secret, options, recovery codes) out of one google-authenticator file."""
    lines = [l.strip() for l in str(text or '').splitlines() if l.strip()]
    if not lines:
        raise ValueError('the file is empty')
    secret = lines[0]
    # At least 80 bits, as google-authenticator writes them (1.0.36): any
    # word at all was taken for a key, and a file of rubbish made an active
    # token with a 35-bit key.
    if len(b32_clean(secret)) < 10:
        raise ValueError('the first line is not a key of at least 16 base32 characters')
    opts, codes = {}, []
    for line in lines[1:]:
        if line.startswith('"'):
            bits = line[1:].split()
            if bits:
                opts[bits[0].upper()] = bits[1:]
        elif re.match(r'^[0-9]{6,12}\Z', line):     # as long as scratch_digits allows (1.0.207)
            codes.append(line)
    if 'HOTP_COUNTER' in opts:
        raise ValueError('a counter (HOTP) token, not a time one: it would not give the '
                         'same codes here')
    return re.sub(r'[\s\-=]', '', secret).upper(), opts, codes


TOKEN_WINDOW_MOST = 20     # the most the pages allow (1.0.101)


TOKEN_NAME_RE = re.compile(r'^[^\s@,;=\x00-\x1f\x7f]+(@[A-Za-z0-9.-]+)?\Z')


def token_name_problem(name):
    """Why `name` is not a token's name, or '' - the rule of a new token's and a
    rename's, for the imports too (1.0.146): a file '.totp' made a token with no
    name, which no page could open or take away."""
    if not name or len(name) > 180 or not TOKEN_NAME_RE.match(name):
        return ('%r is not a name: a name, or a name@realm - no spaces, commas, semicolons '
                'or =, 180 characters at most' % str(name)[:60])
    if '@' in name and name.endswith('.'):
        # A dot at the end (1.0.249): RADIUS and the pages read the name without it - a token made
        # under it was found by nobody.
        return '%r: a name is read without the dot at its end - make the token for %s' % (
            str(name)[:60], name.rstrip('.')[:60])
    if '\\' in name:
        # DOMAIN\\name (1.0.224): RADIUS and the pages read it as name - a token made under it
        # was found by nobody, and the administrator was told it was made.
        return ('%r: DOMAIN\\name is looked up as the name alone - make the token for %s'
                % (str(name)[:60], name.split('\\', 1)[1][:60] or 'the name'))
    return ''


def import_totp(store, name, text, by='import', replace=False):
    """One person's token, from the old server's file. Returns what happened."""
    secret, opts, codes = parse_totp_file(text)
    name = norm_name(name)
    bad = token_name_problem(name)
    if bad:
        return 'not taken: %s' % bad
    if store.token(name) and not replace:
        return 'kept (there is a token for %s already)' % name
    window = -1
    if 'WINDOW_SIZE' in opts and opts['WINDOW_SIZE']:
        try:
            # As many steps either side as the pages allow, never more
            # (1.0.101): WINDOW_SIZE 200001 took codes from days back.
            window = min(TOKEN_WINDOW_MOST, max(0, (int(opts['WINDOW_SIZE'][0]) - 1) // 2))
        except ValueError:
            window = -1
    # The step, the digits, the hash and the state as the file says (1.0.207): a
    # google-authenticator -S 60 token, or otp's own export of an 8-digit one, came
    # in as 6 digits every 30 s and refused every code; one switched off or never
    # confirmed came back in use.
    period, digits, algo, state = 30, 6, 'SHA1', 'active'
    try:
        if opts.get('STEP_SIZE'):
            period = int(opts['STEP_SIZE'][0])
        if opts.get('OTP_DIGITS'):
            digits = int(opts['OTP_DIGITS'][0])
    except ValueError:
        return 'not taken: its STEP_SIZE or OTP_DIGITS is not a number'
    if not 10 <= period <= 300 or digits not in (6, 7, 8):
        return 'not taken: a step of %d s or %d digits is not one this server takes' % (period, digits)
    if opts.get('OTP_ALGORITHM'):
        algo = str(opts['OTP_ALGORITHM'][0]).upper()
        if algo not in ('SHA1', 'SHA256', 'SHA512'):
            return 'not taken: the hash %s is not one this server takes' % algo
    last_step = 0
    try:
        if opts.get('OTP_LAST_STEP'):
            # Not later than now (1.0.234): a step from the future would refuse every code.
            # In the file's own steps (1.0.249): by 30 s, a 10 s token's last step was put far back,
            # and codes used before the export were taken again.
            last_step = max(0, min(int(opts['OTP_LAST_STEP'][0]), int(time.time()) // period + 2))
    except (TypeError, ValueError):
        last_step = 0
    if opts.get('OTP_STATE') and opts['OTP_STATE'][0] in ('active', 'disabled', 'pending'):
        state = opts['OTP_STATE'][0]
    store.token_write(name, {
        'secret': seal_secret(secret, token_bind(name)), 'digits': digits, 'period': period,
        'algorithm': algo,
        'window_steps': window, 'state': state, 'last_step': last_step,
        'scratch': json.dumps([scratch_hash(name, c) for c in codes]),
        'scratch_sealed': seal_codes(codes, token_bind(name)),
        'scratch_left': len(codes), 'created': time.time(), 'created_by': by,
        'activated': time.time(), 'failures': 0, 'fail_times': '[]', 'locked_until': None,
        'pending_secret': None, 'pending_scratch': None, 'pending_at': None, 'pending_by': None,
        'issuer': str(CONFIG.get('totp_issuer') or ''), 'label': name,
        # An app's key now (1.0.146): put over a token whose codes came by
        # mail or SMS, it stayed one - sending to the old address.
        'kind': '', 'dest': '',
        'note': 'brought over from totpcgi' + ('' if 'TOTP_AUTH' in opts else
                                               ' (the file was not marked TOTP_AUTH)')})
    try:
        store.drop_meta('staged:' + name)
    except Exception:                                   # noqa: BLE001
        pass
    return 'imported, %d recovery code(s)' % len(codes)


# ---- a whole backup of tokens, of every kind (1.0.96) -------------------------------
# What a token is - its key, its recovery codes (used and not), how its codes
# come (the app, mail, SMS) and where to, its language, its state - as one
# file, locked with a passphrase if one is given (the same lock as the HA
# bundle: scrypt, then a keyed stream and an HMAC). Read back on this
# server or another otp: all of them, or the ones picked. The keys are in
# it in the clear (inside the lock): the sealing key of this machine is not
# needed on the other.

TOKENS_KIND = 'otp-tokens'


def token_backup_row(tok, store=None):
    """One token as the backup keeps it, or None when its key cannot be
    opened here."""
    name = tok['name']
    kind = token_kind(tok)
    out = {'name': name, 'kind': kind, 'state': tok.get('state') or 'active'}
    # What a token switched off goes back to (1.0.207): one never confirmed came
    # back in use once switched on again after a restore.
    was = store.get_meta('disabled_from:' + norm_name(name)) \
        if store is not None and out['state'] == 'disabled' else None
    if was:
        out['was'] = str(was)
    if kind == 'totp':
        secret = unseal_secret(tok.get('secret') or '', token_bind(name))
        if not secret:
            return None
        out.update(secret=re.sub(r'[\s\-=]', '', str(secret)).upper(),
                   digits=int(tok.get('digits') or 6),
                   period=int(tok.get('period') or 30),
                   algorithm=str(tok.get('algorithm') or 'SHA1').upper())
    else:
        out['dest'] = tok.get('dest') or ''
    # As the rest reads them (1.0.207): the sealed list alone can still say unused a
    # code the other node has used - it came back to life in the copy.
    codes = codes_open(tok)
    out['codes'] = [{'c': c['c'], 'used': c.get('used')} for c in (codes or [])]
    if codes is None and int(tok.get('scratch_left') or 0):
        out['codes_lost'] = int(tok.get('scratch_left') or 0)
    for k in ('window_steps', 'last_step'):
        if tok.get(k) is not None:
            out[k] = int(tok.get(k))
    for k in ('lang', 'mail_fmt', 'note', 'display', 'issuer', 'label', 'created_by',
              'last_from', 'last_how'):
        if tok.get(k):
            out[k] = str(tok.get(k))
    for k in ('created', 'activated', 'last_used'):
        if tok.get(k):
            out[k] = float(tok.get(k))
    return out


def tokens_backup(store, names, by=''):
    rows, lost = [], []
    for n in names:
        tok = store.token(n)
        if not tok:
            continue
        one = token_backup_row(tok, store)
        if one is None:
            lost.append(n)
        else:
            rows.append(one)
    return {'kind': TOKENS_KIND, 'format': 1, 'made': time.time(), 'by': by,
            'node': node_name(), 'version': __version__, 'count': len(rows),
            'lost': lost, 'tokens': rows}


def tokens_backup_open(text, passphrase=''):
    """The backup in a file: plain, or locked (then the passphrase opens it).
    None when the file is no backup at all (a .totp file, say)."""
    try:
        got = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(got, dict) or got.get('kind') != TOKENS_KIND:
        return None
    if got.get('locked'):
        if not passphrase:
            raise PermissionError('the backup is locked: its passphrase opens it')
        got = bundle_open(got, passphrase, kinds=(TOKENS_KIND,))
    if not isinstance(got.get('tokens'), list):
        raise ValueError('the backup holds no list of tokens')
    return got


def _when_read(v):
    """A number of a token's copy, or None (1.0.271): "Infinity", 1e400 or "yesterday" in a file
    put back stopped the putting back half way (a 500), or was kept as text in a column of
    numbers - and every token backup after it failed."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and 0 <= f <= 1e11 else None


def token_restore(store, t, by='restore', replace=False):
    """One token out of a backup. Returns what happened."""
    if not isinstance(t, dict):
        raise ValueError('not a token')
    name = norm_name(t.get('name'))
    bad = token_name_problem(name)
    if bad:
        raise ValueError(bad)
    kind = str(t.get('kind') or 'totp')
    if kind not in ('totp', 'mail', 'sms'):
        raise ValueError('a kind this version does not know: %s' % kind)
    if store.token(name) and not replace:
        return 'kept (there is a token for %s already)' % name
    state = str(t.get('state') or 'active')
    if state not in ('active', 'pending', 'disabled'):
        state = 'active'
    codes = []
    for c in t.get('codes') or []:
        code = str((c or {}).get('c') if isinstance(c, dict) else c)
        if not re.fullmatch(r'[0-9]{6,12}', code):          # (1.0.207)
            raise ValueError('a recovery code that is not one')
        codes.append({'c': code, 'used': (c or {}).get('used') if isinstance(c, dict) else None})
    left = [c['c'] for c in codes if not c.get('used')]
    row = {'state': state, 'kind': '' if kind == 'totp' else kind, 'dest': '',
           'scratch': json.dumps([scratch_hash(name, c) for c in left]),
           'scratch_sealed': seal_codes(codes, token_bind(name)) if codes else '',
           'scratch_left': len(left), 'failures': 0, 'fail_times': '[]', 'locked_until': None,
           'pending_secret': None, 'pending_scratch': None, 'pending_at': None,
           'pending_by': None, 'created': _when_read(t.get('created')) or time.time(),
           'created_by': str(t.get('created_by') or by)[:190],
           'activated': _when_read(t.get('activated')) or (time.time() if state == 'active' else None),
           'last_used': _when_read(t.get('last_used')), 'last_from': str(t.get('last_from') or '')[:190],
           'last_how': str(t.get('last_how') or '')[:190],
           'note': str(t.get('note') or '')[:2000], 'display': str(t.get('display') or '')[:300],
           'issuer': str(t.get('issuer') or CONFIG.get('totp_issuer') or '')[:190],
           'label': str(t.get('label') or name)[:190],
           'lang': t.get('lang') if t.get('lang') in ('cs', 'en') else '',
           'mail_fmt': t.get('mail_fmt') if t.get('mail_fmt') in ('html', 'text') else ''}
    if kind == 'totp':
        secret = re.sub(r'[\s\-=]', '', str(t.get('secret') or '')).upper()
        try:
            if len(b32_clean(secret)) < 10:
                raise ValueError
        except ValueError:
            raise ValueError('the key is not a key of at least 16 base32 characters')
        digits, period = int(_when_read(t.get('digits')) or 6), int(_when_read(t.get('period')) or 30)
        algo = str(t.get('algorithm') or 'SHA1').upper()
        if digits not in (6, 7, 8) or not 10 <= period <= 300 or \
                algo not in ('SHA1', 'SHA256', 'SHA512'):
            raise ValueError('digits, period or algorithm this version does not take')
        row.update(secret=seal_secret(secret, token_bind(name)), digits=digits, period=period,
                   algorithm=algo, window_steps=max(-1, min(TOKEN_WINDOW_MOST, int(t['window_steps'])))
                   if t.get('window_steps') is not None else -1,
                   # Never ahead of now (1.0.271), as an import is: a copy from a node whose
                   # clock ran ahead refused every right code as "used already" until then.
                   last_step=max(0, min(int(_when_read(t.get('last_step')) or 0),
                                        int(time.time()) // period + 2)))
    else:
        row.update(secret='', dest=dest_checked(kind, t.get('dest')), digits=6, period=30,
                   algorithm='SHA1', window_steps=-1, last_step=0)
    store.token_write(name, row)
    if state == 'disabled' and str(t.get('was') or '') in ('pending', 'active'):
        store.set_meta('disabled_from:' + name, str(t['was']))    # (1.0.207)
    try:
        store.drop_meta('staged:' + name)
    except Exception:                                   # noqa: BLE001
        pass
    return 'restored (%s, %d recovery code(s) left)' % (
        {'totp': 'the app', 'mail': 'codes by mail', 'sms': 'codes by SMS'}[kind], len(left))


def seal_fp_check(store):
    """The mark of the key that seals the secrets, kept in the database (1.0.226): two nodes
    started on a new shared database each made a key of its own, without a word - what one
    sealed the other could not open: its RADIUS requests dropped, its tokens "cannot be
    opened". The first node's mark is kept; a node whose key differs says so loudly."""
    key = sealing_key()
    if not key:
        return
    fp = hmac.new(key, b'otp-seal-check', hashlib.sha256).hexdigest()[:16]
    try:
        # Written by one node only where the two replicate (a row written on both at once
        # would stop the replication on its key).
        if not store.get_meta('seal:fp') and (CONFIG.get('ha_mode') != 'replicated' or ha_lead(store)):
            sql = {'mariadb': 'INSERT IGNORE INTO meta (k, v) VALUES (?, ?)',
                   'sqlite': 'INSERT OR IGNORE INTO meta (k, v) VALUES (?, ?)'}.get(
                store.db.engine, 'INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT DO NOTHING')
            store.db.run(sql, ('seal:fp', fp))
        there = store.get_meta('seal:fp')
    except Exception as e:                              # noqa: BLE001
        log('the mark of the key could not be kept: %s' % e, 'warn')
        return
    k = 'seal:bad:' + node_name()
    if there and there != fp:
        log('this node seals with another key than the one the database was sealed with (%s): '
            'what the other node sealed cannot be opened here - copy its key to %s and start '
            'again' % (there, sealing_key_path()), 'error')
        store.add_event('starting and stopping', '%s has another key than the database\'s: copy '
                        'the key of the other node to %s' % (node_name(), sealing_key_path()), 'bad')
        store.set_meta(k, json.dumps({'at': time.time(), 'here': fp, 'there': there}))
    elif store.get_meta(k):
        store.drop_meta(k)


def node_file_has(store, node, k):
    """Whether node `node` has setting `k` from its own config.json (1.0.336): this one's own
    file, another's as its heartbeat says."""
    if node == node_name():
        return k in (FILE_KEYS or ())
    try:
        beat = json.loads(store.get_meta('node:' + node) or '{}')
    except ValueError:
        return False
    return isinstance(beat, dict) and k in (beat.get('own_file') or [])


CLI_EVENTS_FILE = RUN_DIR / 'cli-events.jsonl'
CLI_EVENTS_MOST = 256 * 1024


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
    """An event written on the command line (the console too) put by for the daemon to send to
    the SIEM and isemon (1.0.331): only the daemon sends, and it was told of its own events
    alone - a password set, an account removed, the cluster paused on the console went nowhere."""
    import fcntl
    line = (json.dumps({'kind': str(kind), 'words': str(words), 'level': str(level or 'info'),
                        'who': str(who or '')}, ensure_ascii=False) + '\n').encode('utf-8')
    try:
        fd = os.open(str(CLI_EVENTS_FILE), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW,
                     0o660)
    except OSError:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if os.geteuid() == 0 and os.fstat(fd).st_uid == 0:
            # Made by root (the HA commands, 1.0.357): the otp account's, or the daemon could
            # never take it, nor the next command add to it.
            ids = service_ids()
            if ids:
                os.fchown(fd, ids[0], ids[1])
        if os.fstat(fd).st_size + len(line) <= CLI_EVENTS_MOST:
            os.write(fd, line)
    except OSError:
        pass
    finally:
        os.close(fd)


def cli_events_take():
    """[(kind, words, level, who)] put by on the command line, the file emptied (1.0.331)."""
    import fcntl
    try:
        fd = os.open(str(CLI_EVENTS_FILE), os.O_RDWR | os.O_NOFOLLOW)
    except OSError:
        return []
    data = b''
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        while True:
            got = os.read(fd, 65536)
            if not got:
                break
            data += got
        if data:
            os.ftruncate(fd, 0)
    except OSError:
        return []
    finally:
        os.close(fd)
    out = []
    for raw in data.splitlines():
        try:
            e = json.loads(raw.decode('utf-8'))
            out.append((str(e['kind']), str(e['words']), str(e.get('level') or 'info'),
                        str(e.get('who') or '')))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def names_nfc_asked(store):
    """The lead: names put in one form when the other node asked (1.0.327) - it put an old
    copy back. Each ask taken away only as it was read: one made again meanwhile stays."""
    if CONFIG.get('ha_mode') != 'replicated' or not ha_lead(store):
        return
    asks = store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'names:nfc:ask%'")
    if not asks:
        return
    names_nfc_kept(store)
    for r in asks:
        store.db.run('DELETE FROM meta WHERE k = ? AND v = ?', (r['k'], r['v']))


def names_nfc_kept(store):
    """Once (1.0.224): a token whose name was written with its letters decomposed (Z + ˇ,
    sent so by a client before 1.0.222) is renamed to the composed form every name is looked
    up by since 1.0.222 - it was found by nobody any more: not signed in with, not dropped,
    not backed up. Renamed as the pages rename one: its key and recovery codes sealed again
    to the new name, its log and what was kept aside under the old name moved with it. A
    composed name taken already: left, and said. One node does it; the other gets it by
    replication."""
    key = 'names:nfc:done'
    # At every start (1.0.226), not once for good: a version before 1.0.222 run on the
    # database since, or an old copy put back, brought decomposed names again. Only the names
    # that are not ASCII are looked at - cheap.
    if not ha_lead(store):
        # A copy put back here, the node that is not the lead (1.0.327): its names stayed as
        # they were until the lead started again - nobody found those tokens meanwhile. The
        # lead is asked: a key of this node's own, the lead does it on its next look.
        if any(not str(n.get('name') or '').isascii() and norm_name(n['name']) != n['name']
               for n in store.db.rows('SELECT name FROM tokens')):
            store.set_meta('names:nfc:ask' + NODE_KEY_SEP + node_name(), str(time.time()))
        return
    if not sealing_key():
        # Not without the key that opens the tokens (1.0.225): their keys would stay sealed
        # to the old name, and could not be opened when the key was put back.
        return
    moved, left = [], []
    for n in store.db.rows('SELECT id, name FROM tokens'):
        was = str(n.get('name') or '')
        if was.isascii():
            continue
        to = norm_name(was)
        if to == was:
            continue
        r = store.db.row('SELECT * FROM tokens WHERE id = ?', (n['id'],))
        if not r:
            continue
        if store.db.value('SELECT 1 FROM tokens WHERE name = ?', (to,)):
            store.add_event('tokens', 'the token %r has the same name as %s written another way - '
                            'left as it is: drop one of them' % (was, to), 'warn', who='otp (upgrade)')
            continue
        old_b, new_b = token_bind(was), token_bind(to)
        fields = {'name': to}
        unopened = False
        for col in ('secret', 'pending_secret'):
            if r.get(col):
                plain = unseal_secret(r[col], old_b)
                if plain:
                    fields[col] = seal_secret(plain, new_b)
                else:
                    unopened = True
        if unopened:
            # Its key does not open here (another key, a copy from elsewhere): left as it is,
            # and asked again at the next start (1.0.225).
            left.append(was)
            continue
        # As the pages show them (1.0.225): a code used on the other node, still unused in
        # this node's sealed copy, stays used.
        codes = codes_open(r)
        if codes is not None:
            fields['scratch'] = json.dumps([scratch_hash(to, c['c']) for c in codes if not c.get('used')])
            fields['scratch_sealed'] = seal_codes(codes, new_b)
            fields['scratch_left'] = len(json.loads(fields['scratch']))
        # Codes never sealed to be made again keep their hashes: found under the old form of
        # the name (scratch_find, 1.0.225) - not thrown away without a word.
        pend = open_codes(r.get('pending_scratch'), old_b)
        if pend is not None:
            fields['pending_scratch'] = seal_codes(pend, new_b)
        store.db.update('tokens', r['id'], fields)
        store.db.run('UPDATE otp_log SET name = ? WHERE name = ?', (to, was))
        for pre in ('disabled_from:', 'staged:', 'mailed:', 'scratchclear:'):
            store.db.run('UPDATE meta SET k = ? WHERE k = ?', (pre + to, pre + was))
        moved.append(to)
    if moved:
        store.add_event('tokens', 'the names of %d token(s) put in one form of their letters, as they '
                        'are looked up: %s' % (len(moved), ', '.join(moved[:20])), 'info', who='otp (upgrade)')
    if left:
        store.add_event('tokens', 'the names of %d token(s) could not be put in one form of their '
                        'letters - their keys do not open with the key in use: %s'
                        % (len(left), ', '.join(left[:20])), 'warn', who='otp (upgrade)')
        return                          # asked again at the next start
    store.set_meta(key, '1')


def names_letters_kept(daemon):
    """Once, on the first start of a version that checks the letters of names
    (1.0.155): where tokens or accounts with accents or other languages' letters
    are there already and nobody chose either setting, they are switched on as
    those names need - so an upgrade does not shut those people out of the VPN.
    A new server starts with both off. One node of a cluster does it; the other
    gets it by replication."""
    store = daemon.store
    key = 'names:letters:checked'
    if store.get_meta(key) is not None or not ha_lead(store):
        return
    saved = store.settings_saved()
    if 'names_czsk_letters' in saved:
        store.set_meta(key, '1')
        return
    home = other = 0
    for table in ('tokens', 'accounts'):
        for r in store.db.rows('SELECT name FROM %s' % table):
            # By the composed form (1.0.226): Z + a caron apart was taken for another language.
            n = unicodedata.normalize('NFC', str(r['name'] or ''))
            if all(ord(c) < 128 for c in n):
                continue
            if all(ord(c) < 128 or c in NAME_LETTERS_HOME for c in n):
                home += 1
            else:
                other += 1
    want = {}
    if other and 'names_any_letters' not in saved:
        # (1.0.154 took Czech and Slovak letters by itself, and others only
        # when names_any_letters was switched on - a choice made then stays.)
        want['names_any_letters'] = 1
    if home or (other and 'names_any_letters' in saved):
        want['names_czsk_letters'] = 1
    if want:
        daemon.save_settings(want, by='otp (upgrade)')
        store.add_event('settings', 'names with %s are here already (%d token(s) and account(s)): '
                        '%s switched on so that they still sign in - switch it off on Settings - '
                        'The tokens if they should not' % (
                            'letters of other languages' if other else 'Czech or Slovak letters',
                            home + other, ', '.join(sorted(want))), 'warn', who='otp')
    store.set_meta(key, '1')


# 1.0.252: the verify's (a backup opened, its key in it), uploads, restores, the MariaDB dump, ACME's,
# the command line's - left by a restart in the middle of them, for good.
STALE_WORK = ('otp-rbackup-', 'otp-putback-', 'otp-download-', 'otp-dl-', 'otp-peek-',
              'otp-fetch-', 'otp-verify-', 'otp-upload-', 'otp-restore-', 'otp-sql-', 'otp-acme-',
              'otp-dns-', '.otp-cli-')


def stale_work_away(older=6 * 3600):
    """What a backup, a download or a putting back left in the state folder
    when the program stopped in the middle of it (1.0.146) - a copy of the
    database, unlocked, for nobody. Hours old only: the command line may be
    at one just now."""
    try:
        items = list(STATE_DIR.iterdir())
    except OSError:
        return
    for p in items:
        if not p.name.startswith(STALE_WORK):
            continue
        try:
            if time.time() - p.lstat().st_mtime < older:
                continue
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(str(p), ignore_errors=True)
            else:
                p.unlink()
            log('left from before, taken away: %s' % p.name, 'info')
        except OSError:
            pass


def _legacy_root(root):
    root = Path(root)
    for cand in (root, root / 'otp', root / 'otp' / 'otp'):
        if (cand / 'etc' / 'raddb').is_dir() or (cand / 'etc' / 'totpcgi').is_dir():
            return cand
    raise ValueError('%s holds no etc/raddb or etc/totpcgi' % root)


def _conf_no_comments(text):
    """FreeRADIUS text without its # comments - a # inside quotes kept (1.0.146):
    secret = "has#hash" is a secret, not "has"."""
    out, quote = [], ''
    for line in str(text or '').splitlines():
        keep, i = [], 0
        while i < len(line):
            ch = line[i]
            if quote:
                keep.append(ch)
                if ch == '\\' and i + 1 < len(line):
                    keep.append(line[i + 1])
                    i += 1
                elif ch == quote:
                    quote = ''
            elif ch in '"\'':
                quote = ch
                keep.append(ch)
            elif ch == '#':
                break
            else:
                keep.append(ch)
            i += 1
        quote = ''                      # a quote never runs over a line
        out.append(''.join(keep))
    return '\n'.join(out)


def parse_clients_conf(text):
    """FreeRADIUS clients.conf as [{name, address, secret, shortname}]. Only
    what is set at the top of a client block counts: a block inside it
    (limit { ... }) is passed over (1.0.146) - it used to end the client
    there and leave its secret behind."""
    out = []
    body = _conf_no_comments(text)
    for m in re.finditer(r'(?m)^\s*client\s+(\S+)\s*\{', body):
        key, depth, i, top = m.group(1), 1, m.end(), []
        quote = ''
        while i < len(body) and depth:
            ch, was = body[i], depth
            if quote:
                if ch == '\\':
                    if depth == 1:
                        top.append(body[i:i + 2])
                    i += 2
                    continue
                if ch == quote or ch == '\n':
                    quote = ''
            elif ch in '"\'':
                quote = ch
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if not depth:
                    break
            if depth == 1 and was == 1:
                top.append(ch)
            i += 1
        inside = ''.join(top)
        vals = {}
        for a, b in re.findall(r'^\s*([A-Za-z_0-9]+)\s*=\s*(.+?)\s*$', inside, re.M):
            b = b.strip()
            if len(b) >= 2 and b[0] == b[-1] and b[0] in '"\'':
                b = b[1:-1].replace('\\' + b[0], b[0])
            vals[a.strip().lower()] = b
        addr = vals.get('ipaddr') or vals.get('ipv4addr') or vals.get('ipv6addr') or key
        # FreeRADIUS 2's netmask (1.0.337): the network, not its first address alone.
        mask = str(vals.get('netmask') or '').strip()
        if mask.isdigit() and '/' not in addr:
            addr = '%s/%s' % (addr, mask)
        out.append({'name': vals.get('shortname') or key, 'address': addr,
                    'secret': vals.get('secret', ''),
                    # As FreeRADIUS takes it (1.0.337): true, on, Yes - the client lost the rule
                    # that it must sign (BlastRADIUS) on import.
                    'require_ma': 1 if str(vals.get('require_message_authenticator') or '').strip()
                    .lower() in ('yes', 'true', 'on', '1') else 0})
    return out


def parse_hints(text):
    """The realm FreeRADIUS's hints file adds to names, by NAS address."""
    out = {}
    lines = str(text or '').splitlines()
    for i, line in enumerate(lines):
        m = re.match(r'^\s*DEFAULT\s+NAS-IP-Address\s*==\s*"?([0-9a-fA-F.:]+)"?', line)
        if not m:
            continue
        for nxt in lines[i + 1:i + 4]:
            r = re.search(r'User-Name\s*:?=\s*"%\{User-Name\}@([^"]+)"', nxt)
            if r:
                out[m.group(1)] = r.group(1)
                break
    return out


def parse_handler_yaml(text):
    """What the old Perl handler was told about the directory."""
    got = {'hosts': [], 'groups': []}
    in_list = None
    for raw in str(text or '').splitlines():
        line = _conf_no_comments(raw).rstrip()
        if not line.strip():
            continue
        m = re.match(r'^(\w+)\s*:\s*(.*)\Z', line.strip())
        if m and not line.startswith(' '):
            k, v = m.group(1), m.group(2).strip().strip("'\"")
            in_list = k if not v else None
            got[k] = v
            continue
        m = re.match(r'^\s*-\s*[\'"]?(.*?)[\'"]?\s*\Z', line)
        if m and in_list:
            got.setdefault(in_list + '_list', []).append(m.group(1))
    hosts = got.get('ldaphosts_list') or []
    got['hosts'] = [re.sub(r'^ldaps?://', '', h).rstrip('/') for h in hosts]
    got['tls'] = 'ldaps' if any(h.startswith('ldaps') for h in hosts) else 'none'
    groups = []
    for f in got.get('groupSearch_list') or []:
        m = re.search(r'\(cn=([^)]+)\)', f, re.I)
        if m:
            groups.append(m.group(1))
    got['groups'] = groups
    return got


def bind_tokens(store, trusted=False):
    """Every token's secrets sealed again tied to its name (1.0.33), where
    they were sealed the old way, without it; then the old way is no longer
    taken for a token at all. Run at start and after a restore (`trusted`: a copy, an import put
    in here by otp itself)."""
    cols = ('secret', 'pending_secret', 'scratch_sealed', 'pending_scratch')
    done = left = 0
    # With the guard on, once only (1.0.248): at every start a key written into a token's row by
    # somebody without secrets.key was sealed - and from then on it opened the door. Sealed at the
    # first start with the guard on (what was there before it); after that, refused.
    _dbguard_load()
    hold = dbguard_on() and not trusted and ('tokens' in (DBGUARD.get('adopted') or []) or
                                             not DBGUARD.get('had_file'))
    held = []
    try:
        # ...and one never sealed at all (1.0.101): sealed now, so that from
        # here on a value not sealed is taken for no token - a row written
        # into the database (by replication, by a restore) with a key its
        # writer knows no longer opens the door.
        rows = store.db.rows("SELECT id, name, %s FROM tokens WHERE %s"
                             % (', '.join(cols), ' OR '.join(
                                 "%s LIKE 'sealed:1:%%' OR (%s <> '' AND %s NOT LIKE 'sealed:%%')"
                                 % (c, c, c) for c in cols)))
    except Exception as e:                              # noqa: BLE001
        log('the tokens could not be read to seal them again: %s' % e, 'warn')
        return
    for r in rows:
        fields = {}
        for c in cols:
            v = r.get(c)
            if hold and isinstance(v, str) and v and not v.startswith(SEALED2):
                held.append(r['name'])
                continue
            if isinstance(v, str) and v.startswith(SEALED):
                plain = unseal_secret(v)
                if plain is None:
                    left += 1
                    continue
                fields[c] = seal_secret(plain, token_bind(r['name']))
            elif isinstance(v, str) and v and not v.startswith('sealed:'):
                fields[c] = seal_secret(v, token_bind(r['name']))
        if fields:
            # Only if still as read: the other node may have done it already.
            sets = ', '.join('%s = ?' % c for c in fields)
            conds = ' AND '.join('%s = ?' % c for c in fields)
            store.db.run('UPDATE tokens SET %s WHERE id = ? AND %s' % (sets, conds),
                         list(fields.values()) + [r['id']] + [r[c] for c in fields])
            done += 1
    if done:
        log('%d token(s) sealed again, tied to their names' % done)
    if held:
        names = sorted(set(held))
        log_sparing('bind-held', 'tokens with a key in their row that otp did not seal - not taken '
                    '(the guard of root\'s actions is on): %s' % ', '.join(names)[:600], 'error', every=3600)
        try:
            store.add_event('security', 'token(s) whose key in the database was not sealed by otp - '
                            'not taken: %s' % ', '.join(names)[:600], 'bad')
        except Exception:                               # noqa: BLE001
            pass
    if dbguard_on() and 'tokens' not in (DBGUARD.get('adopted') or []):
        with DBGUARD['lock']:
            DBGUARD['adopted'] = sorted(set(DBGUARD.get('adopted') or []) | {'tokens'})
            DBGUARD['dirty'] = time.time()
        dbguard_flush(force=True)
    if not left:
        BIND_STRICT['tokens'] = True
    else:
        log('%d sealed value(s) of tokens do not open with this key and were left as they are'
            % left, 'warn')


def import_legacy(store, root, by='import', replace=False, say=print):
    """Everything the old server held, into this one. Returns counts."""
    base = _legacy_root(root)
    done = collections.Counter()
    raddb = base / 'etc' / 'raddb'
    hints = parse_hints((raddb / 'hints').read_text(errors='replace')) \
        if (raddb / 'hints').exists() else {}
    realms_seen = set(hints.values())
    # ---- the directory and the realm -----------------------------------
    yaml_file = raddb / 'totpcgi-handler.yaml'
    directory = ''
    if yaml_file.exists():
        y = parse_handler_yaml(yaml_file.read_text(errors='replace'))
        if y['hosts'] and y.get('userSearchBase'):
            directory = 'AD'
            if not store.directory(directory) or replace:
                old = store.directory(directory)
                store.directory_save({
                    'id': old['id'] if old else None, 'name': directory,
                    'hosts': ', '.join(y['hosts']), 'tls': y['tls'],
                    'port': 636 if y['tls'] == 'ldaps' else 389, 'verify': 1,
                    'base': y.get('userSearchBase'), 'bind_dn': y.get('bindDN', ''),
                    'bind_pw': y.get('bindPassword', ''), 'user_attr': 'sAMAccountName',
                    'nested': 0,
                    'note': 'brought over from totpcgi-handler.yaml'}, by)
                done['directories'] += 1
                say('directory %s: %s (base %s, signing in as %s). Its certificate is '
                    'checked: import the certificate authority that signed the domain '
                    'controllers’ certificates, or switch the check off.'
                    % (directory, ', '.join(y['hosts']), y.get('userSearchBase'),
                       y.get('bindDN')))
            lookup = 'upn' if 'userPrincipalName' in str(y.get('search') or
                                                          y.get('userAttribute') or '') \
                else 'sam'
            for suffix in sorted(realms_seen) or ['*']:
                # Of any letters (1.0.337): CORP.CZ in the hints, corp.cz kept - imported again,
                # the realm was made twice, refused, and nothing after it imported.
                if any(str(r.get('suffix')).lower() == suffix.lower() for r in store.realms()) and \
                        not replace:
                    continue
                old = next((r for r in store.realms()
                            if str(r.get('suffix') or '').lower() == suffix.lower()), None)
                # One that cannot be made said, the rest imported (1.0.339), as a client is: it
                # stopped the import, and the clients, settings and tokens never came.
                try:
                    store.realm_save({
                        'id': old['id'] if old else None, 'name': suffix if suffix != '*'
                        else 'default', 'suffix': suffix, 'directory': directory,
                        'lookup': lookup, 'auth_mode': 'otp', 'check_disabled': 1, 'nested': 0,
                        'groups': [{'group': g, 'reply': ''} for g in y['groups']],
                        'token_name': 'whole',
                        'note': 'brought over: the code alone, then the user filter and the '
                                'group filter the old handler applied'}, by)
                except ValueError as e:
                    say('realm %s: not imported - %s' % (suffix, e))
                    continue
                done['realms'] += 1
                say('realm %s: %d group(s), looked up by %s' % (suffix, len(y['groups']),
                                                                lookup))
    # ---- the clients ---------------------------------------------------------
    if (raddb / 'clients.conf').exists():
        for c in parse_clients_conf((raddb / 'clients.conf').read_text(errors='replace')):
            try:
                net = address_net(c['address'])
            except ValueError:
                say('client %s: %r is not an address, left out' % (c['name'], c['address']))
                continue
            plain = str(net.network_address) if net.num_addresses == 1 else str(net)
            realm = hints.get(plain, '')
            if plain in ('127.0.0.1', '::1') and not realm:
                realm = hints.get('127.0.0.1', '')
            name = c['name'] if c['name'] != c['address'] else (
                'localhost' if plain == '127.0.0.1' else plain)
            old = next((x for x in store.clients() if x['name'].lower() == name.lower()), None)
            if old and not replace:
                say('client %s: there is one already, left as it is' % name)
                continue
            # Another client at the very same address (1.0.103): two of the
            # same width, the one named first wins - the NAS already here
            # would have been answered with the imported one's secret.
            same = next((x for x in store.clients() if (not old or x['id'] != old['id']) and
                         str(x.get('address') or '').strip().lower() == plain.lower()), None)
            if same:
                say('client %s: %s is the address of the client %s here already, left out'
                    % (name, plain, same['name']))
                continue
            try:
                store.client_save({'id': old['id'] if old else None, 'name': name,
                                   'address': plain, 'secret': c['secret'], 'realm': realm,
                                   'require_ma': c['require_ma'], 'enabled': 1,
                                   'note': 'brought over from clients.conf'}, by)
            except ValueError as e:
                # One client this cannot take (no secret, a name it refuses)
                # leaves the others to come over (1.0.146).
                say('client %s: left out - %s' % (name, e))
                continue
            done['clients'] += 1
            say('client %s: %s%s' % (name, plain, (', names get @' + realm) if realm else ''))
    # ---- the settings ----------------------------------------------------------
    prov = base / 'etc' / 'totpcgi' / 'provisioning.conf'
    if prov.exists():
        text = prov.read_text(errors='replace')
        def ini(key):
            m = re.search(r'^\s*%s\s*=\s*(.+?)\s*$' % key, text, re.M)
            return m.group(1) if m else None
        changes = {}
        if ini('totp_issuer'):
            changes['totp_issuer'] = ini('totp_issuer')
        if ini('window_size'):
            try:
                changes['totp_window'] = max(0, (int(ini('window_size')) - 1) // 2)
            except ValueError:
                pass
        if ini('rate_limit'):
            m = re.match(r'(\d+)\s*,\s*(\d+)', ini('rate_limit'))
            if m:
                changes['rate_limit_tries'] = int(m.group(1))
                changes['rate_limit_s'] = int(m.group(2))
        if ini('scratch_tokens_n'):
            try:
                changes['scratch_count'] = int(ini('scratch_tokens_n'))
            except ValueError:
                pass
        if realms_seen:
            r = sorted(realms_seen)[0]
            changes['portal_realm'] = r
            changes['portal_hint'] = 'login@%s' % r
        # Each one by itself, brought into the range this version takes, and
        # one saved here already kept unless --replace (1.0.103): a window of
        # 25 stopped the import half done, with no token brought over.
        saved = store.settings_saved()
        taken = {}
        for k, v in changes.items():
            if k in saved and not replace:
                say('setting %s: set here already (%s), left as it is' % (k, saved[k]))
                continue
            shape = TUNABLE.get(k)
            if isinstance(shape, tuple) and len(shape) == 2 and all(
                    isinstance(x, int) for x in shape) and isinstance(v, int):
                if not shape[0] <= v <= shape[1]:
                    say('setting %s: %s is more than this version takes - %s'
                        % (k, v, min(max(v, shape[0]), shape[1])))
                    v = min(max(v, shape[0]), shape[1])
            try:
                v = check_setting(k, v)
            except BadSetting as e:
                say('setting %s: left out (%s)' % (k, e))
                continue
            store.save_setting(k, v, by)
            CONFIG[k] = v
            taken[k] = v
            done['settings'] += 1
        if taken:
            say('settings: %s' % ', '.join('%s=%s' % kv for kv in sorted(taken.items())))
    # ---- the tokens -------------------------------------------------------------
    for folder in (base / 'etc' / 'totpcgi' / 'totp',):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob('*.totp')):
            name = f.name[:-5]
            try:
                said = import_totp(store, name, f.read_text(errors='replace'), by, replace)
                done['tokens' if said.startswith('imported') else 'tokens_kept'] += 1
            except ValueError as e:
                say('%s: %s' % (f.name, e))
                done['tokens_bad'] += 1
    loose = sorted((base / 'etc' / 'totpcgi').glob('*.totp')) \
        if (base / 'etc' / 'totpcgi').is_dir() else []
    if loose:
        say('left alone, outside the totp folder the old server read: %s'
            % ', '.join(f.name for f in loose))
    store.add_event('import', 'brought over from %s: %s' % (
        root, ', '.join('%s %d' % kv for kv in sorted(done.items())) or 'nothing'), who=by)
    return done


# ---------------------------------------------------------------------------
# Copies of the database
# ---------------------------------------------------------------------------
BACKUP_ROOM_MIN = 128 << 20


def backup_room_check(store, folder=None):
    """Room left for a copy without filling the disk (1.0.149): a full disk
    under a SQLite database refused every sign-in until space was freed.
    What the copy may take - the database file itself at most - and 128 MB
    more must stay free."""
    try:
        free = shutil.disk_usage(str(folder or BACKUP_DIR)).free
    except OSError:
        return
    size = 0
    if store.db.engine == 'sqlite':
        try:
            size = os.path.getsize(str(store.db.path))
        except (OSError, TypeError):
            size = 0
    need = size + BACKUP_ROOM_MIN
    if free < need:
        raise ValueError('there is no room for a copy in %s: %d MB free, %d MB needed so that '
                         'the disk is not filled under the database - take old copies away, '
                         'or give the disk more room' % (folder or BACKUP_DIR, free >> 20,
                                                         need >> 20))


def make_backup(store, why='by hand', by=''):
    """A copy of everything into the backups folder - and the key that opens
    the tokens beside it, because one without the other is nothing."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_room_check(store)
    stamp_ = datetime.now().strftime('%Y%m%d-%H%M%S')
    # A name of its own (two in one second overwrote each other) and written
    # under another until it is whole (1.0.59): a half file counted as a
    # kept copy and pushed a good one out.
    # The name taken with O_EXCL (1.0.61): two processes - the daemon's
    # nightly copy and a root --backup - in the same second both saw it free.
    base = stamp_
    for suffix in [''] + ['-' + c for c in 'bcdefghijklmnopqrstuvwxyz']:
        stamp_ = base + suffix
        out = BACKUP_DIR / ('otp-%s.json.gz' % stamp_)
        try:
            os.close(os.open(str(out), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640))
            break
        except FileExistsError:
            continue
    else:
        raise ValueError('no free name for a copy in %s' % BACKUP_DIR)
    # A name nobody can have put there first, opened without following a
    # link, its mode and owner set on the open file (1.0.101): run by root
    # (--ha-resync, --backup) in a folder the service's account can write,
    # the name it wrote to was the service account's to point anywhere.
    part = BACKUP_DIR / ('.otp-%s-%s.json.gz.part' % (stamp_, secrets.token_hex(6)))
    owner = service_ids() if os.geteuid() == 0 else None
    try:
        fd = os.open(str(part), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
        os.fchmod(fd, 0o640)
        if owner:
            os.fchown(fd, owner[0], owner[1])
        with os.fdopen(fd, 'wb') as raw_f:
            dump_tables(store.db, raw_f)
        os.replace(str(part), str(out))
    except BaseException:
        try:
            out.unlink()            # the empty name taken, given back
        except OSError:
            pass
        raise
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    key = sealing_key()
    if key:
        # Made by root on the command line (1.0.59): the service's own, or
        # the pages could neither list, download nor put it back.
        write_replacing(BACKUP_DIR / ('otp-%s.key' % stamp_), key.hex() + '\n', 0o600,
                        owner=owner)
    keep = int(CONFIG.get('backup_keep') or 14)
    copies = sorted(list(BACKUP_DIR.glob('otp-*.json.gz')) + list(BACKUP_DIR.glob('opt-*.json.gz')),
                    key=lambda f: f.stat().st_mtime)
    for old in copies[:-keep] if len(copies) > keep else []:
        for f in (old, old.with_name(old.name.replace('.json.gz', '.key'))):
            try:
                f.unlink()
            except OSError:
                pass
    store.add_event('backups', 'a copy of the database was made (%s): %s' % (why, out.name),
                    who=by)                             # who (1.0.357)
    return out


def backups():
    if not BACKUP_DIR.is_dir():
        return []
    out = []
    for f in sorted(list(BACKUP_DIR.glob('otp-*.json.gz')) + list(BACKUP_DIR.glob('opt-*.json.gz')),
                   key=lambda f: f.stat().st_mtime, reverse=True):
        st = f.stat()
        out.append({'name': f.name, 'size': st.st_size, 'at': st.st_mtime,
                    'key': f.with_name(f.name.replace('.json.gz', '.key')).exists()})
    return out


# ---------------------------------------------------------------------------
# PHP and php2shell, as the daemon can tell from outside it
# ---------------------------------------------------------------------------
# The pages say what version of PHP they run on, and a version below the
# fixed ones (8.2.35, 8.3.36, 8.4.27, 8.5.12) is "may be affected" - because a
# distribution that backported the fix keeps its old number. The packages'
# own changelog says whether the fix is in, and the daemon can read it where
# PHP cannot: so the warning on the pages goes away when the fix is there.
PHP_FIXED = {'8.2': (8, 2, 35), '8.3': (8, 3, 36), '8.4': (8, 4, 27), '8.5': (8, 5, 12)}
_PHP_STATE = {'at': 0, 'state': None}


_SOFTWARE = {'at': 0.0, 'state': None}


def _first_line(cmd, timeout=5):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ''
    text = (r.stdout or '') + (r.stderr or '')
    return (text.strip().splitlines() or [''])[0].strip()[:200]


def software_info(store=None):
    """What _software_now found, made in a thread of its own once in 10 minutes
    (1.0.186): asked in the heartbeat, its ten programs (5 s each at most) and
    the database's version held the main loop, and the other node took this
    one for gone."""
    now = time.time()
    if now - _SOFTWARE.get('full_at', 0) > 600 and not _SOFTWARE.get('busy'):
        _SOFTWARE['busy'] = True

        def go():
            try:
                _SOFTWARE['full'] = _software_now(store)
                _SOFTWARE['full_at'] = time.time()
            except Exception:                           # noqa: BLE001
                _SOFTWARE['full_at'] = time.time()
            finally:
                _SOFTWARE['busy'] = False
        threading.Thread(target=go, name='otp-software', daemon=True).start()
    return dict(_SOFTWARE.get('full') or {'otp': __version__})


def _software_now(store=None):
    """What this node runs on (1.0.99): otp, its Python and the modules it
    uses, the libraries under them, the programs beside it and the system -
    for Settings → About, of every node. Asked at most once an hour."""
    if time.time() - _SOFTWARE['at'] < 3600 and _SOFTWARE['state'] is not None:
        out = dict(_SOFTWARE['state'])
    else:
        import platform
        import sqlite3
        out = {'otp': __version__,
               'python': '%s %s' % (platform.python_implementation(), platform.python_version()),
               'python_path': os.path.realpath(sys.executable),
               'openssl': ssl.OPENSSL_VERSION, 'sqlite': sqlite3.sqlite_version,
               'kernel': '%s %s' % (platform.system(), platform.release()),
               'arch': platform.machine(), 'modules': {}, 'programs': {}}
        try:
            with open('/etc/os-release', encoding='utf-8') as f:
                rel = dict(l.strip().split('=', 1) for l in f if '=' in l)
            out['os'] = rel.get('PRETTY_NAME', '').strip('"')
        except OSError:
            out['os'] = ''
        for mod, attr in (('psycopg2', '__version__'), ('pymysql', '__version__'),
                          ('colorama', '__version__')):
            try:
                m = __import__(mod)
                v = str(getattr(m, attr, '') or '').split(' ')[0]
                if mod == 'psycopg2':
                    lib = getattr(m, '__libpq_version__', 0)
                    if lib:
                        v += ' (libpq %d.%d)' % (lib // 10000, lib % 10000 // 100 if lib < 100000
                                                 else lib % 100)
                out['modules'][mod] = v
            except Exception:                           # noqa: BLE001
                out['modules'][mod] = ''
        progs = (('nginx', ['nginx', '-v']), ('php', ['php', '-v']),
                 ('php-fpm', None), ('keepalived', ['keepalived', '--version']),
                 ('pg_dump', ['pg_dump', '--version']),
                 ('mariadb-dump', ['mariadb-dump', '--version']),
                 ('openssl', ['openssl', 'version']), ('systemd', ['systemctl', '--version']),
                 ('iptables', ['iptables', '--version']),
                 ('firewalld', ['firewall-cmd', '--version']))
        for name, cmd in progs:
            if name == 'php-fpm':
                import glob
                fpm = sorted(glob.glob('/usr/sbin/php-fpm*') + glob.glob('/usr/sbin/php*-fpm*'))
                line = _first_line([fpm[-1], '-v']) if fpm else ''
            else:
                exe = shutil.which(cmd[0]) or next((p for p in ('/usr/sbin/' + cmd[0], '/sbin/' + cmd[0])
                                                    if os.path.exists(p)), None)
                line = _first_line([exe] + cmd[1:]) if exe else ''
            m = re.search(r'(\d+\.\d+(?:\.\d+)?[^\s,()]*)', line or '')
            if m and not re.search(r'(?i)denied|not found|error', line):
                out['programs'][name] = m.group(1)
            elif name == 'systemd':
                m = re.search(r'^systemd\s+(\d+)', line or '')
                if m:
                    out['programs'][name] = m.group(1)
        _SOFTWARE.update(at=time.time(), state=dict(out))
    # What changes without a restart, asked each time it is wanted.
    if store is not None:
        try:
            out['database'] = store.db.version() or ''
        except Exception:                               # noqa: BLE001
            pass
    try:
        out['php_cli'] = (php_state() or {}).get('version') or ''
    except Exception:                                   # noqa: BLE001
        pass
    return out


def php_state():
    if time.time() - _PHP_STATE['at'] < 3600 and _PHP_STATE['state'] is not None:
        return _PHP_STATE['state']
    out = {'version': '', 'fixed': None, 'how': ''}
    php = shutil.which('php') or next((p for p in ('/usr/bin/php', '/usr/local/bin/php')
                                       if os.path.exists(p)), None)
    if php:
        try:
            out['version'] = subprocess.run([php, '-r', 'echo PHP_VERSION;'], capture_output=True,
                                            text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    m = re.match(r'^(\d+)\.(\d+)\.(\d+)', out['version'])
    if m:
        v = tuple(int(x) for x in m.groups())
        want = PHP_FIXED.get('%d.%d' % v[:2])
        if want and v >= want or (not want and v[:2] > (8, 5)):
            out.update(fixed=True, how='version')
    if not out['fixed']:
        said = ''
        rpm = shutil.which('rpm')
        if rpm:
            for pkg in ('php-fpm', 'php-common'):
                try:
                    said += subprocess.run([rpm, '-q', '--changelog', pkg], capture_output=True,
                                           text=True, timeout=20).stdout
                except (OSError, subprocess.SubprocessError):
                    pass
        else:
            import gzip
            import glob
            for f in glob.glob('/usr/share/doc/php*-fpm/changelog.Debian.gz') + glob.glob(
                    '/usr/share/doc/php*-common/changelog.Debian.gz'):
                try:
                    with gzip.open(f, 'rt', errors='replace') as g:
                        said += g.read(200000)
                except OSError:
                    pass
        if 'CVE-2026-109618' in said:
            out.update(fixed=True, how='changelog')
        elif out['version']:
            out['fixed'] = False
    _PHP_STATE.update(at=time.time(), state=out)
    return out


# ---------------------------------------------------------------------------
# The daemon
# ---------------------------------------------------------------------------

class ReaderBusy(Exception):
    """The connection of the pages' lists did not come free in time (1.0.265)."""


class Daemon(object):
    def __init__(self, store, serve=True):
        self.store = store
        self.serving = serve        # the daemon itself, not the command line (1.0.188)
        # RADIUS on a connection of its own (1.0.136) - the serving daemon
        # only; the command line keeps its one.
        if serve:
            store.db.lanes_on = True
        self._reader = None
        self._reader_lock = threading.Lock()
        self.started = time.time()
        self.stop_flag = threading.Event()
        self.shipper = None
        self.siem = None
        self.sshgate = None
        self.snmp = None
        _HS_WAIVE['store'][0] = store       # the exceptions to high security read from it
        self.dirs = {}
        self.reload_directories()
        self.tokens = Tokens(store)
        self.auth = Authenticator(store, self.tokens, self.dirs)
        self.radius = None
        self.api = None
        self.serial = 0
        self.conf_serial = store.get_meta('conf_serial', '0')
        # When the settings were read in, and the last "say it now" seen (1.0.246): each card of
        # Settings shows whether every node has in what is saved.
        self.conf_loaded_at = time.time()
        self.beat_asked_seen = store.get_meta('beat_asked', '')
        self.login_fails = collections.defaultdict(list)
        # What each count is (1.0.112): its limit, how long it lasts, and the
        # names tried from an address / the addresses a name was tried from -
        # for Settings - Accounts - Locked out.
        self.login_info = {}
        if serve:
            self.shipper = Shipper()
            self.siem = Siem()
            self.tokens.on_check = self.shipper.token_line
            # Both told of each event (1.0.166); each only queues it.
            store.on_event = lambda *a, _s=(self.shipper, self.siem): [x.event_line(*a) for x in _s]
            store.on_radius = self.siem.signin_line
            self.radius = RadiusServer(self)
            # SSH with a code (1.0.181): a gate of its own on 127.0.0.1.
            self.sshgate = SshGate(self)
            # SNMPv3 (1.0.182): an agent of its own, in a thread of its own.
            self.snmp = SnmpAgent(self)

    def reload_directories(self):
        self.store._dirs = None
        fresh = {}
        for row in self.store.directories(with_secret=True):
            if row.get('enabled', 1):
                fresh[row['name'].lower()] = Directory(row)
        # Swapped in whole (1.0.44): emptied and filled again, a request in
        # between found no directory at all.
        self.dirs = fresh
        if getattr(self, 'auth', None) is not None:
            self.auth.dirs = fresh

    def fill_names(self, names=None, limit=500, by='', quiet=False, refresh=False):
        """The name a person goes by, from the directory, for the tokens that
        have none - those brought over from totpcgi or made here, which an
        enrolment on the pages would have given one. Each token's own realm
        says which directory to ask and how to look the name up. (1.0.14)"""
        done = {'filled': 0, 'renamed': 0, 'not_found': 0, 'no_directory': 0, 'trouble': 0}
        dead = set()
        had = {}
        if names is None and refresh:
            # Every token, its name as the directory has it now (1.0.340): asked by hand, a name
            # changed in the directory stayed as it was - only tokens without one were asked.
            rows = self.store.db.rows("SELECT name, display FROM tokens ORDER BY id LIMIT 5000")
            had = {r['name']: str(r.get('display') or '') for r in rows}
            names = [r['name'] for r in rows]
        if names is None:
            # On from where the last look stopped (1.0.324): the first hundred that no directory
            # knows were looked at every hour, and the tokens after them never.
            after = int(getattr(self, '_fill_after', 0) or 0)
            rows = self.store.db.rows("SELECT id, name FROM tokens WHERE COALESCE(display, '') = '' "
                                      "AND id > ? ORDER BY id LIMIT %d" % int(limit), (after,))
            self._fill_after = rows[-1]['id'] if len(rows) >= int(limit) else 0
            names = [r['name'] for r in rows]
        for name in names:
            realm = self.store.realm_for(name)
            ad = self.dirs.get(str((realm or {}).get('directory') or '').lower())
            if not realm or not ad:
                done['no_directory'] += 1
                continue
            lookup = realm.get('lookup') or ''
            if lookup not in ('upn', 'sam'):
                lookup = 'upn' if '@' in name else 'sam'
            if ad.name in dead:
                done['trouble'] += 1
                continue
            try:
                # under the realm's other suffixes too, as RADIUS finds them (1.0.372): a token
                # novak@dpmo.cz whose UPN is novak@dpmo.local was 'gone from the directory'
                entry = Authenticator.find_person(ad, name, lookup, realm)
            except Exception:                           # noqa: BLE001
                # Not reached: the rest of its tokens are not asked of it now
                # - every one would wait out the same timeout.
                dead.add(ad.name)
                done['trouble'] += 1
                continue
            if not entry or not entry.get('display'):
                done['not_found'] += 1
                continue
            # Only a token still there (1.0.59): token_write made a deleted
            # one again, empty, when it was taken away meanwhile.
            now = str(entry['display'])[:300]
            if refresh and name in had:
                if had[name] == now:
                    continue
                if self.store.db.run('UPDATE tokens SET display = ? WHERE name = ? AND '
                                     "COALESCE(display, '') = ?", (now, name, had[name])):
                    done['renamed' if had[name] else 'filled'] += 1
                continue
            if self.store.db.run('UPDATE tokens SET display = ? WHERE name = ?',
                                 (now, name)):
                done['filled'] += 1
        if refresh and not quiet:
            self.store.add_event('tokens', 'names from the directory: %d token(s) given their '
                                 'owner\'s name, %d renamed as the directory has it now, %d not found, '
                                 '%d with no directory, %d could not be asked'
                                 % (done['filled'], done['renamed'], done['not_found'],
                                    done['no_directory'], done['trouble']), who=by or None)
            return done
        if (done['filled'] or by) and not quiet:
            self.store.add_event('tokens', 'names from the directory: %d token(s) given their '
                                 'owner\'s name, %d not found, %d with no directory, %d could not '
                                 'be asked' % (done['filled'], done['not_found'],
                                               done['no_directory'], done['trouble']),
                                 who=by or None)
        return done

    def not_in_directory(self, names):
        """The tokens whose owner the directory of their realm does not find (1.0.343): gone from
        it, those brought over from an old otp included. Each asked as Names from the directory
        asks it; found with no name of their own is found. A directory not reached: its tokens
        are neither - counted as could not be asked, never taken as gone."""
        got = {'missing': [], 'found': 0, 'no_directory': 0, 'trouble': 0}
        dead = set()
        for name in names:
            realm = self.store.realm_for(name)
            ad = self.dirs.get(str((realm or {}).get('directory') or '').lower())
            if not realm or not ad:
                got['no_directory'] += 1
                continue
            if ad.name in dead:
                got['trouble'] += 1
                continue
            lookup = realm.get('lookup') or ''
            if lookup not in ('upn', 'sam'):
                lookup = 'upn' if '@' in name else 'sam'
            try:
                # under the realm's other suffixes too, as RADIUS finds them (1.0.372): a token
                # novak@dpmo.cz whose UPN is novak@dpmo.local was 'gone from the directory'
                entry = Authenticator.find_person(ad, name, lookup, realm)
            except Exception:                           # noqa: BLE001
                dead.add(ad.name)
                got['trouble'] += 1
                continue
            if entry:
                got['found'] += 1
            else:
                got['missing'].append(name)
        return got

    DIR_STATE_LOCK = threading.Lock()
    DIR_STATE_DONE = [0]        # looks asked for, ended since the start (1.0.367, 1.0.372)

    def dir_states(self, by='', quiet=True, force=False):
        """Each token's owner as the directory of its realm has them now (1.0.344): gone from it,
        the account switched off, locked out, its password or the account itself expired. Kept in
        meta as dirstate:<name> {f: the flags, at}; a directory not reached keeps what was known
        (never taken for gone); a token whose realm has no directory has none."""
        # One look at a time. A look asked for ("Look now") waits for the one running (1.0.372):
        # given up, it left the hour's look - which skips owners looked at lately - to end the
        # page's wait, and those were never looked at again.
        if not (self.DIR_STATE_LOCK.acquire(timeout=3600) if force else
                self.DIR_STATE_LOCK.acquire(blocking=False)):
            return None
        try:
            return self._dir_states(by, quiet, force)
        finally:
            if force:
                self.DIR_STATE_DONE[0] += 1             # the looks asked for, ended (1.0.372)
            self.DIR_STATE_LOCK.release()

    def _dir_states(self, by, quiet, force):
        got = {'checked': 0, 'problems': 0, 'no_directory': 0, 'trouble': 0, 'fresh': 0}
        every = dir_check_every()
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
                # under the realm's other suffixes too, as RADIUS finds them (1.0.372): a token
                # novak@dpmo.cz whose UPN is novak@dpmo.local was 'gone from the directory'
                entry = Authenticator.find_person(ad, name, lookup, realm)
            except Exception:                           # noqa: BLE001
                dead.add(ad.name)
                got['trouble'] += 1
                continue
            now = time.time()
            flags = dir_state_flags(entry, now)
            got['checked'] += 1
            got['problems'] += bool(flags)
            try:
                row = {'f': ' '.join(flags), 'at': int(now),
                       'since': int(was['since']) if was and was['f'] == flags and was.get('since')
                       else int(now)}
                # Each flag's own (1.0.354): kept while the flag stays, whatever else comes and goes;
                # a state written before kept its "since" for the flags it had.
                if flags:
                    row['fs'] = {f: int((was or {}).get('fs', {}).get(f) or (was or {}).get('since') or now)
                                 if was and f in was['f'] else int(now) for f in flags}
                # When the password and the account expire (1.0.352): for the directory report.
                for k, v in (('pwx', (entry or {}).get('pw_expires')),
                             ('ax', (entry or {}).get('expires'))):
                    if v:
                        row[k] = int(v)
                self.store.set_meta(DIR_STATE + name, json.dumps(row))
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

    def fill_names_later(self, names=None, by=''):
        threading.Thread(target=lambda: self.fill_names(names, by=by), name='fill-names',
                         daemon=True).start()

    RELOAD_LOCK = threading.RLock()

    def dbguard_switch(self, on, by):
        """The guard of root's actions switched on or off on this node (1.0.231): written to
        its config.json at once, in effect at once."""
        if on == bool(CONFIG.get('db_guard')):
            return []
        if on:
            if not dbguard_key():
                raise BadSetting('db_guard: this node has no secrets.key to sign with')
            old = [n['name'] for n in ha_nodes(self.store)
                   if not n.get('me') and (n.get('alive') or fnum(n.get('age'), 1e9) < DBGUARD_PEER_DAY_S) and
                   _ver_tuple(n.get('version') or '0') < (1, 0, 231)]
            if old:
                # Not only those alive (1.0.251): one restarting, back after a day at most, wrote
                # unsigned what this node refused from then on.
                raise BadSetting('db_guard: %s run an older version that does not sign what it '
                                 'writes - upgrade them first' % ', '.join(old))
            # The tokens' secrets sealed as otp seals them first (1.0.249): from now on one found
            # plain is held, and those are otp's own of before.
            try:
                bind_tokens(self.store, trusted=True)
            except Exception as e:                      # noqa: BLE001
                log('db_guard on: the tokens\' secrets not sealed again: %s' % e)
            n = dbguard_resign(self.store, 'switched on by %s: what the database holds now is '
                                         'taken as otp\'s word' % by)
            write_file_settings({'db_guard': 1})
            CONFIG['db_guard'] = 1
            # Read again by the running service too (1.0.232): from the command line it went on
            # only at its next reload.
            self.store.set_meta('conf_serial', '%.6f:%s' % (time.time(), node_name()))
            log('root\'s actions only from rows otp signed: on (%d rows signed)' % n)
            return ['this node acts as root only on rows otp signed (%d signed now)' % n]
        write_file_settings({'db_guard': 0})
        CONFIG['db_guard'] = 0
        self.store.set_meta('conf_serial', '%.6f:%s' % (time.time(), node_name()))
        self.store.add_event('security', '%s switched off the guard of root\'s actions on %s: '
                             'rows of the database are acted on whoever wrote them'
                             % (by, node_name()), 'bad', who=by)
        return ['this node acts on rows of the database whoever wrote them, as before 1.0.231']

    def reload_all(self, why=''):
        """Everything read again from the database: the settings, the
        clients, the realms, the directories. One at a time (1.0.94): a save
        on the pages and the loop's own both opened the RADIUS sockets."""
        with self.RELOAD_LOCK:
            return self._reload_all(why)

    def _reload_all(self, why=''):
        # The mark of the change read before the settings (1.0.234): read after them, a change
        # made on the other node meanwhile was taken as read - and never loaded.
        serial = self.store.get_meta('conf_serial', '0')
        # The settings that reach root as signed only, with the guard on (1.0.231).
        load_config(saved=dbguard_settings(self.store.settings_saved(), self.store))
        if not BIND_STRICT.get('tokens'):
            bind_tokens(self.store)
        self.store._clients = None
        self.store._realms = None
        self.reload_directories()
        if self.shipper:
            self.shipper.configure()
        if self.siem:
            self.siem.configure()
        if self.radius:
            self.radius.open_sockets()
        self.conf_serial = serial
        self.conf_loaded_at = time.time()
        if why:
            log('read the configuration again (%s)' % why)

    def changed(self, what=''):
        """Something the other processes (the command line) must notice."""
        try:
            # A mark of its own, not a count: two nodes counting up at the
            # same moment would write the same number, and neither would
            # see that the other changed something. (1.0.14)
            mark = '%.6f:%s' % (time.time(), node_name())
            seen = self.store.get_meta('conf_serial', '0')
            self.store.set_meta('conf_serial', mark)
            # Only when nothing else changed since this node read it (1.0.249): the other node's
            # change of a moment before was taken as read here, and never loaded.
            if seen == self.conf_serial:
                self.conf_serial = mark
                self.conf_loaded_at = time.time()
        except Exception:
            pass
        self.store._clients = None
        self.store._realms = None
        if what in ('directories', 'all'):
            self.reload_directories()

    # ---- settings ---------------------------------------------------------------
    def cluster_nodes(self):
        try:
            return [n['name'] for n in ha_nodes(self.store)]
        except Exception:                               # noqa: BLE001
            return [node_name()]

    def api_bind_failed(self, e):
        """The API could not take its port at the start: said, and tried again until it can."""
        port = int(CONFIG.get('api_port') or 9861)
        log('the API could not listen on 127.0.0.1:%d: %s - RADIUS answers on, the pages do not '
            'until the port is free (otp --set api_port=PORT and a restart, or free it); tried '
            'again every 30 s' % (port, e), 'error')
        try:
            self.store.add_event('starting and stopping', 'the API could not listen on '
                                 '127.0.0.1:%d (%s): the pages cannot reach this node until the port '
                                 'is free' % (port, e), 'bad')
        except Exception:                               # noqa: BLE001
            pass

        # One thread trying, never two (1.0.262).
        if getattr(self, '_api_again', None) is not None and self._api_again.is_alive():
            return

        def again():
            while not self.stop_flag.wait(30):
                if getattr(self.api, 'httpd', None) is not None:
                    return
                try:
                    self.api.start()
                except Exception as ex:                 # noqa: BLE001
                    log_sparing('api-again', 'the API still cannot listen on 127.0.0.1:%d: %s'
                                % (port, ex), 'warn', every=600)
                    continue
                try:
                    self.store.add_event('starting and stopping', 'the API listens on '
                                         '127.0.0.1:%d now' % port, 'info')
                except Exception:                       # noqa: BLE001
                    pass
                return
        self._api_again = threading.Thread(target=again, name='api-again', daemon=True)
        self._api_again.start()

    def save_settings(self, changes, by='', node=None, drawn_by=None, keep_session=None):
        checked = {}
        was_2fa = bool(CONFIG.get('admin_2fa'))
        was_pw_off = admin_password_off_now()
        # The page's boxes were drawn by one node and the save reached
        # another through the VIP address (1.0.110): otp1 took otp2's name
        # from a page otp2 had drawn. What belongs to one machine is saved
        # only on the machine the page was drawn by.
        drawn_by = str(drawn_by or '').strip()
        if drawn_by and drawn_by != node_name():
            local = sorted(k for k in (changes or {}) if k in FILE_ONLY_KEYS and
                           not (k in SECRET_KEYS and is_masked(changes[k])))
            if local:
                raise NodeMoved('this page was drawn by %s, but %s answers now (the VIP address '
                                'moved): %s belongs to one machine, so nothing was saved - load '
                                'the page again' % (drawn_by, node_name(), ', '.join(local)))
            if node is None:
                node = drawn_by
        # In a cluster a node's own settings go to that node alone (1.0.37).
        many = bool(CONFIG.get('ha_mode')) or len(self.cluster_nodes()) > 1
        node = str(node or node_name())
        # '*': the cluster's own value of a node's setting (1.0.67) - the one
        # every node takes that has none of its own. It could not be changed
        # from the pages at all in a cluster.
        cluster_wide = node == '*'
        if cluster_wide:
            node = node_name()
        if node not in self.cluster_nodes() + [node_name()]:
            raise BadSetting('there is no node %s' % node)
        # Token names back to small letters while some have capitals (1.0.256): found by nobody
        # after - refused on every road to a save (the pages, otp --set, a configuration import).
        if 'token_names_case' in (changes or {}):
            why = token_case_problem(self.store, changes['token_names_case'])
            if why:
                raise BadSetting(why)
        # A secret kept goes to the server it was given for only (1.0.207): saved as
        # its dots with another server beside it, it was sent there - in clear with
        # TLS off - while nobody had seen more than its last two letters.
        for secret_key, where in SECRET_GOES_TO.items():
            if not CONFIG.get(secret_key):
                continue
            given = (changes or {}).get(secret_key)
            if given is not None and not is_masked(given):
                continue                    # a new one typed in, or taken away
            moved = [k for k in where if k in (changes or {}) and
                     str((changes or {})[k]).strip() != str(CONFIG.get(k) if CONFIG.get(k) is not None
                                                            else '').strip()]
            if moved:
                raise BadSetting('%s changed: type %s again' % (
                    ', '.join(moved), str(NAMES.get(secret_key, secret_key)).lower()))
        for key, value in (changes or {}).items():
            if key in SECRET_KEYS and is_masked(value):
                continue
            checked[key] = check_setting(key, value)
            # A secret kept in the database is sealed with the tokens' key
            # (1.0.20): a copy of the database alone does not give it away.
            if key in SEALED_KEYS and checked[key]:
                checked[key] = seal_secret(checked[key])
        hisec_guard_settings(self.store, checked)        # 1.0.168
        # Nobody left without a way in (1.0.278), whatever the road to this save.
        why_in = signin_ways_problem(self.store, checked)
        if why_in:
            raise BadSetting(why_in)
        # The responder of its own is asked as a CRL's address is (1.0.279): http, no loopback,
        # link-local or metadata address - refused when saved, not found out at a sign-in.
        if str(checked.get('admin_cert_ocsp_url') or '').strip() and not cdp_ok(checked['admin_cert_ocsp_url'].strip()):
            raise BadSetting('admin_cert_ocsp_url: not an address otp asks (http only, no user or password in it; '
                             'no loopback, link-local or metadata address)')
        # The balancer's port on the nodes clashes with nothing (1.0.262), the batch as saved
        others = None
        if many and any(k in checked for k in ('web_proxy', 'web_proxy_port', 'admin_cert',
                                               'admin_cert_port') + NODE_KEYS):
            # The other nodes' own ports too (1.0.262): the balancer's port is the cluster's.
            held_ = self.store.settings_saved()
            others = {}
            for n in set(self.cluster_nodes()) - {node_name()}:
                own = {k: held_.get(k + '@' + n, held_.get(k)) for k in NODE_KEYS}
                if cluster_wide or n == node:
                    own.update({k: v for k, v in checked.items() if k in NODE_KEYS})
                others[n] = {k: v for k, v in own.items() if v is not None}
        why = web_proxy_port_problem(checked, probe=(node == node_name() and not cluster_wide),
                                     others=others)
        # The certificate sign-in's port too (1.0.276), whichever of the two is changed.
        why = why or cert_port_problem(checked, probe=(node == node_name() and not cluster_wide),
                                       others=others)
        if why:
            raise BadSetting(why)
        # The API's port, and the UDP ports, clash with nothing either (1.0.262): an API port
        # taken by PostgreSQL stopped the daemon at its next start, again and again.
        why = api_port_problem(checked, probe=(node == node_name() and not cluster_wide)) or \
            udp_port_problem(checked)
        if why:
            raise BadSetting(why)
        if any(k in checked for k in ('web_proxy', 'web_proxy_from')):
            # Never on without the balancers named (1.0.237): the header of anybody would be the
            # client's address - the sign-in pause and the allow lists fooled by one line.
            after = dict(CONFIG)
            after.update(checked)
            if after.get('web_proxy') and not str(after.get('web_proxy_from') or '').split():
                raise BadSetting('behind a load balancer or WAF: say which addresses are the '
                                 'balancers first (The load balancers and WAFs)')
        if any(k in checked for k in ('web_proxy', 'web_proxy_header', 'web_proxy_port')):
            # The PROXY protocol on the balancer's own port only (1.0.259): on 443 it would have
            # shut out everybody who comes without it - the administrators, the VIP address, the
            # other node, the health checks.
            after = dict(CONFIG)
            after.update(checked)
            if after.get('web_proxy') and str(after.get('web_proxy_header') or '') == \
                    'proxy_protocol' and not int(after.get('web_proxy_port') or 0):
                raise BadSetting('the PROXY protocol (proxy_protocol as the header) only on the '
                                 'balancer\'s own port: give it first (The balancer\'s own port '
                                 'on the nodes, 8443 say)')
        if any(k in checked for k in ('portal_sso', 'portal_sso_from', 'portal_sso_key')):
            # Signed in by the balancer only from the balancers, with the key (1.0.239): on
            # without either, a header of anybody's would have been a sign-in.
            after = dict(CONFIG)
            after.update(checked)
            if after.get('portal_sso'):
                if not str(after.get('portal_sso_from') or '').split():
                    raise BadSetting('signed in by the load balancer: say which addresses are the '
                                     'balancers first (The balancers that sign people in)')
                if not unseal_secret(str(after.get('portal_sso_key') or '')):
                    raise BadSetting('signed in by the load balancer: make the key first (Make a key)')
        if any(k in checked for k in FIRST_CODE_KEYS):
            # The code before the first token only with a way to send it (1.0.228): switched
            # on without one, or the mail or the SMS switched off under it, nobody could enrol.
            after = dict(CONFIG)
            after.update(checked)
            why = portal_first_code_problem(after)
            if why:
                raise BadSetting(why)
        if 'radius_auth_port' in checked or 'radius_acct_port' in checked:
            # One port for both refused (1.0.206): the sign-ins (or the accounting)
            # stopped there and then, with "saved" on the page.
            # The ports of the node it is saved for (1.0.211): another node's were
            # checked against this node's, and the cluster's against no node's own.
            held = self.store.settings_saved()

            def port_of(k, n):
                if k in checked:
                    return int(checked[k])
                if n == node_name() and not cluster_wide:
                    return int(CONFIG.get(k) or DEFAULTS[k] or 0)
                v = held.get(k + '@' + n, held.get(k, DEFAULTS[k]))
                try:
                    return int(v or 0)
                except (TypeError, ValueError):
                    return 0
            whom = [n for n in (self.cluster_nodes() + [node_name()])
                    if not cluster_wide or ('radius_auth_port@' + n not in held and
                                            'radius_acct_port@' + n not in held)] \
                if cluster_wide else [node]
            for n in sorted(set(whom)) or [node]:
                auth, acct = port_of('radius_auth_port', n), port_of('radius_acct_port', n)
                if auth and auth == acct:
                    raise BadSetting('the sign-ins and the accounting cannot listen on one port '
                                     '(%d)%s' % (auth, (' on %s' % n) if many else ''))
        if 'node_name' in checked:
            taken = node_name_taken(self.store, checked['node_name'])
            if taken:
                raise BadSetting('node_name: %s is the name of another node (%s, answering now) - '
                                 'two machines with one name look like one, and the other as '
                                 'gone' % (checked['node_name'], taken.get('address') or '?'))
        file_side = {k: v for k, v in checked.items() if k in FILE_ONLY_KEYS}
        if file_side and node != node_name() and not cluster_wide:
            raise NodeMoved('%s belongs to the machine %s and is saved on it (its own address), '
                            'not from %s' % (', '.join(sorted(file_side)), node, node_name()))
        db_side = {k: v for k, v in checked.items() if k not in FILE_ONLY_KEYS}
        saved_now = self.store.settings_saved()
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
        # to the default was dropped, and the setting of before 1.0.202 that
        # keeps a proxy on for the updates switched them on again at once. The
        # proxy switched on now: its uses as they are set, off unless said.
        if 'proxy' in db_side:
            for k in ('proxy_update', 'proxy_os'):
                if k not in saved_now and k not in db_side:
                    db_side[k] = int(CONFIG.get(k) or 0) if not db_side.get('proxy') else 0
        for k, v in db_side.items():
            if k in NODE_KEYS and many and not cluster_wide:
                shared = saved_now.get(k, FILE_CONFIG.get(k, DEFAULTS[k]))
                # Not dropped where the node has it from its own config.json (1.0.336): the
                # cluster's value asked for there dropped nothing, "saved" was said, and the node
                # went on with its file's.
                if v == shared and not node_file_has(self.store, node, k):
                    self.store.drop_setting(k + '@' + node)
                else:
                    self.store.save_setting(k + '@' + node, v, by)
                continue
            # Kept as rows off too (1.0.238): "switched off" is what takes otp's lines out of
            # nginx again - a 0 equal to the default was dropped, and read as "never switched
            # on", the balancer's lines stayed.
            # Dropped only when it is the default and no node has the setting in its own
            # config.json (1.0.376): equal to this node's file value it was dropped, "saved" was
            # said, and the other node went on with its own file's value or the default.
            if (v == DEFAULTS[k] and k not in KEPT_OFF_KEYS
                    and not any(node_file_has(self.store, n, k)
                                for n in set(self.cluster_nodes() + [node_name()]))):
                self.store.drop_setting(k)
            else:
                self.store.save_setting(k, v, by)
            # A node alone again with its own row of a cluster before (1.0.252): read over the
            # plain one, it kept the old value - every save said "saved", and changed nothing.
            if k in NODE_KEYS and not many and (k + '@' + node_name()) in saved_now:
                self.store.drop_setting(k + '@' + node_name())
        SAVED_KEYS['at'] = 0.0          # read again by the web state (1.0.239)
        said = []
        if 'db_guard' in file_side:
            said += self.dbguard_switch(bool(file_side.pop('db_guard')), by)
        if file_side:
            if any(k in DB_KEYS for k in file_side) and (
                    file_side.get('db_engine', CONFIG.get('db_engine')) != 'sqlite' or
                    CONFIG.get('db_engine') != 'sqlite'):
                test = dict(CONFIG)
                test.update(file_side)
                try:
                    probe = open_db(test)
                    probe.make_tables()
                    probe.close()
                except Exception as e:
                    raise BadSetting('the database could not be used, so nothing was '
                                     'changed: %s' % e)
            write_file_settings(file_side)
            said.append('the database settings go into %s and take effect when the service '
                        'is restarted (systemctl restart otp)' % CONFIG_FILE)
        # Who may sign in from the directory changed (1.0.33): everybody
        # signed in from it is signed out, so their role is decided again by
        # the groups as they are now - not kept until their session ends.
        if any(k in checked for k in ('admin_directory', 'admin_group_full',
                                      'admin_group_token', 'admin_group_readonly')):
            try:
                self.store.db.run(
                    "DELETE FROM sessions WHERE kind = 'admin' AND LOWER(name) IN "
                    "(SELECT LOWER(name) FROM accounts WHERE source = 'directory')")
            except Exception as e:                      # noqa: BLE001
                log('the directory sign-ins could not be ended: %s' % e, 'warn')
        if checked:
            self.store.add_event('settings', 'changed: %s' % ', '.join(
                '%s%s=%s%s' % (k, ('@' + node) if (k in NODE_KEYS and many and not cluster_wide)
                               else '',
                               '***' if k in SECRET_KEYS else json.dumps(v, ensure_ascii=False),
                               setting_was(k, v, olds))
                for k, v in sorted(checked.items())), who=by)
        self.changed('settings')
        self.reload_all()
        # After the settings are read again (1.0.252): before it, CONFIG still had the old value
        # and no sign-in was ever ended.
        if not was_2fa and CONFIG.get('admin_2fa'):
            # The second step for those signed in already too (1.0.149): their
            # sessions, opened with the password alone, stayed whole for hours.
            # The one saving it stays - it is how it was switched on. Here, not
            # on the pages only (1.0.187): from the command line and the console
            # they all stayed.
            try:
                gone = self.store.db.run('DELETE FROM sessions WHERE kind = ? AND id <> ?',
                                         ('admin', int(keep_session or 0)))
                if gone:
                    self.store.add_event('accounts', 'the second step was switched on: %d other '
                                         'sign-in(s) to the pages ended' % gone, 'warn', who=by)
            except Exception as e:                      # noqa: BLE001
                log('the sign-ins to the pages could not be ended: %s' % e, 'warn')
        def _after(k):
            return checked[k] if k in checked else CONFIG.get(k)
        pw_off_after = bool(_setting_on(_after('admin_password_off')) and _after('admin_directory') and (
            _setting_on(_after('admin_kerberos')) or _setting_on(_after('admin_cert'))))
        if not was_pw_off and pw_off_after:
            # No password at all, now in effect (1.0.278): the sign-ins opened with a password end -
            # they stayed whole for hours after. Windows' and a certificate's stay, and the saver's.
            try:
                ended = 0
                for row in self.store.db.rows('SELECT id, data FROM sessions WHERE kind = ? AND id <> ?',
                                              ('admin', int(keep_session or 0))):
                    data = row.get('data')
                    data = json_obj(bytes(data) if isinstance(data, memoryview) else data) or {}
                    if data.get('how') not in ('Kerberos', 'certificate'):
                        ended += self.store.db.run('DELETE FROM sessions WHERE id = ?', (row['id'],)) or 0
                if ended:
                    self.store.add_event('accounts', 'no password at all is in effect: %d sign-in(s) to the '
                                         'pages made with a password ended' % ended, 'warn', who=by)
            except Exception as e:                      # noqa: BLE001
                log('the sign-ins made with a password could not be ended: %s' % e, 'warn')
        return {'message': ' '.join(['%d setting(s) saved.' % len(checked)] + said),
                'saved': sorted(checked)}

    def settings_state(self, may_change=True):
        out = []
        saved = self.store.settings_saved()
        written = self.store.settings_written()
        for key in DEFAULTS:
            if key in ('ha_mode', 'ha_slot', 'ha_peer', 'ha_peer_port', 'ha_address', 'ha_tls',
                       'ha_tls_ca'):
                continue                    # the cluster's own wiring, set by its wizard
            if key.startswith('split_') or key.startswith('clock_') or key in ('health_dir', 'revert_mode'):
                # Its own card on High availability (1.0.219): in the list of the rest they
                # were drawn under every pane, the card's rules (try the arbiter first) aside.
                # revert_mode too (1.0.363): its tiles are on the snapshots card, and as one of
                # the rest it was a bare list under every pane of Settings.
                continue
            value = CONFIG.get(key)
            shape = TUNABLE.get(key)
            source = 'saved' if key in saved else ('file' if key in FILE_KEYS else 'default')
            one = {'key': key, 'value': value, 'default': DEFAULTS[key],
                   'name': NAMES.get(key, key), 'says': SAYS.get(key, ''),
                   'short': SAYS_SHORT.get(key, ''),
                   'secret': key in SECRET_KEYS, 'source': source,
                   'source_says': {'saved': 'saved on these pages',
                                   'file': 'from config.json',
                                   'default': 'the built-in default'}[source],
                   'in_file': key in FILE_KEYS,
                   'file': FILE_CONFIG.get(key) if key in FILE_KEYS else None,
                   'file_only': key in FILE_ONLY_KEYS,
                   'node_key': key in NODE_KEYS, 'hisec': hisec_ui(key)}
            if key in NODE_KEYS:
                one['per_node'] = {k.split('@', 1)[1]: v for k, v in saved.items()
                                   if k.startswith(key + '@')}
                one['shared'] = saved.get(key, FILE_CONFIG.get(key, DEFAULTS[key]))
                if key + '@' + node_name() in saved:
                    one['source'], one['source_says'] = 'node', 'saved for this node'
            if key in written:
                one['saved_at'] = written[key]['at']
                one['saved_by'] = written[key]['by']
            if key in SECRET_KEYS:
                plain = unseal_secret(value) if key in SEALED_KEYS else value
                one['value'] = secret_shown(plain or '') if may_change else ''
                one['set'] = bool(value)
                one['file'] = None
            if isinstance(shape, tuple) and shape and isinstance(shape[0], str):
                one['choices'] = list(shape)
                if key in CHOICE_WORDS:
                    one['choice_words'] = CHOICE_WORDS[key]
            elif isinstance(shape, tuple):
                one['min'], one['max'] = shape
            out.append(one)
        return out

    # ---- what it is doing ------------------------------------------------------
    # The day's counts and the last request kept a few seconds (1.0.265), for every page and tab
    # alike: counted again on each status every 5 s of each open page, 24 h of the log each time,
    # they held RADIUS (one process) behind them under load. What tells a page to draw again
    # (the serial) is read each time.
    STATUS_DB_S = 5.0
    STATUS_DB = {'db': None, 'at': 0.0, 'got': None}
    STATUS_DB_LOCK = threading.Lock()

    def _status_db(self):
        c, db = self.STATUS_DB, id(self.store.db)
        got = c['got']
        if got is not None and c['db'] == db and 0 <= time.time() - c['at'] < self.STATUS_DB_S:
            return got
        with self.STATUS_DB_LOCK:
            got = c['got']
            if got is not None and c['db'] == db and \
                    0 <= time.time() - c['at'] < self.STATUS_DB_S:
                return got
            at = time.time()
            last = self.store.db.row("SELECT ts, result, username FROM radius_log WHERE packet = "
                                     "'Access-Request' ORDER BY ts DESC LIMIT 1")
            day = at - 86400
            # Sign-ins only, as the Overview's chart counts them (1.0.252): a packet of a stranger
            # or of another kind dropped made the card say one more than the line under it.
            acc = int(self.store.db.value("SELECT COUNT(*) AS n FROM radius_log WHERE ts >= ? AND "
                                          "packet = 'Access-Request' AND result = 'accept'",
                                          (day,), 0) or 0)
            rej = int(self.store.db.value("SELECT COUNT(*) AS n FROM radius_log WHERE ts >= ? AND "
                                          "packet = 'Access-Request' AND result IN "
                                          "('reject', 'drop')", (day,), 0) or 0)
            got = {'last': last, 'acc': acc, 'rej': rej}
            c.update(db=db, at=at, got=got)
            return got

    def status(self):
        c = self.store.token_counts()
        kept = self._status_db()
        last = kept['last']
        acc, rej = kept['acc'], kept['rej']
        serial = self.store.db.value('SELECT MAX(id) AS n FROM radius_log', (), 0) or 0
        ev = self.store.db.value('SELECT MAX(id) AS n FROM events', (), 0) or 0
        r = self.radius.state() if self.radius else {}
        problems = []
        if self.radius and self.radius.trouble:
            problems.append(self.radius.trouble)
        if self.radius and not self.radius.bound:
            problems.append('the RADIUS server is not listening')
        sh = self.shipper.state() if self.shipper else {}
        if sh.get('on') and not sh.get('targets'):
            problems.append('sending to isemon is on and nowhere to send to is set')
        if sh.get('trouble'):
            problems.extend('isemon %s: %s' % kv for kv in sorted(sh['trouble'].items()))
        si = self.siem.state() if self.siem else {}
        if si.get('trouble'):
            problems.extend('syslog %s: %s' % kv for kv in sorted(si['trouble'].items()))
        # From the counts just taken (1.0.265): one more look at the whole table it was.
        lost = int(c.get('all') or 0) and not sealing_key()
        if lost:
            problems.append('the key that opens the tokens (%s) is missing: no code can be '
                            'checked' % sealing_key_path())
        if name_clash_words():
            problems.insert(0, name_clash_words())
        try:
            if ntp_problem():
                problems.append(ntp_problem())
        except Exception:                               # noqa: BLE001
            pass
        try:
            if revert_problem():                        # a snapshot (1.0.360)
                problems.insert(0, revert_problem())
            problems.extend(revert_peer_problems())
        except Exception:                               # noqa: BLE001
            pass
        try:
            trials = trials_view(self.store)
        except Exception:                               # noqa: BLE001
            trials = []
        if not self.store.clients():
            problems.append('there is no RADIUS client yet: nobody can ask this server')
        if not self.store.realms():
            problems.append('there is no realm yet: every request is refused')
        return {
            'ok': True, 'version': __version__, 'site': CONFIG.get('site_name') or short_host(),
            'host': socket.gethostname(), 'started': self.started,
            'uptime': time.time() - self.started, 'now': time.time(),
            'radius': r, 'isemon': sh, 'tokens': c,
            'clients': len(self.store.clients()), 'realms': len(self.store.realms()),
            'directories': len(self.dirs),
            'day': {'accept': acc, 'reject': rej},
            'last': last, 'serial': '%s/%s' % (serial, ev), 'problems': problems,
            'database': {'engine': self.store.db.engine, 'where': self.store.db.where()},
            'lang': CONFIG.get('ui_lang') or 'cs', 'php': php_state(), 'admin_show_key': bool(CONFIG.get('admin_show_key')),
            'high_security': bool(CONFIG.get('high_security')),
            'perf_meter': bool(CONFIG.get('perf_meter')),
            'hisec_waived': sorted(hisec_waived(self.store)),
            'default_realm': CONFIG.get('default_realm') or '',
            'node': node_name(),
            'nodes': [{'name': n['name'], 'alive': n['alive'], 'age': n['age'],
                       'version': n.get('version')} for n in ha_nodes(self.store)],
            'realm_suffixes': sorted(set(r['suffix'] for r in self.store.realms()
                                         if r.get('suffix') and r['suffix'] != '*')),
            # The overview's second row of cards (1.0.37): this server, the
            # cluster, the database, maintenance.
            'maintenance': maintenance_now(self.store),
            'maint_nodes': [n['name'] for n in ha_nodes(self.store)
                            if n.get('alive') and maintenance_row(self.store, n['name']).get('on')],
            'replication': self._repl_summary(),
            'db': self._db_summary(),
            'upgrade': self._upgrade_summary(),
            'trials': trials,
        }

    def _repl_summary(self):
        if CONFIG.get('ha_mode') != 'replicated':
            return {'mode': CONFIG.get('ha_mode') or ''}
        try:
            r = ha_repl_state(self.store)
            return {'mode': 'replicated', 'healthy': bool(r.get('healthy')),
                    'lost': bool(r.get('lost')), 'trouble': r.get('trouble') or '',
                    'behind': max([int(x.get('behind') or 0) for x in r.get('outgoing') or []]
                                  or [0])}
        except Exception as e:                          # noqa: BLE001
            return {'mode': 'replicated', 'healthy': False, 'trouble': str(e)[:200]}

    DB_SUMMARY = {'at': 0, 'got': {}}

    def _db_summary(self):
        if time.time() - self.DB_SUMMARY['at'] > 60:
            got = {'engine': self.store.db.engine, 'where': self.store.db.where()}
            try:
                got['size'] = self.store.db.size()
            except Exception:                           # noqa: BLE001
                got['size'] = None
            try:
                kept = backups()
                got['backups'] = len(kept)
                # The nightly dumps count as a copy too (1.0.59): they are
                # kept in their own folder, and only the copies were looked at.
                try:
                    kept = kept + kept_dumps(self.store.db.engine)
                except Exception:                       # noqa: BLE001
                    pass
                got['last_backup'] = max([float(b.get('at') or b.get('mtime') or 0)
                                          for b in kept] or [0]) or None
            except Exception:                           # noqa: BLE001
                pass
            got['key_there'] = bool(sealing_key())
            # For the words under the colour of the card on the overview (1.0.245).
            got['backup_daily'] = bool(CONFIG.get('backup_daily'))
            got['backup_at'] = str(CONFIG.get('backup_at') or '')
            self.DB_SUMMARY.update(at=time.time(), got=got)
        return self.DB_SUMMARY['got']

    def _upgrade_summary(self):
        try:
            plan = upgrade_plan(self.store)
            pkg = json_obj(self.store.get_meta('upgrade:pkg')) or {}
            # Of another shape (1.0.250): the status of every page answered with an error.
            return {'plan': {'state': plan.get('state'), 'version': plan.get('version')} if plan else None,
                    'package': pkg.get('version') or None}
        except Exception:                               # noqa: BLE001
            return {}

    # ---- running -------------------------------------------------------------------
    def run(self):
        NAME_HELD[0] = True                 # a new node_name waits for the next start (1.0.206)
        log('otp %s starting: the database is %s' % (__version__, self.store.db.where()))
        try:
            downgrade_floor_note(self.store)        # how far back it may go (1.0.143)
        except Exception as e:                      # noqa: BLE001
            log('the floor for going back could not be written: %s' % e, 'warn')
        stale_work_away()
        try:
            if dbguard_adopt(self.store):           # rows signed only since this version (1.0.248)
                load_config(saved=dbguard_settings(self.store.settings_saved(), self.store))
        except Exception as e:                      # noqa: BLE001
            log('the rows signed only since this version: %s' % e, 'warn')
        try:
            names_letters_kept(self)
        except Exception as e:                      # noqa: BLE001
            log('the letters names take could not be looked at: %s' % e, 'warn')
        try:
            names_nfc_kept(self.store)
        except Exception as e:                      # noqa: BLE001
            log('the names of tokens could not be put in one form of their letters: %s' % e, 'warn')
        if not sealing_key():
            # A database that already holds sealed secrets gets no new key in
            # place of a missing one (1.0.33): the secrets would stay lost, and
            # on two nodes each would seal with a key of its own.
            held = 0
            try:
                held = int(self.store.db.value(
                    "SELECT COUNT(*) FROM tokens WHERE secret LIKE 'sealed:%'", (), 0) or 0)
            except Exception:                           # noqa: BLE001
                pass
            try:
                # Or the key's mark, kept since 1.0.226 (clients' and directories' secrets are
                # sealed too, and a second node on a new database sealed with a key of its own).
                held = held or (1 if self.store.get_meta('seal:fp') else 0)
            except Exception:                           # noqa: BLE001
                pass
            if held:
                # Said as it is (1.0.227): "1 token(s)" was said with none, for the mark alone.
                log('%s is missing, and the database holds %s sealed with it: no new '
                    'key is made. Put the key back (it is beside every backup), or the tokens '
                    'cannot be opened.' % (sealing_key_path(), '%d token(s)' % held if held > 1 or
                                           not self.store.get_meta('seal:fp') else
                                           'secrets (its mark seal:fp says so)'), 'error')
                self.store.add_event('starting and stopping', 'the key that opens the tokens '
                                     'is missing: %s' % sealing_key_path(), 'bad')
            else:
                sealing_key(make=True)
        else:
            bind_tokens(self.store)
        seal_fp_check(self.store)
        if CONFIG.get('ha_mode') == 'replicated':
            # The other node's tables given the columns this version adds
            # (1.0.76): logical replication sends every column of a row, and
            # one the other node does not have yet stopped what goes to it
            # until it was upgraded too. Old code there never reads them.
            threading.Thread(target=ha_peer_columns_start, name='peer-columns',
                             daemon=True).start()
        self.radius.start()
        self.api = ApiServer(self)
        try:
            self.api.start()
        except Exception as e:                          # noqa: BLE001
            # The API's port taken by something else (1.0.262), or anything else at its start
            # (1.0.265: its token file not written, /run full): the daemon stopped here - RADIUS
            # with it, started again by systemd and stopped again. RADIUS answers on; the pages
            # wait, and the API is tried again every half minute.
            self.api_bind_failed(e)
        HA_STORE['store'] = self.store
        node_name_check(self.store)             # renamed since the last start? (1.0.48)
        self.store.add_event('starting and stopping', 'otp %s started on %s, RADIUS on %s'
                             % (__version__, node_name(),
                                ', '.join(self.radius.bound) or 'nothing'))
        try:
            heartbeat(self.store, self)
        except Exception as e:                          # noqa: BLE001
            log('the heartbeat could not be written: %s' % e, 'warn')
        try:
            keep_at_start(self.store)   # a machine new to this node's name (1.0.247)
        except Exception as e:          # noqa: BLE001
            log('the machine\'s own after a restore: %s' % e, 'warn')
        last_beat = time.monotonic()    # a clock stepped back stops nothing (1.0.94)
        maintenance_ensure(self.store)
        # Tests the other node's pages ask of this one (1.0.45): looked for
        # every half second, only while this node is one of a cluster.
        def tests_for_me():
            while not self.stop_flag.wait(1.5):
                if not in_cluster(self.store) or HA_REBUILDING.is_set():   # shared too (1.0.226)
                    continue
                try:
                    radtest_serve(self)
                except Exception as e:                  # noqa: BLE001
                    log('a test asked by the other node: %s' % e, 'warn')
                    self.stop_flag.wait(5)
        threading.Thread(target=tests_for_me, name='tests-for-me', daemon=True).start()

        # The outgoing mail (1.0.95): what was not taken yet, tried again.
        def mail_queue():
            while not self.stop_flag.wait(10):
                if HA_REBUILDING.is_set():
                    continue
                try:
                    mailq_tick(self.store)
                except Exception as e:                  # noqa: BLE001
                    log_sparing('mail-queue', 'the outgoing mail: %s' % e, 'warn', every=300)
        threading.Thread(target=mail_queue, name='mail-queue', daemon=True).start()
        # The cluster's VIP address: whether this node may hold it (1.0.47).
        threading.Thread(target=vip_watch, args=(self,), name='vip-watch', daemon=True).start()
        # A connection on this machine broken by its TLS mended (1.0.170) -
        # its own thread: the loop below waits for the database.
        threading.Thread(target=dbtls_watch, args=(self,), name='dbtls-watch', daemon=True).start()
        # The database on a server of its own (1.0.289): its agent watched - nothing without one.
        _db_agent_start(self)
        # This machine's database as a database server (1.0.292): looked at only with
        # db_local_card on - off, the thread reads the setting and nothing else.
        _db_local_start(self)
        # The performance meter (1.0.253): a reading a second, and its row for the other node, only
        # while a page looks; nobody looking, or off, they wait and read nothing.
        threading.Thread(target=load_sampler, args=(self,), name='load-sample', daemon=True).start()
        threading.Thread(target=load_ha_watch, args=(self,), name='load-ha', daemon=True).start()
        try:
            upgrade_tick(self)
        except Exception as e:                          # noqa: BLE001
            log_sparing('tick:upgrade:' + str(e)[:80], 'the upgrade: %s' % e, 'warn', 3600)
        signal.signal(signal.SIGTERM, lambda *_: self.stop_flag.set())
        signal.signal(signal.SIGINT, lambda *_: self.stop_flag.set())
        # Only noted in the handler (1.0.94): read again in this loop, not in
        # the middle of whatever the main thread was doing - a log line
        # holding its lock, a query on the connection - every night when
        # logrotate reloads.
        self.hup_asked = HUP_ASKED
        try:
            # The bytes load_config read (1.0.287): a change made while the daemon started is one.
            self.conf_sig = CONFIG_READ_SIG[0] or hashlib.sha256(CONFIG_FILE.read_bytes()).hexdigest()
        except OSError:
            self.conf_sig = None
        signal.signal(signal.SIGHUP, self._hup_signal)
        last_tidy = time.monotonic() - 3601
        last_backup_day = self.store.get_meta('backup_day', '')
        while not self.stop_flag.wait(5):
            dbguard_flush()                             # the counters seen (1.0.231)
            if run_dir_keep():                          # 1.0.232
                log('/run/otp was given back to otp:otp (systemctl reload?) - readable by the pages again',
                    'warn')
            if self.hup_asked.is_set():
                self.hup_asked.clear()
                self._hup()
            if HA_REBUILDING.is_set():
                continue                # nothing of its own written meanwhile (1.0.44)
            try:
                # Each on its own (1.0.136): one of these breaking skipped
                # everything after it - the backups, the time, the tidying -
                # with a traceback every 5 s.
                try:
                    if time.monotonic() - last_beat >= HEARTBEAT_S:
                        last_beat = time.monotonic()
                        heartbeat(self.store, self)
                    elif CONFIG.get('ha_mode'):
                        try:
                            fw_now_publish(self.store)  # asked by the other node (1.0.71)
                        except Exception:               # noqa: BLE001
                            pass
                except DbError:
                    raise
                except Exception as e:                  # noqa: BLE001
                    log_sparing('heartbeat-tick', 'the heartbeat: %s\n%s' % (
                        e, traceback.format_exc()), 'error', every=600)
                try:
                    beat_now = False
                    if self.store.get_meta('conf_serial', '0') != self.conf_serial:
                        self.reload_all('changed elsewhere')
                        beat_now = True     # said at once (1.0.246): the cards of Settings wait for it
                    if self.conf_serial != getattr(self, 'conf_beaten', None):
                        beat_now = True     # saved here: the other node's pages wait for it too
                    asked = self.store.get_meta('beat_asked', '')
                    if asked != self.beat_asked_seen:
                        # Asked from a card of Settings (its refresh): what this node has, now.
                        self.beat_asked_seen = asked
                        beat_now = True
                    if beat_now and CONFIG.get('ha_mode'):
                        last_beat = time.monotonic()
                        heartbeat(self.store, self)
                except DbError:
                    raise
                except Exception as e:                  # noqa: BLE001
                    log_sparing('reload-tick', 'reading the settings again: %s\n%s' % (
                        e, traceback.format_exc()), 'error', every=600)
                try:
                    upgrade_tick(self)
                except Exception as e:                  # noqa: BLE001
                    log_sparing('tick:upgrade:' + str(e)[:80], 'the upgrade: %s' % e, 'warn', 3600)
                try:
                    web_tick(self.store)
                except Exception as e:                  # noqa: BLE001
                    log_sparing('tick:web:' + str(e)[:80], 'TLS and the VIP address: %s' % e, 'warn', 3600)
                if time.monotonic() - getattr(self, '_adopt_at', -1e9) > 60:
                    self._adopt_at = time.monotonic()
                    try:
                        dbguard_adopt_tick(self.store)  # rows of a version, once all run it (1.0.250)
                    except DbError:
                        raise
                    except Exception as e:      # noqa: BLE001
                        log_sparing('adopt-tick', 'the rows signed only since a version: %s' % e,
                                    'warn', every=3600)
                try:
                    rb_tick(self)               # backups to the destinations (1.0.109)
                except Exception as e:          # noqa: BLE001
                    log_sparing('rbackup-tick', 'the scheduled backup: %s' % e, 'warn', every=600)
                if CONFIG.get('ha_mode') == 'replicated':
                    try:
                        repl_slot_probe(self.store)     # a slot not taken, or broken (1.0.370)
                    except DbError:
                        raise
                    except Exception as e:      # noqa: BLE001
                        log_sparing('repl-probe', 'looking at the replication slots: %s' % e,
                                    'warn', every=3600)
                    try:
                        ha_rebuild_serve(self)          # asked by the other node (1.0.370)
                    except DbError:
                        raise
                    except Exception as e:      # noqa: BLE001
                        log_sparing('rebuild-serve', 'a rebuild asked by the other node: %s' % e,
                                    'warn', every=600)
                    try:
                        # Never waiting on the root helper for a request before it (1.0.255):
                        # up to 30 s here held the heartbeat back.
                        hatls_tick(self.store, ask_wait_s=0)    # the link between the databases (1.0.104)
                    except Exception as e:      # noqa: BLE001
                        log_sparing('hatls-tick', 'the link between the databases: %s' % e,
                                    'warn', every=600)
                    # In a thread of its own too (1.0.255): it waits up to 90 s on the root
                    # helper, as readdress_tick below did before 1.0.205.
                    def dropold(daemon=self):
                        try:
                            readdress_dropold_tick(daemon.store)    # a new address kept (1.0.137)
                        except Exception as e:      # noqa: BLE001
                            log_sparing('dropold-tick', 'the other node\'s old address: %s' % e,
                                        'warn', every=600)
                    self.background('dropold', dropold)
                    # In a thread of its own (1.0.205): it waits up to a minute on the
                    # root helper, and the heartbeat waited with it - the other
                    # node took this one for gone.
                    def readdress(daemon=self):
                        try:
                            readdress_tick(daemon.store, daemon)    # told a new address (1.0.106)
                        except Exception as e:      # noqa: BLE001
                            log_sparing('tick:readdress:' + str(e)[:80],
                                        'a new address of the cluster: %s' % e, 'warn', 3600)
                    self.background('readdress', readdress)
                try:
                    online_tick(self)           # a new version on the web (1.0.123)
                except Exception as e:          # noqa: BLE001
                    log_sparing('online-tick', 'a new version: %s' % e, 'warn', every=3600)
                try:
                    fw_trial_tick(self.store)   # a firewall change not kept (1.0.137)
                except Exception as e:          # noqa: BLE001
                    log_sparing('fw-trial-tick', 'the firewall on trial: %s' % e, 'warn',
                                every=600)
                try:
                    ntp_tick(self)              # the time (1.0.120)
                except Exception as e:          # noqa: BLE001
                    log_sparing('ntp-tick', 'the time: %s' % e, 'warn', every=600)
                try:
                    console_login_tick(self)    # the console at login (1.0.141)
                except Exception as e:          # noqa: BLE001
                    log_sparing('console-tick', 'the console at login: %s' % e, 'warn',
                                every=600)
                try:
                    selinux_tick(self)          # SELinux of this node (1.0.233)
                except Exception as e:          # noqa: BLE001
                    log_sparing('selinux-tick', 'SELinux: %s' % e, 'warn', every=600)
                try:
                    cert_ldap_hook(self)        # CRLs from the directory, with its connection (1.0.279)
                    cert_tick(self.store)       # the authorities of certificates on this node (1.0.275)
                except Exception as e:          # noqa: BLE001
                    log_sparing('cert-tick', 'certificates: %s' % e, 'warn', every=600)
                try:
                    krb_tick(self.store)        # the keytab of Kerberos on this node (1.0.274)
                except Exception as e:          # noqa: BLE001
                    log_sparing('krb-tick', 'Kerberos: %s' % e, 'warn', every=600)
                try:
                    sshkeys_tick(self)          # root's SSH keys (1.0.158)
                except Exception as e:          # noqa: BLE001
                    log_sparing('sshkeys-tick', 'root\'s SSH keys: %s' % e, 'warn', every=600)
                try:
                    osroots_tick(self)          # the system's trusted roots (1.0.265)
                except Exception as e:          # noqa: BLE001
                    log_sparing('osroots-tick', 'the system\'s trusted roots: %s' % e, 'warn',
                                every=600)
                try:
                    osu_tick(self)              # the local users of the machines (1.0.243)
                except Exception as e:          # noqa: BLE001
                    log_sparing('osu-tick', 'the local users: %s' % e, 'warn', every=600)
                try:
                    keep_tick(self)             # what of the machine a backup carries (1.0.247)
                except Exception as e:          # noqa: BLE001
                    log_sparing('keep-tick', 'what a backup carries of the machine: %s' % e, 'warn',
                                every=600)
                try:
                    osup_sched_tick(self)       # updates and restarts on a schedule (1.0.164)
                except Exception as e:          # noqa: BLE001
                    log_sparing('osup-sched', 'the schedule of updates: %s' % e, 'warn', every=600)
                try:
                    split_tick(self)            # the nodes losing each other (1.0.218)
                except Exception as e:          # noqa: BLE001
                    log_sparing('split-tick', 'watching the other node: %s' % e, 'warn', every=600)
                try:
                    if clock_engaged():
                        clock_tick(self)        # the clocks and the health of the nodes (1.0.222)
                    elif CLOCK['role'] != 'serve' or CLOCK['ref_at']:
                        clock_step(self.store)  # switched off: serves again at once, forgets
                except Exception as e:          # noqa: BLE001
                    log_sparing('clock-tick', 'watching the clocks: %s' % e, 'warn', every=600)
                try:
                    node_ask_tick(self)         # tests asked of every node (1.0.169)
                except Exception as e:          # noqa: BLE001
                    log_sparing('node-ask', 'a test asked of every node: %s' % e, 'warn', every=600)
                try:
                    acme_tick(self)             # certificates by ACME (1.0.169)
                except Exception as e:          # noqa: BLE001
                    log_sparing('acme-tick', 'ACME: %s' % e, 'warn', every=600)
                try:
                    isemon_tls_tick(self)       # isemon over TLS (1.0.172)
                except Exception as e:          # noqa: BLE001
                    log_sparing('isemon-tls-tick', 'isemon over TLS: %s' % e, 'warn', every=600)
                try:
                    dbtls_tick(self)            # the connection to the database (1.0.170)
                except Exception as e:          # noqa: BLE001
                    log_sparing('dbtls-tick', 'the encryption to the database: %s' % e, 'warn',
                                every=600)
                try:
                    sshd_tick(self)             # the SSH server and the notices (1.0.163)
                except Exception as e:          # noqa: BLE001
                    log_sparing('sshd-tick', 'the SSH server: %s' % e, 'warn', every=600)
                try:
                    alerts_tick(self)           # alerts by mail, the report (1.0.162)
                except Exception as e:          # noqa: BLE001
                    log_sparing('alerts-tick', 'the alerts: %s' % e, 'warn', every=600)
                try:
                    after_tick(self)            # what an update left to be done by hand (1.0.258)
                except Exception as e:          # noqa: BLE001
                    log_sparing('after-tick', 'after the update: %s' % e, 'warn', every=600)
                try:
                    sums_tick(self)             # the data checksums asked on the pages (1.0.371)
                except Exception as e:          # noqa: BLE001
                    log_sparing('sums-tick', 'the data checksums: %s' % e, 'warn', every=600)
                try:
                    tune_tick(self)             # the database server tuned on every node (1.0.377)
                except Exception as e:          # noqa: BLE001
                    log_sparing('tune-tick', 'the tuning of the database server: %s' % e, 'warn',
                                every=600)
                try:
                    osup_tick(self)             # the updates of the system (1.0.158)
                except Exception as e:          # noqa: BLE001
                    log_sparing('osup-tick', 'the update of the system: %s' % e, 'warn',
                                every=600)
                try:
                    net_tick(self)              # the network, restart, power off (1.0.119)
                except Exception as e:          # noqa: BLE001
                    log_sparing('net-tick', 'the network: %s' % e, 'warn', every=600)
                try:
                    hook = getattr(self.store, 'on_event', None)
                    if hook and getattr(self, 'siem', None) is not None:
                        for one in cli_events_take():   # the command line's events (1.0.331)
                            hook(*one)
                except Exception as e:          # noqa: BLE001
                    log_sparing('cli-events', 'the command line\'s events: %s' % e, 'warn', every=600)
                try:
                    names_nfc_asked(self.store)  # the other node put a copy back (1.0.327)
                except Exception as e:          # noqa: BLE001
                    log_sparing('names-nfc-asked', 'the names of tokens: %s' % e, 'warn', every=600)
                try:
                    lockouts_tick(self)         # who is locked out, for the pages (1.0.112)
                except Exception as e:          # noqa: BLE001
                    log_sparing('lockouts-tick', 'the list of who is locked out: %s' % e,
                                'warn', every=600)
                try:
                    ha_watch_tick(self.store)
                except Exception as e:                  # noqa: BLE001
                    log_sparing('tick:ha_watch:' + str(e)[:80], 'the cluster\'s history: %s' % e, 'warn', 3600)
                if getattr(self.store.db, 'columns_missing', False) and \
                        time.monotonic() - getattr(self, '_cols_again', 0) > 600:
                    # A column missing at the start, tried again (1.0.252): every write that used
                    # it failed until the next restart.
                    self._cols_again = time.monotonic()
                    if self.store.db.add_columns_again():
                        self.store.db.upsert('meta', 'k', {'k': 'schema:%s' % node_name(),
                                                           'v': __version__})
                        log('the columns missing at the start are there now')
                if time.monotonic() - last_tidy > 3600:
                    last_tidy = time.monotonic()
                    # In a thread of its own (1.0.57): long directory lookups
                    # and a big first tidy held the heartbeat back, and the
                    # other node took this one for gone.
                    self.background('tidy', self.hourly)
                if CONFIG.get('backup_daily'):
                    today = datetime.now().strftime('%Y-%m-%d')
                    # 3:30 is 03:30 (1.0.44): compared as numbers, not as text.
                    try:
                        hh, mm = (int(x) for x in str(CONFIG.get('backup_at') or '03:30')
                                  .strip().split(':', 1))
                    except ValueError:
                        hh, mm = 3, 30
                    nw = datetime.now()
                    if today != last_backup_day and (nw.hour, nw.minute) >= (hh, mm):
                        # One node of a cluster makes it: the one whose
                        # conditional UPDATE took the day. (1.0.13) The day
                        # counts as done only once that was asked (1.0.94):
                        # a database away just then lost the day's copy.
                        mine = claim_once(self.store, 'backup_day' + (
                            ':' + node_name() if CONFIG.get('ha_mode') == 'replicated' else ''),
                            today)
                        last_backup_day = today
                    else:
                        mine = False
                    if mine:
                        self.background('dump', self.nightly)
            except DbError as e:
                # The database away is said once in a while, not with a
                # traceback every 5 seconds (1.0.59).
                log_sparing('housekeeping-db', 'housekeeping waits for the database: %s'
                            % str(e).split('\n')[0][:200], 'error', every=60)
                try:
                    net_local_trial_lost()      # a network on trial cut it off (1.0.249)
                except Exception:                       # noqa: BLE001
                    pass
            except Exception as e:
                # Spared too, with where it broke (1.0.252): the driver's own errors (a disk full,
                # a server read-only, a file locked) are no DbError - a traceback every 5 s, onto
                # the disk that was full.
                log_sparing('housekeeping:' + type(e).__name__ + str(e)[:40],
                            'housekeeping broke: %s\n%s' % (e, traceback.format_exc()),
                            'error', every=300)
        try:
            self.store.add_event('starting and stopping', 'otp stopped on %s' % node_name())
        except Exception:                               # noqa: BLE001
            pass                # the database away: the rest still stops cleanly (1.0.94)
        self.radius.stop()
        if self.shipper:
            self.shipper.flush()
        if self.siem:
            self.siem.flush()
        if self.api:
            self.api.stop()

    def background(self, name, fn):
        """`fn` in a thread of its own, never two of one name at once."""
        busy = getattr(self, '_bg', None)
        if busy is None:
            busy = self._bg = {}
        t = busy.get(name)
        if t is not None and t.is_alive():
            return
        t = threading.Thread(target=fn, name='otp-' + name, daemon=True)
        busy[name] = t
        t.start()

    def reader(self, wait=None):
        """The database as the pages' long lists read it (1.0.101): the Log
        searched over months, the suggestions under a search box - on a
        connection of their own, with a limit of 20 s a statement. On the one
        every sign-in shares, four such searches at once held RADIUS for
        seconds and the health check failed. `wait`: how long a page waits for
        it while it is being opened (1.0.265) - ReaderBusy past that, never a
        page held for the whole time a database that does not answer takes."""
        main = self.store.db
        if main.engine == 'sqlite':
            return self.store
        if wait is not None:
            if not self._reader_lock.acquire(timeout=max(0.0, float(wait))):
                raise ReaderBusy('the connection of the lists is busy')
            try:
                return self._reader_open(main)
            finally:
                self._reader_lock.release()
        with self._reader_lock:
            return self._reader_open(main)

    def _reader_open(self, main):
        """The lists' own connection, opened when it is not (under _reader_lock)."""
        r = self._reader
        if r is not None and r.db.where() != main.where():
            try:
                r.db.close()
            except Exception:                       # noqa: BLE001
                pass
            r = self._reader = None
        if r is None:
            try:
                r = self._reader = Storage.view(
                    db_open({k: CONFIG.get(k) for k in DB_KEYS}, statement_s=20))
            except Exception as e:                  # noqa: BLE001
                log_sparing('reader-db', 'the lists of the pages read through the shared '
                            'connection: their own could not be opened (%s)'
                            % str(e).split('\n')[0][:200], 'warn')
                return self.store
        return r

    def hourly(self):
        if CONFIG.get('ha_mode') == 'replicated' and self.store.db.engine == 'postgres':
            try:
                ha_sequences_check(self.store.db, int(CONFIG.get('ha_slot') or 1))
            except Exception as e:                      # noqa: BLE001
                log('the numbering of the tables could not be checked: %s' % e, 'warn')
            # The other node's columns again (1.0.94): tried once at start, a
            # peer away just then kept replication to it stalled until its
            # own upgrade. Adding what is there already does nothing.
            ha_peer_columns()
            # A table the other node has and this node's subscription does
            # not take yet - one a later version added, the two nodes
            # upgraded by hand - taken from now on (1.0.101).
            try:
                db = self.store.db
                sub = ha_sub_here(db, 3 - int(CONFIG.get('ha_slot') or 1))
                if sub and int(db.value('SELECT COUNT(*) FROM pg_subscription_rel r JOIN '
                                        'pg_subscription s ON s.oid = r.srsubid WHERE '
                                        's.subname = ?', (sub,)) or 0) < len(TABLES):
                    db.run(RawSql('ALTER SUBSCRIPTION %s REFRESH PUBLICATION WITH '
                                  '(copy_data = false)' % sub))
            except Exception as e:                      # noqa: BLE001
                log('the tables taken from the other node could not be read again: %s'
                    % str(e).split('\n')[0][:200], 'info')
        try:
            dbguard_tidy(self.store)                    # signatures of sign-ins over (1.0.231)
        except Exception:                               # noqa: BLE001
            pass
        try:
            chal_tidy(self.store)                       # codes asked for and gone (1.0.76)
        except Exception as e:                          # noqa: BLE001
            log('the old challenges could not be tidied: %s' % e, 'warn')
        try:
            once_tidy(self.store)                       # used once, long ago (1.0.101)
        except Exception as e:                          # noqa: BLE001
            log('the codes used once could not be tidied: %s' % e, 'warn')
        try:
            # The owners' accounts looked at once an hour (1.0.344), by one node of two.
            if CONFIG.get('ha_mode') != 'replicated' or claim_once(
                    self.store, 'dirstate_hour', time.strftime('%Y-%m-%d %H')):
                self.dir_states_later()
        except Exception as e:                          # noqa: BLE001
            log('the accounts in the directory could not be looked at: %s' % e, 'warn')
        try:
            token_trash_tidy(self.store)                # the trash kept to its days (1.0.344)
        except Exception as e:                          # noqa: BLE001
            log('the trash of tokens could not be tidied: %s' % e, 'warn')
        try:
            self.fill_names(limit=100)
        except Exception as e:                          # noqa: BLE001
            log('names from the directory: %s' % e, 'warn')
        try:
            # One node of two deletes the old rows; the deletes go over to the
            # other anyway (1.0.57).
            if CONFIG.get('ha_mode') == 'replicated' and not claim_once(
                    self.store, 'tidy_hour', time.strftime('%Y-%m-%d %H')):
                return
            gone = self.store.tidy()
            if any(gone.values()):
                log('tidied: %s' % gone)
        except Exception as e:                          # noqa: BLE001
            log('tidying broke: %s' % e, 'warn')

    def nightly(self):
        try:
            # As isemon's: the engine's own dump every night, or a portable
            # copy where its program is missing.
            make_dump(self.store, 'daily')
        except Exception as e:                          # noqa: BLE001
            self.store.add_event('backups', 'the daily dump failed: %s' % e, 'bad')
        try:
            note_size(self.store)
        except Exception:                               # noqa: BLE001
            pass

    def _hup_signal(self, *_):
        # The token readable by the pages again at once (1.0.232): systemd gave /run/otp to
        # otp:otp just before it sent this (systemctl reload), and the loop below sees the
        # signal only up to 5 s later - the VIP address had already gone.
        try:
            run_dir_keep()
        except Exception:                               # noqa: BLE001
            pass
        self.hup_asked.set()

    def _hup(self):
        log_open()
        # logrotate's every night (1.0.186): the logs opened again and nothing
        # else - read again, the caches RADIUS answers from started empty and
        # the directories were made anew. config.json changed (otp --set,
        # systemctl reload after an edit): read again, as before.
        try:
            sig = hashlib.sha256(CONFIG_FILE.read_bytes()).hexdigest()
        except OSError:
            sig = None
        if sig is not None and sig == getattr(self, 'conf_sig', None):
            log('the logs opened again (SIGHUP; config.json as it was)')
            return
        try:
            self.reload_all('SIGHUP')
            # Only once read (1.0.252): taken as read when it failed, every SIGHUP after it saw
            # the same file and only opened the logs again.
            self.conf_sig = sig
        except Exception as e:
            log('reading the configuration again failed: %s' % e, 'error')


# ---------------------------------------------------------------------------
# Moving to another database, looking after the one in use, tuning its
# server - the database page, as isemon has it
# ---------------------------------------------------------------------------
ENGINE_WORDS = {'sqlite': 'the file on this machine (SQLite)', 'mariadb': 'MariaDB',
                'postgres': 'PostgreSQL'}
# DB_KEYS is 00_head's (1.0.94): a second one here, without db_tls and
# db_tls_ca, left the database's TLS out of the test before a save, of the
# cluster's bundle and of the move to another database.
DB_IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,62}\Z')


def file_db_settings():
    """The database settings as config.json has them now - Set it up writes
    the address and the password made there while the old database is
    still the one in use, and the steps after it must find them (1.0.37)."""
    try:
        with open(str(CONFIG_FILE), encoding='utf-8') as f:
            got = json.load(f)
        return {k: got[k] for k in DB_KEYS if k in got} if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def engine_asked(given):
    """The database the page means: what it typed, over what is set."""
    c = {k: CONFIG.get(k) for k in DB_KEYS}
    on_file = file_db_settings()
    for k, v in on_file.items():
        if k != 'db_engine':
            c[k] = v
    was = dict(c)
    kept_pw = False
    for k, v in (given or {}).items():
        if k not in DB_KEYS or v is None:
            continue
        if k == 'db_password' and is_masked(v):
            kept_pw = True
            continue
        c[k] = v
    elsewhere = any(str(c.get(k) or '') != str(was.get(k) or '')
                    for k in ('db_engine', 'db_host', 'db_port', 'db_user'))
    if kept_pw and was.get('db_password') and elsewhere:
        # The password kept goes to the database it was given for only (1.0.207):
        # another server typed in was sent the one of this - asked for in clear,
        # libpq gives it.
        raise ValueError('another database server or account: type its password')
    given_pw = (given or {}).get('db_password')
    if elsewhere and (given_pw is None or given_pw == '') and not kept_pw:
        # None typed for another server or account (1.0.217): the one in use was taken
        # all the same - sent to the server typed in, and given to the account set up
        # there instead of a new one.
        c['db_password'] = ''
    if c.get('db_engine') not in ('sqlite', 'mariadb', 'postgres'):
        raise ValueError('the engine is sqlite, mariadb or postgres')
    # Nor the encryption of the server in use (1.0.291, with a database agent): verify-full and
    # the authority of the server in use are that server's - carried to another one, a MariaDB
    # without TLS yet was asked for it, a PostgreSQL checked against an authority that never
    # signed its certificate. Off unless asked; Database -> TLS turns it on there afterwards.
    # Without an agent as it always was.
    if c.get('db_engine') != 'sqlite' and (given or {}).get('db_tls') is None and \
            'db_agent_on' in globals() and db_agent_on() and db_other_server(c):
        c['db_tls'] = ''
        if (given or {}).get('db_tls_ca') is None:
            c['db_tls_ca'] = ''
    for k in ('db_name', 'db_user'):
        if c['db_engine'] != 'sqlite' and not DB_IDENT.match(str(c.get(k) or '')):
            raise ValueError('%s is letters, digits and _ only, starting with a letter' % k)
    return c


def db_open(c, statement_s=None):
    return Db(c.get('db_engine') or 'sqlite', c.get('db_host') or '', c.get('db_port') or 0,
              c.get('db_name') or 'otp', c.get('db_user') or 'otp', c.get('db_password') or '',
              c.get('db_timeout_s') or 10,
              tls=c.get('db_tls') if 'db_tls' in c else CONFIG.get('db_tls'),
              tls_ca=c.get('db_tls_ca') if 'db_tls_ca' in c else CONFIG.get('db_tls_ca'),
              statement_s=statement_s)


def db_own(store, statement_s=0):
    """A connection of its own to the database in use, for a long job
    (1.0.101): a VACUUM FULL, a check of every table - on the one every
    sign-in shares, each held them all for as long as it took. SQLite has
    one file and one connection: that one. Closed by the caller."""
    if store.db.engine == 'sqlite':
        return None
    return db_open({k: CONFIG.get(k) for k in DB_KEYS}, statement_s=statement_s)


def same_database(c, db):
    """Whether the page's database is the one in use."""
    if c.get('db_engine') != db.engine:
        return False
    if db.engine == 'sqlite':
        return True
    port = int(c.get('db_port') or {'mariadb': 3306, 'postgres': 5432}[db.engine])
    here = {'', 'localhost', '127.0.0.1', '::1'}
    a, b = str(c.get('db_host') or '').lower(), str(db.host or '').lower()
    return ((a == b or (a in here and b in here)) and port == int(db.port or port)
            and str(c.get('db_name')) == str(db.name))


# A server told by what it is, not by the name it was reached by (1.0.217): 127.1, 0.0.0.0,
# the machine's own name or address, an alias - each was taken for another server, and
# "Empty it first" dropped the tables of the database in use.
DB_SERVER_ID_SQL = {
    'postgres': "SELECT pg_postmaster_start_time()::text || ' ' || current_setting('port')",
    'mariadb': "SELECT CONCAT(@@hostname, ' ', @@port, ' ', @@datadir)",
}


def db_server_id(db):
    """Who the server of an open Db is: '' when it cannot be said."""
    try:
        return str(db.value(RawSql(DB_SERVER_ID_SQL[db.engine])) or '')
    except Exception:                                   # noqa: BLE001
        return ''


def db_same_place(store, c):
    """Whether the page's database is the one in use - by its address, or by asking
    the server it reaches who it is. A server that cannot be reached is not it."""
    if same_database(c, store.db):
        return True
    if c.get('db_engine') != store.db.engine or store.db.engine == 'sqlite':
        return False
    here = db_server_id(store.db)
    if not here:
        return False
    try:
        far = db_open(c)
    except Exception:                                   # noqa: BLE001
        return False
    try:
        return db_server_id(far) == here and str(c.get('db_name')) == str(store.db.name)
    finally:
        try:
            far.close()
        except Exception:                               # noqa: BLE001
            pass


def db_driver_here(engine):
    """Whether this machine's Python can speak to that kind of server (1.0.214): the
    wizard says what to install before it asks anything else."""
    import importlib.util
    name = {'postgres': 'psycopg2', 'mariadb': 'pymysql'}.get(engine)
    return bool(name and importlib.util.find_spec(name))


def db_try(c):
    """Reach a database as this program would. Never raises."""
    out = {'reached': False, 'engine': c.get('db_engine'),
           'words': ENGINE_WORDS.get(c.get('db_engine'), c.get('db_engine'))}
    try:
        db = db_open(c)
    except Exception as e:
        out['trouble'] = str(e).split('\n')[0][:300]
        return out
    try:
        out['reached'] = True
        out['where'] = db.where()
        out['version'] = db.version()
        names = db.tables()
        ours = [t for t in TABLES if t in names]
        out['tables'] = ours
        out['rows'] = sum(int(db.value('SELECT COUNT(*) FROM %s' % t) or 0)
                          for t in ours if t not in ('meta',))
        try:
            db.run('CREATE TABLE otp_probe (x INTEGER)')
            db.run('DROP TABLE otp_probe')
            out['writable'] = True
        except Exception as e:
            out['writable'] = False
            out['trouble'] = 'it answers, but this account may not make a table: %s' % (
                str(e).split('\n')[0][:200])
    except Exception as e:
        out['trouble'] = str(e).split('\n')[0][:300]
    finally:
        db.close()
    return out


def db_password_made():
    alphabet = 'abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(24))


def _db_make_not_live(live, eng, user, cur):
    if not live or live.get('engine') != eng or not live.get('server'):
        return
    try:
        cur.execute(DB_SERVER_ID_SQL[eng])
        there = str((cur.fetchone() or [''])[0] or '')
    except Exception:                                   # noqa: BLE001
        there = ''
    if there == live['server'] and str(user) == str(live.get('user') or ''):
        raise ValueError('the account %s is the one this node uses now on that server: give '
                         'the new database another account name (its password would change '
                         'under the database in use)' % user)


def db_make(c, admin_user, admin_password, live=None):
    """The database and its account, made by an administrator of that
    server who is used for this one connection and kept nowhere. `live`:
    {'engine', 'server', 'user'} of the database in use - its account is never
    given a new password here (1.0.217): another database set up on the same
    server under the same account name changed the password this node signs in
    with, and the next restart could not reach its own database."""
    eng = c['db_engine']
    host = str(c.get('db_host') or '127.0.0.1')
    port = int(c.get('db_port') or {'mariadb': 3306, 'postgres': 5432}[eng])
    name, user, pw = c['db_name'], c['db_user'], c['db_password']
    done = []
    if eng == 'mariadb':
        import pymysql
        conn = pymysql.connect(host=host, port=port, user=admin_user, password=admin_password,
                               connect_timeout=int(c.get('db_timeout_s') or 10), autocommit=True)
        try:
            cur = conn.cursor()
            _db_make_not_live(live, eng, user, cur)
            cur.execute('CREATE DATABASE IF NOT EXISTS `%s` CHARACTER SET utf8mb4 '
                        'COLLATE utf8mb4_unicode_ci' % name)
            done.append('the database %s' % name)
            local = host in ('localhost', '127.0.0.1', '::1')
            try:
                cur.execute('SET SESSION sql_log_off = 1')      # its general log (1.0.207)
            except Exception:                                   # noqa: BLE001
                pass
            for at in (('localhost', '127.0.0.1') if local else ('%',)):
                cur.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (user, at, pw))
                cur.execute("ALTER USER %s@%s IDENTIFIED BY %s", (user, at, pw))
                cur.execute('GRANT ALL PRIVILEGES ON `%s`.* TO %%s@%%s' % name, (user, at))
                done.append("the account '%s'@'%s', with every right on %s and none elsewhere"
                            % (user, at, name))
            cur.execute('FLUSH PRIVILEGES')
        finally:
            conn.close()
        return done
    import psycopg2
    conn = psycopg2.connect(host=host, port=port, user=admin_user, password=admin_password,
                            dbname='postgres', connect_timeout=int(c.get('db_timeout_s') or 10))
    conn.autocommit = True
    try:
        cur = conn.cursor()
        # Not into the server's own log (1.0.207): the statement with the password in
        # it was logged on any error (log_min_error_statement) or with log_statement
        # ddl. Only a superuser may say so - tried, and on without it.
        for quiet in ("SET log_statement = 'none'", "SET log_min_error_statement = 'panic'"):
            try:
                cur.execute(quiet)
            except Exception:                           # noqa: BLE001
                pass
        _db_make_not_live(live, eng, user, cur)
        cur.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', (user,))
        if cur.fetchone():
            cur.execute('ALTER ROLE "%s" WITH LOGIN PASSWORD %%s' % user, (pw,))
            done.append('the account %s was there; its password is new' % user)
        else:
            cur.execute('CREATE ROLE "%s" WITH LOGIN PASSWORD %%s' % user, (pw,))
            done.append('the account %s' % user)
        cur.execute('SELECT 1 FROM pg_database WHERE datname = %s', (name,))
        if cur.fetchone():
            cur.execute('ALTER DATABASE "%s" OWNER TO "%s"' % (name, user))
            done.append('the database %s was there; %s owns it now' % (name, user))
        else:
            # Compared and lowered as the other engines and a cluster's databases
            # are (1.0.208): a server set up under C knew no Ž from ž, one under
            # a language put clients in another order.
            try:
                cur.execute("CREATE DATABASE \"%s\" OWNER \"%s\" ENCODING 'UTF8' TEMPLATE "
                            "template0 LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8'" % (name, user))
            except psycopg2.Error:
                cur.execute("CREATE DATABASE \"%s\" OWNER \"%s\" ENCODING 'UTF8' TEMPLATE "
                            "template0" % (name, user))
            done.append('the database %s, owned by %s' % (name, user))
    finally:
        conn.close()
    conn = psycopg2.connect(host=host, port=port, user=admin_user, password=admin_password,
                            dbname=name, connect_timeout=int(c.get('db_timeout_s') or 10))
    conn.autocommit = True
    try:
        conn.cursor().execute('GRANT ALL ON SCHEMA public TO "%s"' % user)
    except Exception:
        pass
    finally:
        conn.close()
    return done


def db_empty(c):
    db = db_open(c)
    try:
        gone = []
        for t in reversed(TABLES):
            if t in db.tables():
                db.run('DROP TABLE %s' % t)
                gone.append(t)
        return gone
    finally:
        db.close()


# ---- one long job at a time, which the page asks after ---------------------
DB_JOB = {'id': 0, 'what': '', 'running': False, 'done': 0, 'whole': 0, 'says': '',
          'error': '', 'result': None, 'began': 0, 'ended': 0}
DB_JOB_LOCK = threading.Lock()


def db_job_elsewhere():
    """A job on the database going on on another node now, or None (1.0.211):
    one of each node at once - a copy put back on one while the other erased -
    and replication stopped on the rows they both wrote."""
    store = HA_STORE.get('store')
    if store is None or not in_cluster(store):
        return None
    try:
        for r in store.db.rows("SELECT v FROM meta WHERE k LIKE 'db!_job:%' ESCAPE '!'"):
            one = json.loads(r['v'] or 'null') or {}
            if one.get('running') and one.get('node') and one['node'] != node_name() and \
                    time.time() - float(one.get('at') or one.get('began') or 0) < 300:
                return one
    except Exception:                                   # noqa: BLE001
        return None
    return None


def db_job(what, work):
    other = db_job_elsewhere()
    if other:
        raise ValueError('%s is going on on %s - one at a time'
                         % (other.get('what') or 'a job on the database', other['node']))
    with DB_JOB_LOCK:
        if DB_JOB['running']:
            raise ValueError('%s is going on already' % DB_JOB['what'])
        if RESTORE_ONE.locked():
            raise ValueError('a database is being put back - wait for it to end')      # 1.0.287
        try:
            here = json.loads(HA_STORE['store'].get_meta('db_job:' + node_name()) or 'null') or {}
        except Exception:                               # noqa: BLE001
            here = {}
        pid = int(here.get('pid') or 0) if isinstance(here, dict) else 0
        if pid and pid != os.getpid() and here.get('running') and time.time() - float(here.get('at') or 0) < 300:
            try:
                os.kill(pid, 0)
                raise ValueError('%s is going on on this node (otp on the command line) - wait for it to end'
                                 % (here.get('what') or 'a job on the database'))
            except ProcessLookupError:
                pass
            except PermissionError:
                raise ValueError('a database is being put back on this node - wait for it to end')
        DB_JOB.update({'id': DB_JOB['id'] + 1, 'what': what, 'running': True, 'done': 0,
                       'whole': 0, 'says': '', 'error': '', 'result': None,
                       'began': time.time(), 'ended': 0})

    def progress(done, whole, says):
        DB_JOB.update({'done': done, 'whole': whole, 'says': says})
        if time.time() - DB_JOB.get('_pub', 0) > 1:
            DB_JOB['_pub'] = time.time()
            job_publish({k: v for k, v in DB_JOB.items() if not k.startswith('_')})

    def run():
        try:
            DB_JOB['result'] = work(progress)
        except Exception as e:
            DB_JOB['error'] = scrub_secret(str(e).split('\n')[0][:400])
            log('%s failed: %s' % (what, scrub_secret(e)), 'error')
        finally:
            DB_JOB.update({'running': False, 'ended': time.time()})
            job_publish({k: v for k, v in DB_JOB.items() if not k.startswith('_')})

    def beat():
        # Said again every half minute, so the other node - or this one,
        # after a restart - can tell a job going on from one that died.
        apart = {}
        try:
            while DB_JOB.get('running'):
                time.sleep(30)
                if DB_JOB.get('running'):
                    job_publish_apart({k: v for k, v in DB_JOB.items() if not k.startswith('_')}, apart)
        finally:
            job_apart_close(apart)

    threading.Thread(target=run, name='db-job', daemon=True).start()
    threading.Thread(target=beat, name='db-job-beat', daemon=True).start()
    return dict(DB_JOB)


def db_move(store, c, by):
    """Everything here into the other database, through a copy."""
    def work(progress):
        progress(0, 0, 'making a copy of what is here')
        began = time.time()
        before = store.counts()
        copy = make_backup(store, 'before moving, by %s' % by, by=by)
        whole = sum(before.values())
        far = db_open(c)
        tally = {}
        try:
            def along(table, done):
                tally[table] = done
                progress(sum(tally.values()), whole, '%s: %s' % (table, done))
            load_tables(far, copy, say=along)
            # What the rows say of the database server in use is not true of another one
            # (1.0.291, with a database agent): its certificate from otp's authority, what its
            # agent said, the meter's reading. The new server's are written as they come.
            if 'db_agent_on' in globals() and (db_agent_on() or db_local_on()) and \
                    db_other_server(c):
                for k in DB_SERVER_ROWS:
                    try:
                        far.run('DELETE FROM meta WHERE k = ?', (k + node_name(),))
                    except Exception as e:              # noqa: BLE001
                        log('the rows of the old database server could not be left out: %s' % e,
                            'warn')
            dbguard_resign(SimpleStore(far))       # the rows carried signed there (1.0.231)
            after = {t: int(far.value('SELECT COUNT(*) FROM %s' % t) or 0)
                     for t in TABLES if t != 'meta'}
            words = 'everything was carried into %s (%s), by %s' % (
                ENGINE_WORDS.get(c['db_engine']), db_where(c), by)
            store.add_event('settings', words, who=by)
            # What was written here while it was carried goes across too, the
            # move's own words with it (1.0.208): its newest event older than this
            # one's by more than a minute, "Start using it" refused the copy just
            # made, for good.
            try:
                for r in store.db.rows('SELECT ts, kind, node, level, who, words FROM events '
                                       'WHERE ts >= ? ORDER BY ts', (began,)):
                    far.insert('events', dict(r))
            except Exception as e:                      # noqa: BLE001
                log('the events of the move could not be carried as well: %s' % e, 'warn')
        finally:
            far.close()
        short = {t: (before.get(t, 0), after.get(t, 0)) for t in after
                 if after.get(t, 0) < before.get(t, 0) and t not in ('sessions',)}
        progress(whole, whole, 'done')
        return {'copy': copy.name, 'rows': sum(after.values()), 'short': short,
                'where': db_where(c)}
    return db_job('carrying everything across', work)


def db_where(c):
    if c.get('db_engine') == 'sqlite':
        return str(DB_FILE)
    return '%s@%s:%s/%s' % (c.get('db_user'), c.get('db_host') or 'localhost',
                            c.get('db_port') or {'mariadb': 3306, 'postgres': 5432}
                            [c['db_engine']], c.get('db_name'))


# ---- looking after the one in use --------------------------------------------
def db_table_sizes(db):
    """Rows and bytes of every table, as far as the engine says."""
    out = []
    sizes = {}
    try:
        if db.engine == 'mariadb':
            for r in db.rows('SELECT TABLE_NAME AS t, DATA_LENGTH + INDEX_LENGTH AS b, '
                             'DATA_FREE AS f FROM information_schema.TABLES '
                             'WHERE TABLE_SCHEMA = DATABASE()'):
                sizes[r['t']] = (int(r['b'] or 0), int(r['f'] or 0))
        elif db.engine == 'postgres':
            for t in TABLES:
                sizes[t] = (int(db.value('SELECT pg_total_relation_size(?)', (t,)) or 0), 0)
        else:
            try:
                for r in db.rows('SELECT name AS t, SUM(pgsize) AS b FROM dbstat GROUP BY name'):
                    sizes[r['t']] = (int(r['b'] or 0), 0)
            except Exception:
                pass
    except Exception:
        pass
    for t in TABLES:
        try:
            n = int(db.value('SELECT COUNT(*) FROM %s' % t) or 0)
        except Exception:
            n = 0
        b, free = sizes.get(t, (None, 0))
        out.append({'table': t, 'rows': n, 'bytes': b, 'free': free})
    return out


def db_free_inside(db):
    """Room the engine holds that it would give back to the disk."""
    try:
        if db.engine == 'sqlite':
            pages = int(db.value('PRAGMA freelist_count') or 0)
            return pages * int(db.value('PRAGMA page_size') or 4096)
        if db.engine == 'mariadb':
            return int(db.value('SELECT SUM(DATA_FREE) FROM information_schema.TABLES '
                                'WHERE TABLE_SCHEMA = DATABASE()') or 0)
        return int(db.value('SELECT COALESCE(SUM(n_dead_tup), 0) FROM pg_stat_user_tables') or 0)
    except Exception:
        return 0


def db_check(db):
    """Read the database through and say whether anything is broken."""
    said = []
    if db.engine == 'sqlite':
        got = [r for r in db.rows('PRAGMA integrity_check')]
        words = [list(r.values())[0] for r in got]
        return {'ok': words == ['ok'], 'said': words[:20]}
    if db.engine == 'mariadb':
        ok = True
        for t in TABLES:
            with db.unlimited():                # minutes on a large log (1.0.252)
                got = db.rows('CHECK TABLE %s' % t)
            for r in got:
                v = {k.lower(): x for k, x in r.items()}
                if str(v.get('msg_type')).lower() in ('error', 'warning') or \
                        str(v.get('msg_text')).lower() not in ('ok', 'table is already up to date'):
                    ok = False
                    said.append('%s: %s' % (t, v.get('msg_text')))
        return {'ok': ok, 'said': said or ['every table: OK']}
    ok = True
    for t in TABLES:
        try:
            n = db.value('SELECT COUNT(*) FROM %s' % t)
            said.append('%s: %s row(s) read' % (t, n))
        except Exception as e:
            ok = False
            said.append('%s: %s' % (t, str(e).split('\n')[0]))
    return {'ok': ok, 'said': said}


def db_statistics(db):
    """Fresh statistics for the planner - quick, nothing is locked."""
    if db.engine == 'sqlite':
        db.run('ANALYZE')
        db.run('PRAGMA optimize')
    elif db.engine == 'mariadb':
        for t in TABLES:
            db.rows('ANALYZE TABLE %s' % t)
    else:
        db.run('ANALYZE')
    return 'the statistics of every table are fresh'


def db_give_back(store, progress):
    """Give the room deleted rows left back to the disk: VACUUM, OPTIMIZE
    TABLE, VACUUM FULL. Each holds a table shut while it works."""
    own = db_own(store)
    # In a cluster this node rests meanwhile (1.0.150): the tables are held
    # shut, and RADIUS waited on them - the other node answers. Alone, the
    # page says first that sign-ins wait for it.
    rest = bool(CONFIG.get('ha_mode')) and any(n.get('alive') and not n.get('me')
                                               for n in ha_nodes(store))
    if rest:
        RESTORE_WHY[0] = 'the database gives its room back'
        RESTORE_RUNNING.set()
    try:
        return _db_give_back(own or store.db, progress)
    finally:
        if rest:
            RESTORE_RUNNING.clear()
        if own:
            own.close()


def _db_give_back(db, progress):
    before = db.size()
    if db.engine == 'sqlite':
        progress(0, 1, 'VACUUM')
        db.run('PRAGMA wal_checkpoint(TRUNCATE)')
        db.run('VACUUM')
        db.run('PRAGMA wal_checkpoint(TRUNCATE)')
    else:
        for i, t in enumerate(TABLES):
            progress(i, len(TABLES), t)
            if db.engine == 'mariadb':
                with db.unlimited():            # minutes on a large log (1.0.252)
                    db.rows('OPTIMIZE TABLE %s' % t)
            else:
                db.run('VACUUM (FULL, ANALYZE) %s' % t)
    after = db.size()
    progress(1, 1, 'done')
    return {'before': before, 'after': after}


def db_prune(store, days):
    """Forget the requests and the checks of a code older than `days`."""
    edge = time.time() - int(days) * 86400 if int(days) > 0 else time.time() + 86400
    gone = {}
    for t in ('radius_log', 'otp_log'):
        # In batches (1.0.57): one DELETE of millions of rows held RADIUS -
        # and the health check the VIP address follows - for minutes.
        gone[t] = store.delete_older(t, edge)
    return gone


# ---- the server's own settings, for its machine (isemon's DbTune, smaller) --
def tune_machine(c, typed):
    """What the database server's machine has: read here when it is this
    machine, typed on the page when it is not."""
    host = str(c.get('db_host') or '').lower()
    local = host in ('', 'localhost', '127.0.0.1', '::1') or host == socket.gethostname().lower()
    facts = {'local': local, 'ram_gb': None, 'cpus': None, 'disk': None, 'avail': None,
             'ram': None, 'virtual': None, 'rotational': None,
             'source': 'this machine' if local else ''}
    if not local and db_agent_here(c):
        # A server of its own, told by its agent (1.0.289).
        try:
            f = db_agent_call('status', timeout=20).get('facts') or {}
            facts.update(ram=f.get('ram'), avail=f.get('avail'), cpus=f.get('cpus'),
                         virtual=f.get('virtual'), source='the database server (otp-db-agent)')
            if facts['ram']:
                facts['ram_gb'] = round(facts['ram'] / 1073741824.0, 1)
        except ValueError:
            pass
    if local:
        try:
            with open('/proc/meminfo') as f:
                for line in f:
                    if line.startswith('MemTotal:'):
                        facts['ram'] = int(line.split()[1]) * 1024
                    elif line.startswith('MemAvailable:'):
                        facts['avail'] = int(line.split()[1]) * 1024
            if facts['ram']:
                facts['ram_gb'] = round(facts['ram'] / 1073741824.0, 1)
        except OSError:
            pass
        facts['cpus'] = os.cpu_count()
        try:
            with open('/proc/cpuinfo') as f:
                facts['virtual'] = ' hypervisor' in f.read()
        except OSError:
            pass
        try:
            rot = [open(p).read().strip() for p in
                   [str(x) for x in Path('/sys/block').glob('*/queue/rotational')]
                   if not re.search(r'/(loop|ram|zram|sr|dm-)\d', p)]
            if rot:
                facts['rotational'] = all(r == '1' for r in rot)
        except OSError:
            pass
    for k in ('ram_gb', 'cpus'):
        if typed.get(k) not in (None, ''):
            try:
                v = float(str(typed[k]).replace(',', '.')) if k == 'ram_gb' else int(typed[k])
            except ValueError:
                raise ValueError('the memory is a number of GB, the processors a whole number')
            if k == 'ram_gb' and facts['ram_gb'] and abs(v - facts['ram_gb']) > 0.05 * v:
                facts['source'] = 'typed' if not local else facts['source']
            if k == 'cpus' and v != facts['cpus'] and not local:
                facts['source'] = 'typed'
            facts[k] = v
            if k == 'ram_gb':
                facts['ram'] = int(v * 1073741824)
    return facts


def tune_commit_ms(db):
    """How long the server takes to make one small write safe: the middle of
    twenty, each its own transaction, less a round trip."""
    if db.engine == 'sqlite':
        return None
    took, trip = [], []
    # A row of this node's own (1.0.59): two nodes measuring at once wrote
    # the same key, and replication stopped on the duplicate.
    probe = 'tune_probe:' + node_name()
    try:
        # The row is there to be written (1.0.44): an UPDATE of nothing
        # commits nothing and every disk looked fast.
        db.run('DELETE FROM meta WHERE k = ?', (probe,))
        db.run('INSERT INTO meta (k, v) VALUES (?, ?)', (probe, '0'))
        for _ in range(5):
            t = time.perf_counter()
            db.value('SELECT 1')
            trip.append(time.perf_counter() - t)
        for i in range(20):
            t = time.perf_counter()
            db.run('UPDATE meta SET v = ? WHERE k = ?', (str(i), probe))
            took.append(time.perf_counter() - t)
        db.run('DELETE FROM meta WHERE k = ?', (probe,))
    except Exception:                                   # noqa: BLE001
        return None
    took.sort()
    trip.sort()
    return max(0.0, (took[len(took) // 2] - trip[len(trip) // 2]) * 1000.0)


def tune_disk_guess(facts, commit_ms):
    """As isemon's: what the disk says of itself first - except in a virtual
    machine, where a disk says it spins whatever it is on - then how long a
    small write takes to be made safe."""
    rot = facts.get('rotational')
    if rot is False:
        return 'ssd', 'the disk says it does not spin'
    if rot is True and not facts.get('virtual'):
        return 'hdd', 'the disk says it spins'
    if commit_ms is not None:
        if commit_ms < 2.5:
            return 'ssd', 'a write is made safe in %.1f ms, which is an SSD' % commit_ms
        if commit_ms > 6:
            return 'hdd', 'a write is made safe in %.1f ms, which is a disk that spins' % commit_ms
    return 'ssd', ('not known for certain - most servers are on SSDs now; choose the other if '
                   'this one is not')


def _mb(n):
    n = int(n)
    return '%dGB' % (n // 1024) if n >= 1024 and n % 1024 == 0 else '%dMB' % n


def tune_plan(engine, m):
    """name -> (value, why, needs_restart)"""
    ram = int((m.get('ram_gb') or 4) * 1024)
    cpus = max(1, int(m.get('cpus') or 2))
    ssd = (m.get('disk') or 'ssd') == 'ssd'
    # Shared with otp itself (and nginx, PHP) when it is this machine.
    share = 0.8 if m.get('local') else 1.0
    if engine == 'postgres':
        sb = max(128, min(int(ram * share / 4), 16384))
        return {
            'shared_buffers': (_mb(sb), 'a quarter of the memory: the server’s own cache', True),
            'effective_cache_size': (_mb(int(ram * share * 3 / 4)),
                                     'how much the planner may assume is cached', False),
            'maintenance_work_mem': (_mb(max(64, min(ram // 16, 2048))),
                                     'for VACUUM and building indexes', False),
            'work_mem': (_mb(max(4, min(ram // 256, 64))), 'for each sort and hash', False),
            'wal_buffers': ('16MB', 'the write-ahead log’s buffer', True),
            'max_wal_size': ('4GB' if ssd else '2GB', 'fewer checkpoints under load', False),
            'min_wal_size': ('1GB', 'kept between checkpoints', False),
            'checkpoint_completion_target': ('0.9', 'checkpoints spread out', False),
            'random_page_cost': ('1.1' if ssd else '4', 'an SSD reads anywhere as fast', False),
            'effective_io_concurrency': ('200' if ssd else '2', 'reads the disk takes at once', False),
            'max_worker_processes': (str(max(8, cpus)), 'one per processor', True),
            'max_parallel_workers': (str(cpus), 'parallel queries over every processor', False),
            'max_parallel_workers_per_gather': (str(max(1, min(4, cpus // 2))),
                                                'per query', False),
        }
    pool = max(128, int(ram * share * (0.5 if m.get('local') else 0.7)) // 128 * 128)
    return {
        'innodb_buffer_pool_size': (str(pool * 1048576), 'the server’s own cache: %s'
                                    % _mb(pool), False),
        'innodb_log_file_size': (str(min(pool // 4, 2048) * 1048576),
                                 'a log large enough for a busy hour', True),
        'innodb_flush_method': ('O_DIRECT', 'no second copy in the system’s cache', True),
        'innodb_io_capacity': ('2000' if ssd else '200', 'what the disk takes per second', False),
        'innodb_io_capacity_max': ('4000' if ssd else '400', '...at most', False),
        'innodb_flush_neighbors': ('0' if ssd else '1', 'an SSD has no neighbours', False),
        'tmp_table_size': (str(64 * 1048576), 'in-memory temporary tables', False),
        'max_heap_table_size': (str(64 * 1048576), '...the same', False),
        'table_open_cache': ('2000', 'tables kept open', False),
    }


def tune_keep_workers(db, plan, now):
    """The background workers as replication needs them (1.0.211): parallel queries
    as many as the processors and max_worker_processes no more than that left
    replication's apply and table-sync workers no slot, and its rows stopped
    coming. Its own kept free; a value someone raised is never lowered."""
    out = dict(plan)
    try:
        repl = CONFIG.get('ha_mode') == 'replicated' or \
            int(db.value('SELECT COUNT(*) FROM pg_subscription') or 0) > 0
    except Exception:                                   # noqa: BLE001
        repl = CONFIG.get('ha_mode') == 'replicated'
    reserve = 0
    if repl:
        try:
            reserve = int(db.value('SHOW max_logical_replication_workers') or 4) + 2
        except Exception:                               # noqa: BLE001
            reserve = 6
    try:
        have = int(now.get('max_worker_processes') or 0)
    except ValueError:
        have = 0
    v, why, rs = out['max_worker_processes']
    want = max(int(v) + reserve, have)
    out['max_worker_processes'] = (str(want), why + (' - and replication\'s own workers'
                                                    if reserve else ''), rs)
    v, why, rs = out['max_parallel_workers']
    out['max_parallel_workers'] = (str(max(1, min(int(v), want - reserve))), why, rs)
    v, why, rs = out['max_parallel_workers_per_gather']
    out['max_parallel_workers_per_gather'] = (
        str(max(1, min(int(v), int(out['max_parallel_workers'][0])))), why, rs)
    return out


def tune_current(db, names):
    out = {}
    for n in names:
        try:
            if db.engine == 'postgres':
                out[n] = str(db.value('SHOW %s' % n))
            else:
                r = db.row("SHOW GLOBAL VARIABLES LIKE ?", (n,))
                out[n] = str(list(r.values())[1]) if r else ''
        except Exception:
            out[n] = ''
    return out


def tune_same(engine, a, b):
    def norm(v):
        v = str(v).strip()
        m = re.match(r'^(\d+(?:\.\d+)?)\s*(kB|MB|GB|TB)?\Z', v, re.I)
        if not m:
            return v.lower()
        mult = {'kb': 1, 'mb': 1024, 'gb': 1048576, 'tb': 1073741824}.get(
            (m.group(2) or '').lower(), None)
        return float(m.group(1)) * mult if mult else float(m.group(1))
    try:
        x, y = norm(a), norm(b)
        if isinstance(x, float) and isinstance(y, float) and max(x, y) >= 1024:
            # Memory: within a tenth is the same - what is free moves from one
            # look to the next, and a setting is not changed for that.
            return abs(x - y) <= 0.1 * max(x, y)
        return x == y
    except Exception:
        return str(a) == str(b)


def tune_connect(store, admin_user, admin_password):
    """The server, as an administrator when one is given, else as ourselves."""
    c = {k: CONFIG.get(k) for k in DB_KEYS}
    if admin_user:
        c['db_user'], c['db_password'] = admin_user, admin_password
        if c['db_engine'] == 'postgres':
            pass
    return db_open(c) if admin_user else store.db


def tune_last(store):
    try:
        return json_obj(store.get_meta('tune_last:' + node_name()))    # an object only (1.0.250)
    except ValueError:
        return None


def tune_pending(db):
    if db.engine != 'postgres':
        return []
    try:
        return [r['name'] for r in db.rows('SELECT name FROM pg_settings WHERE pending_restart')]
    except Exception:                                   # noqa: BLE001
        return []


def tune_plan_for(store, typed, probe=True):
    db = store.db
    if db.engine == 'sqlite':
        raise ValueError('the file on this machine has no server to tune: this program sets '
                         'it up itself')
    c = {k: CONFIG.get(k) for k in DB_KEYS}
    typed = typed or {}
    m = tune_machine(c, typed)
    commit_ms = tune_commit_ms(db) if probe else None
    disk, why = tune_disk_guess(m, commit_ms)
    if typed.get('disk') in ('ssd', 'hdd') and typed['disk'] != disk:
        disk, why = typed['disk'], 'chosen'
    m['disk'], m['why'], m['commit_ms'] = disk, why, commit_ms
    out = {'engine': db.engine, 'words': ENGINE_WORDS.get(db.engine), 'where': db.where(),
           'version': str(db.version() or '').split(' on ')[0].split(',')[0],
           'size': int(db.size() or 0), 'machine': m, 'facts': m,
           'restart': tune_restart_ready(store), 'last': tune_last(store), 'rows': [],
           'items': []}
    try:
        if db.engine == 'postgres':
            out['connections'] = int(db.value('SHOW max_connections') or 0)
        else:
            r = db.row("SHOW GLOBAL VARIABLES LIKE 'max_connections'")
            out['connections'] = int(list(r.values())[1]) if r else 0
    except Exception:                                   # noqa: BLE001
        pass
    if not m.get('ram_gb') or not m.get('cpus'):
        out['need_facts'] = True
        return out
    plan = tune_plan(db.engine, m)
    now = tune_current(db, plan.keys())
    if db.engine == 'postgres':
        plan = tune_keep_workers(db, plan, now)
    pending = set(tune_pending(db))
    last = out['last'] or {}
    mine = last.get('engine') == db.engine and not last.get('undone') \
        and last.get('where') == db.where()
    put = odict(last.get('set')) if mine else {}
    rows = []
    for n, (v, why_, rs) in plan.items():
        same = tune_same(db.engine, now.get(n, ''), v)
        row = {'name': n, 'now': now.get(n, ''), 'want': v, 'why': why_, 'restart': rs,
               'takes': 'at the next start' if rs else 'at once', 'same': same,
               'change': not same, 'pending': n in pending}
        if n in pending and n in put and tune_same(db.engine, put[n], v):
            row.update(change=False, waiting=True)
        rows.append(row)
    if db.engine == 'postgres':
        tune_wal_follows(db, rows)
    out['rows'] = out['items'] = rows
    if db.engine == 'mariadb':
        out['snippet'] = out['cnf'] = (
            '# Written by otp %s for this machine, as zz-otp-tuning.cnf in /etc/my.cnf.d/\n'
            '# (or /etc/mysql/mariadb.conf.d/) so that the settings outlast a restart.\n'
            '[mariadb]\n' % __version__) + ''.join('%s = %s\n' % (r['name'], r['want'])
                                                    for r in rows)
    return out


def tune_wal_auto(shared):
    """What PostgreSQL makes of wal_buffers = -1 for this shared_buffers: a 32nd, 64kB to 16MB."""
    m = re.match(r'^(\d+(?:\.\d+)?)\s*(kB|MB|GB|TB)\Z', str(shared).strip(), re.I)
    if not m:
        return ''
    kb = float(m.group(1)) * {'kb': 1, 'mb': 1024, 'gb': 1048576, 'tb': 1073741824}[m.group(2).lower()]
    return '%dkB' % int(min(max(kb / 32, 64), 16384))


def tune_wal_follows(db, rows):
    """wal_buffers written with a changed shared_buffers when PostgreSQL works it out itself (1.0.378):
    else the restart for shared_buffers changed wal_buffers too, and a second run was needed."""
    by = {r['name']: r for r in rows}
    sb, wb = by.get('shared_buffers'), by.get('wal_buffers')
    if not sb or not wb or wb.get('change') or wb.get('waiting'):
        return
    if not (sb.get('change') or sb.get('waiting')):
        return
    try:
        src = str(db.value("SELECT source FROM pg_settings WHERE name = 'wal_buffers'") or '')
    except Exception:                                   # noqa: BLE001
        return
    if src == 'configuration file':
        return                                          # set by hand or by us: it stays
    after = tune_wal_auto(sb.get('want'))
    if after and not tune_same('postgres', after, wb.get('want')):
        wb.update(change=True, same=False, follows='shared_buffers')


def tune_apply(store, typed, admin_user, admin_password, by):
    plan = tune_plan_for(store, typed, probe=False)
    if plan.get('need_facts'):
        raise ValueError('say what the machine has first: its memory and its processors')
    db = tune_connect(store, admin_user, admin_password)
    done, later, failed = [], [], []
    before = (json_obj(store.get_meta('tune_before:' + node_name())) or {})
    try:
        for r in plan['rows']:
            if not r['change']:
                continue
            try:
                # What it was kept once it is changed (1.0.211): kept first, one that
                # failed was put back on Undo, and one a later change made was not.
                if plan['engine'] == 'postgres':
                    db.run("ALTER SYSTEM SET %s = '%s'" % (r['name'], r['want'].replace("'", '')))
                    before.setdefault(r['name'], r['now'])
                    (later if r['restart'] else done).append(r['name'])
                else:
                    if r['restart']:
                        later.append(r['name'])
                        continue
                    db.run('SET GLOBAL %s = %s' % (r['name'], r['want'] if r['want'].isdigit()
                                                  else "'%s'" % r['want']))
                    before.setdefault(r['name'], r['now'])
                    done.append(r['name'])
            except Exception as e:
                failed.append('%s: %s' % (r['name'], str(e).split('\n')[0][:160]))
        if plan['engine'] == 'postgres' and (done or later):
            try:
                db.run('SELECT pg_reload_conf()')
            except Exception as e:                      # noqa: BLE001
                # Set, not read yet (1.0.211): written down all the same.
                failed.append('pg_reload_conf: %s' % str(e).split('\n')[0][:160])
    finally:
        if db is not store.db:
            db.close()
    store.set_meta('tune_before:' + node_name(), json.dumps(before))
    if done or later:
        store.set_meta('tune_last:' + node_name(), json.dumps({
            'engine': plan['engine'], 'where': store.db.where(), 'at': time.time(), 'by': by,
            'set': {r['name']: r['want'] for r in plan['rows'] if r['name'] in done + later},
            'undone': 0}))
    store.add_event('settings', 'the database server was tuned for its machine by %s: %s'
                    % (by, ', '.join(done + later) or 'nothing'), 'warn', who=by)
    plan2 = tune_plan_for(store, typed, probe=False)
    plan2.update({'done': done, 'later': later, 'failed': failed})
    return plan2


TUNE_RESTART_MARK = CONFIG_FILE.parent / 'may-restart-database'


def tune_restart_unit():
    """The postgresql service on this machine, as systemd knows it, or ''."""
    try:
        said = subprocess.run(['systemctl', 'list-units', '--type=service', '--all', '--plain',
                               '--no-legend', '--no-pager', 'postgresql*'],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ''
    found = []
    for line in said.stdout.splitlines():
        f = line.split()
        if len(f) >= 3 and f[2] == 'active' and \
                re.match(r'^postgresql(-\d+)?(@[\w.-]+)?\.service\Z', f[0]):
            found.append(f[0])
    return found[0] if len(found) == 1 else ''


def tune_restart_ready(store):
    db = store.db
    if db.engine != 'postgres':
        return {'may': False, 'unit': ''}
    if db_agent_here():
        return {'may': True, 'unit': 'otp-db-agent', 'why': ''}       # through it (1.0.289)
    host = str(CONFIG.get('db_host') or '').lower()
    if host not in ('', 'localhost', '127.0.0.1', '::1', socket.gethostname().lower()):
        return {'may': False, 'unit': 'postgresql',
                'why': 'PostgreSQL runs on another machine, which this program cannot restart'}
    unit = tune_restart_unit()
    if not unit:
        return {'may': False, 'unit': 'postgresql',
                'why': 'no single running postgresql service was found on this machine'}
    if not TUNE_RESTART_MARK.exists():
        return {'may': False, 'unit': unit,
                'why': 'install.sh has not let this program restart it (run install.sh --upgrade '
                       'without --no-db-restart)'}
    return {'may': True, 'unit': unit, 'why': ''}


def tune_restart(store, by):
    """PostgreSQL on this machine started again, for the settings that take
    only at a start - through systemd, where install.sh let this account do
    that - and waited for."""
    db = store.db
    if db_agent_here() and db.engine == 'postgres' and not in_cluster(store):
        # On a server of its own: its agent starts it again and waits for it (1.0.289). In a
        # cluster the path below (the other node answering meanwhile) - its restart through
        # pg_restart_local, which asks the agent too.
        waiting = tune_pending(db)
        if not waiting:
            raise ValueError('nothing waits for a restart')
        said = db_agent_restart().get('said') or 'started again'
        store.add_event('settings', '%s restarted the database server through its agent for '
                        'the settings waiting for it: %s' % (by, ', '.join(waiting)), 'warn', who=by)
        left = tune_pending(db)
        return {'unit': 'otp-db-agent', 'waiting': waiting, 'still': left,
                'message': '%s%s' % (said, '; still waiting: ' + ', '.join(left) if left else
                                     ': every setting is in effect')}
    ready = tune_restart_ready(store)
    if db.engine != 'postgres' or not ready['unit']:
        raise ValueError('no database server is running as a service on this machine')
    unit = ready['unit']
    if not TUNE_RESTART_MARK.exists():
        raise ValueError('this program may not restart %s: run  systemctl restart %s  as root'
                         % (unit, unit))
    waiting = tune_pending(db)
    if not waiting:
        raise ValueError('nothing waits for a restart')
    # In a cluster (1.0.211): never the server both nodes use, never while the
    # other node does not answer, never both at once - and this node's RADIUS
    # steps aside meanwhile, as when a backup is put back.
    rest = False
    if in_cluster(store):
        if CONFIG.get('ha_mode') != 'replicated':
            raise ValueError('the nodes share this database server: restarted, both stop - '
                             'restart it at a quiet time as root:  systemctl restart %s' % unit)
        others = [n for n in ha_nodes(store) if not n.get('me')]
        if not any(n.get('alive') for n in others):
            raise ValueError('the other node is not answering: restarting PostgreSQL here would '
                             'leave nothing to sign people in - bring it back first')
        for n in others:
            other = json_obj(store.get_meta('db_restart:' + n['name'])) or {}
            if time.time() - fnum(other.get('at')) < 300 and not other.get('done'):
                raise ValueError('%s is restarting its PostgreSQL now - one at a time' % n['name'])
        store.set_meta('db_restart:' + node_name(), json.dumps({'at': time.time(), 'by': by}))
        rest = True
    try:
        if str(db.value('SHOW huge_pages')).lower() == 'on':
            raise ValueError('huge_pages is on, and a start needs enough of them for the new '
                             'shared_buffers: check vm.nr_hugepages, then run  systemctl '
                             'restart %s  as root' % unit)
    except ValueError:
        raise
    except Exception:                                   # noqa: BLE001
        pass
    if 'shared_buffers' in waiting:
        try:
            want = int(db.value("SELECT pg_size_bytes(setting) FROM pg_file_settings WHERE "
                                "name = 'shared_buffers' AND applied = false ORDER BY seqno "
                                "DESC LIMIT 1") or 0)
        except Exception:                               # noqa: BLE001
            want = 0
        try:
            want = want or 0
            running = int(db.value("SELECT setting::bigint * 8192 FROM pg_settings WHERE "
                                   "name = 'shared_buffers'") or 0)
            avail = tune_machine({}, {}).get('avail') or 0
        except Exception:                               # noqa: BLE001
            running = avail = 0
        if want and avail and want - running > avail - 512 * 1048576:
            raise ValueError('the machine has %d MB free now, too little for shared_buffers of '
                             '%d MB - restarted now, PostgreSQL might not start. Free some '
                             'memory, or put back as it was' % (avail // 1048576,
                                                                 want // 1048576))
    if rest:
        RESTORE_WHY[0] = 'its PostgreSQL is restarted'
        RESTORE_RUNNING.set()
    try:
        return _tune_restart_go(store, db, unit, waiting, by)
    finally:
        if rest:
            RESTORE_RUNNING.clear()
            try:
                store.set_meta('db_restart:' + node_name(), json.dumps({'at': time.time(),
                                                                        'done': True}))
            except Exception:                           # noqa: BLE001
                pass


def _tune_restart_go(store, db, unit, waiting, by):
    began = time.time()
    try:
        said = subprocess.run(['systemctl', '--no-ask-password', '--no-block', 'restart', unit],
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError('systemctl: %s' % str(e)[:160])
    if said.returncode != 0:
        raise ValueError('%s was not restarted: %s - run  systemctl restart %s  as root'
                         % (unit, (said.stderr or said.stdout).strip()[:160], unit))
    store.add_event('settings', '%s restarted %s for the settings waiting for it: %s'
                    % (by, unit, ', '.join(waiting)), 'warn', who=by)
    time.sleep(2)
    back = False
    while time.time() < began + 62:
        try:
            state = subprocess.run(['systemctl', 'is-failed', unit], capture_output=True,
                                   text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            state = ''
        if state == 'failed':
            raise ValueError('%s did not start again - see  journalctl -u %s ; if it does not '
                             'start: as root, take the shared_buffers line out of '
                             'postgresql.auto.conf and run  systemctl start %s'
                             % (unit, unit, unit))
        try:
            started = float(db.value('SELECT extract(epoch from pg_postmaster_start_time())'))
            if started >= began - 1:
                back = True
                break
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(1)
    if not back:
        raise ValueError('%s was asked to restart and has not answered yet - look again in a '
                         'minute' % unit)
    left = tune_pending(db)
    return {'unit': unit, 'waiting': waiting, 'still': left,
            'message': '%s started again%s' % (unit, '; still waiting: ' + ', '.join(left)
                                                if left else ': every setting is in effect')}


def tune_undo(store, admin_user, admin_password, by):
    before = (json_obj(store.get_meta('tune_before:' + node_name())) or {})
    if not before:
        raise ValueError('nothing was changed here, so there is nothing to put back')
    db = tune_connect(store, admin_user, admin_password)
    done, failed = [], []
    try:
        for n, v in before.items():
            try:
                if store.db.engine == 'postgres':
                    db.run('ALTER SYSTEM RESET %s' % n)
                else:
                    db.run('SET GLOBAL %s = %s' % (n, v if str(v).isdigit() else "'%s'" % v))
                done.append(n)
            except Exception as e:
                failed.append('%s: %s' % (n, str(e).split('\n')[0][:160]))
        if store.db.engine == 'postgres':
            db.run('SELECT pg_reload_conf()')
    finally:
        if db is not store.db:
            db.close()
    store.set_meta('tune_before:' + node_name(), '')
    last = tune_last(store) or {}
    if last:
        last.update(undone=time.time(), undone_by=by)
        store.set_meta('tune_last:' + node_name(), json.dumps(last))
    store.add_event('settings', 'the database server’s settings were put back by %s: %s'
                    % (by, ', '.join(done)), 'warn', who=by)
    return {'done': done, 'failed': failed}


# Where each secret is sent (1.0.207): a change of any of these, the secret kept as
# its dots, is refused - it would go to the new place unseen.
SECRET_GOES_TO = {
    'smtp_password': ('smtp_host', 'smtp_port', 'smtp_security', 'smtp_verify', 'smtp_user'),
    'proxy_password': ('proxy_url', 'proxy_user'),
    'sms_tel_password': ('sms_tel_host', 'sms_tel_https', 'sms_tel_verify', 'sms_tel_user'),
    'sms_token': ('sms_url', 'sms_mode'),
    'acme_dns_key': ('acme_dns_url', 'acme_dns_user'),
    'acme_dns_tsig_secret': ('acme_dns_server', 'acme_dns_tsig_name'),
}
