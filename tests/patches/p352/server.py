"""1.0.352 (server, PARTS): a report of the directory - the token owners' accounts as the directory has
them: gone from it, switched off, locked out, the password or the account expired or about to, the
tokens not used, the accounts not looked at - with its own addresses, schedule and contents."""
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


# ---- 1. the settings ---------------------------------------------------------------------------
edit('00_head.py', [
# defaults: off, as before
("""    'report_day': '1',
    'report_at': '07:30',
""",
 """    'report_day': '1',
    'report_at': '07:30',
    # --- the directory report (1.0.352): the token owners' accounts ----------
    'dirrep': 0,
    'dirrep_to': '',
    'dirrep_every': 'weekly',
    'dirrep_day': '1',
    'dirrep_at': '07:45',
    'dirrep_missing': 1,
    'dirrep_disabled': 1,
    'dirrep_locked': 1,
    'dirrep_pw_expired': 1,
    'dirrep_expired': 1,
    'dirrep_pw_soon': 14,
    'dirrep_acct_soon': 14,
    'dirrep_idle': 90,
    'dirrep_unchecked': 1,
    'dirrep_quiet': 0,
"""),
# what each may be
("""    'report_day': ('1', '2', '3', '4', '5', '6', '7'),
""",
 """    'report_day': ('1', '2', '3', '4', '5', '6', '7'),
    'dirrep': (0, 1), 'dirrep_every': ('daily', 'weekly', 'monthly'),
    'dirrep_day': ('1', '2', '3', '4', '5', '6', '7'),
    'dirrep_missing': (0, 1), 'dirrep_disabled': (0, 1), 'dirrep_locked': (0, 1),
    'dirrep_pw_expired': (0, 1), 'dirrep_expired': (0, 1), 'dirrep_pw_soon': (0, 90),
    'dirrep_acct_soon': (0, 90), 'dirrep_idle': (0, 3650), 'dirrep_unchecked': (0, 1),
    'dirrep_quiet': (0, 1),
"""),
# the words of the choices
("""    'report_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday',
                   '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
""",
 """    'report_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday',
                   '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
    'dirrep_every': {'daily': 'every day', 'weekly': 'every week, on the day below',
                     'monthly': 'on the first of every month'},
    'dirrep_day': {'1': 'Monday', '2': 'Tuesday', '3': 'Wednesday', '4': 'Thursday',
                   '5': 'Friday', '6': 'Saturday', '7': 'Sunday'},
"""),
# the labels
("""    'report_at': 'At',
    'backup_at': 'At',
""",
 """    'report_at': 'At',
    'dirrep': 'A directory report by mail',
    'dirrep_to': 'Send it to',
    'dirrep_every': 'How often',
    'dirrep_day': 'On the day',
    'dirrep_at': 'At',
    'dirrep_missing': 'Gone from the directory',
    'dirrep_disabled': 'Account switched off',
    'dirrep_locked': 'Locked out',
    'dirrep_pw_expired': 'Password expired',
    'dirrep_expired': 'Account expired',
    'dirrep_pw_soon': 'Password expiring within (days)',
    'dirrep_acct_soon': 'Account expiring within (days)',
    'dirrep_idle': 'Tokens not used for (days)',
    'dirrep_unchecked': 'Accounts not looked at',
    'dirrep_quiet': 'Not sent when all is well',
    'backup_at': 'At',
"""),
# the help
("""    'report_lang': 'Czech or English, for the report. Empty: the language of the alerts.',
""",
 """    'report_lang': 'Czech or English, for the report. Empty: the language of the alerts.',
    'dirrep': 'A report by mail of the accounts in the directory (Active Directory, LDAP) that own a '
              'token and are not as they should be: gone from the directory while the token is '
              'still here, switched off, locked out, the password or the account expired or about '
              'to, the tokens not used for long, the accounts that could not be looked at. As '
              'they are at the time it is made - from what the background look at the accounts '
              'found (Tokens, every few hours as set there). Its own addresses, schedule and '
              'contents below. One node of a cluster sends it.',
    'dirrep_to': 'Addresses, separated by commas - the people who look after the accounts. Empty: '
                 'the ones the report goes to, else the alerts\\u2019.',
    'dirrep_every': 'A day, a week or a month - each one says how the accounts are then, and marks '
                    'what is new since the one before.',
    'dirrep_day': 'The day a weekly directory report goes.',
    'dirrep_at': 'When, as <code>HH:MM</code> on this machine\\u2019s clock.',
    'dirrep_missing': 'The account is no longer in the directory - deleted or renamed - but its '
                      'token is still here.',
    'dirrep_disabled': 'The account is switched off in the directory.',
    'dirrep_locked': 'The directory has locked the account out (too many wrong passwords).',
    'dirrep_pw_expired': 'The account\\u2019s password has expired - a sign-in with it fails until '
                         'it is changed.',
    'dirrep_expired': 'The account itself has expired (accountExpires).',
    'dirrep_pw_soon': 'The password expires within so many days (Active Directory\\u2019s '
                      'msDS-UserPasswordExpiryTimeComputed). 0: not in the report.',
    'dirrep_acct_soon': 'The account expires within so many days. 0: not in the report.',
    'dirrep_idle': 'Tokens not used to sign in for so many days, or never since they were made - '
                   'whether or not their realm has a directory. 0: not in the report.',
    'dirrep_unchecked': 'Tokens of a realm with a directory whose owner could not be looked at, or '
                        'not lately - a directory that did not answer, or the look switched off.',
    'dirrep_quiet': 'On: when none of the above holds an account, the report is not sent. Off: it '
                    'goes all the same and says all is well.',
"""),
# shown on the pane, in this order
("""'report', 'report_to', 'report_lang', 'report_every', 'report_day', 'report_at'],""",
 """'report', 'report_to', 'report_lang', 'report_every', 'report_day', 'report_at',
               'dirrep', 'dirrep_to', 'dirrep_every', 'dirrep_day', 'dirrep_at', 'dirrep_missing',
               'dirrep_disabled', 'dirrep_locked', 'dirrep_pw_expired', 'dirrep_expired',
               'dirrep_pw_soon', 'dirrep_acct_soon', 'dirrep_idle', 'dirrep_unchecked',
               'dirrep_quiet'],"""),
# shown when
("""    'alerts_lang': ['alerts', '1'], 'report_lang': ['report', '1'],
""",
 """    'alerts_lang': ['alerts', '1'], 'report_lang': ['report', '1'],
    'dirrep_to': ['dirrep', '1'], 'dirrep_every': ['dirrep', '1'], 'dirrep_at': ['dirrep', '1'],
    'dirrep_day': ['dirrep_every', 'weekly'], 'dirrep_missing': ['dirrep', '1'],
    'dirrep_disabled': ['dirrep', '1'], 'dirrep_locked': ['dirrep', '1'],
    'dirrep_pw_expired': ['dirrep', '1'], 'dirrep_expired': ['dirrep', '1'],
    'dirrep_pw_soon': ['dirrep', '1'], 'dirrep_acct_soon': ['dirrep', '1'],
    'dirrep_idle': ['dirrep', '1'], 'dirrep_unchecked': ['dirrep', '1'],
    'dirrep_quiet': ['dirrep', '1'],
"""),
# checked
("""    if key in ('alerts_to', 'report_to'):""",
 """    if key in ('alerts_to', 'report_to', 'dirrep_to'):"""),
("""    if key in ('backup_at', 'rbackup_at', 'report_at', 'osup_check_at', 'osup_auto_at',
               'power_auto_at') and \\""",
 """    if key in ('backup_at', 'rbackup_at', 'report_at', 'osup_check_at', 'osup_auto_at',
               'power_auto_at', 'dirrep_at') and \\"""),
("""    'db_user', 'ha_address', 'ha_peer', 'alerts_url', 'backup_at', 'rbackup_at', 'report_at',
""",
 """    'db_user', 'ha_address', 'ha_peer', 'alerts_url', 'backup_at', 'rbackup_at', 'report_at',
    'dirrep_at', 'dirrep_to',
"""),
])

# ---- 2. the account's password expiry read too, and kept with its flags --------------------------
edit('60_engine.py', [
("""              'objectClass', 'msDS-User-Account-Control-Computed', 'objectSid', 'primaryGroupID')
""",
 """              'objectClass', 'msDS-User-Account-Control-Computed', 'objectSid', 'primaryGroupID',
              # When the password expires (1.0.352), as AD works it out from the domain's or the
              # account's policy: for the directory report. Other directories leave it out.
              'msDS-UserPasswordExpiryTimeComputed')
"""),
("""                     'pw_set': ad_time(first('pwdLastSet')),
""",
 """                     'pw_set': ad_time(first('pwdLastSet')),
                     'pw_expires': ad_time(first('msDS-UserPasswordExpiryTimeComputed')),
"""),
("""    return {'f': [f for f in str(e.get('f') or '').split() if f in DIR_FLAGS],
            'at': float(e.get('at') or 0), 'since': float(e.get('since') or e.get('at') or 0)}
""",
 """    return {'f': [f for f in str(e.get('f') or '').split() if f in DIR_FLAGS],
            'at': float(e.get('at') or 0), 'since': float(e.get('since') or e.get('at') or 0),
            # When the password and the account expire (1.0.352): 0 never, or not known.
            'pwx': fnum(e.get('pwx')), 'ax': fnum(e.get('ax'))}
"""),
])

edit('60_engine.py', [
("""    if entry.get('pw_expired'):
        out.append('pw_expired')
""",
 """    # Or by when it expires (1.0.352): the computed bit is not set by every directory or proxy.
    if entry.get('pw_expired') or (entry.get('pw_expires') and entry['pw_expires'] < now):
        out.append('pw_expired')
"""),
])

edit('80_daemon.py', [
("""                self.store.set_meta(DIR_STATE + name, json.dumps(
                    {'f': ' '.join(flags), 'at': int(now),
                     'since': int(was['since']) if was and was['f'] == flags and was.get('since')
                     else int(now)}))
""",
 """                row = {'f': ' '.join(flags), 'at': int(now),
                       'since': int(was['since']) if was and was['f'] == flags and was.get('since')
                       else int(now)}
                # When the password and the account expire (1.0.352): for the directory report.
                for k, v in (('pwx', (entry or {}).get('pw_expires')),
                             ('ax', (entry or {}).get('expires'))):
                    if v:
                        row[k] = int(v)
                self.store.set_meta(DIR_STATE + name, json.dumps(row))
"""),
])

# ---- 3. the report: made, sent on its schedule, by hand, looked at ------------------------------
edit('88z_alerts.py', [
("""def _alerts_to(key='alerts_to'):
    raw = str(CONFIG.get(key) or '')
    if key == 'report_to' and not raw.strip():
        raw = str(CONFIG.get('alerts_to') or '')
""",
 """def _alerts_to(key='alerts_to'):
    raw = str(CONFIG.get(key) or '')
    # The directory report (1.0.352): its own, else the report's, else the alerts'.
    if key == 'dirrep_to' and not raw.strip():
        raw = str(CONFIG.get('report_to') or '')
    if key in ('report_to', 'dirrep_to') and not raw.strip():
        raw = str(CONFIG.get('alerts_to') or '')
"""),
("""def report_period(now=None):
    \"\"\"(since, until, id) of the last period that has ended, as report_every says.\"\"\"
    now = datetime.fromtimestamp(now or time.time())
    every = CONFIG.get('report_every') or 'weekly'
""",
 """def report_period(now=None, key='report'):
    \"\"\"(since, until, id) of the last period that has ended, as report_every says - or
    dirrep_every, for the directory report (1.0.352).\"\"\"
    now = datetime.fromtimestamp(now or time.time())
    every = CONFIG.get(key + '_every') or 'weekly'
"""),
("""def report_due(now=None):
    n = datetime.fromtimestamp(now or time.time())
    try:
        hh, mm = (int(x) for x in str(CONFIG.get('report_at') or '07:30').split(':', 1))
    except ValueError:
        hh, mm = 7, 30
    every = CONFIG.get('report_every') or 'weekly'
""",
 """def report_due(now=None, key='report'):
    n = datetime.fromtimestamp(now or time.time())
    try:
        hh, mm = (int(x) for x in str(CONFIG.get(key + '_at') or '07:30').split(':', 1))
    except ValueError:
        hh, mm = 7, 30
    every = CONFIG.get(key + '_every') or 'weekly'
"""),
("""    if every == 'weekly':
        day = int(CONFIG.get('report_day') or 1)
""",
 """    if every == 'weekly':
        try:
            day = int(CONFIG.get(key + '_day') or 1)
        except (TypeError, ValueError):
            day = 1
"""),
("""def report_send(store, since=None, until=None, to=None, by='', reader=None):""",
 """# -- the directory report (1.0.352) ---------------------------------------------------------------
# The token owners' accounts as the directory has them, from what the look in the background found
# (dirstate:<name> in meta - one database, so the same on both nodes of a cluster). Never the
# directory asked while it is made: a report of 5000 accounts would ask it 5000 times.
DIRREP_ORDER = ('missing', 'disabled', 'locked', 'pw_expired', 'expired', 'pw_soon', 'acct_soon',
                'idle', 'unchecked')
DIRREP_MOST = 300               # rows a part shows; the rest counted


def dirrep_wants(k):
    \"\"\"Whether a part is in the report, as its setting says.\"\"\"
    if k in ('pw_soon', 'acct_soon', 'idle'):
        try:
            return int(CONFIG.get('dirrep_' + k) or 0) > 0
        except (TypeError, ValueError):
            return False
    return bool(CONFIG.get('dirrep_' + k))


def dirrep_data(store, now=None):
    \"\"\"({part: [rows]}, counts) - every token, its owner's account as last seen.\"\"\"
    now = now or time.time()
    db = store.db
    states = {}
    for r in db.rows('SELECT k, v FROM meta WHERE k LIKE ?', (DIR_STATE + '%',)):
        st = dir_state_read(r['v'])
        if st is not None:
            states[r['k'][len(DIR_STATE):]] = st
    dirs = {str(r.get('name') or '').lower() for r in db.rows('SELECT name FROM directories')}
    try:
        every = max(0, min(168, int(CONFIG.get('dir_check_hours', 4)))) * 3600
    except (TypeError, ValueError):
        every = 4 * 3600

    def days(k):
        try:
            return max(0, int(CONFIG.get('dirrep_' + k) or 0))
        except (TypeError, ValueError):
            return 0
    pw_soon, acct_soon, idle = days('pw_soon'), days('acct_soon'), days('idle')
    out = {k: [] for k in DIRREP_ORDER}
    c = {'tokens': 0, 'with_dir': 0, 'no_dir': 0, 'well': 0, 'wrong': 0, 'last': 0.0,
         'first': 0.0, 'every': every}
    for t in db.rows('SELECT name, display, state, created, last_used FROM tokens ORDER BY name '
                     'LIMIT 50000'):
        c['tokens'] += 1
        name = str(t.get('name') or '')
        realm = store.realm_for(name)
        row = {'name': name, 'display': str(t.get('display') or ''),
               'realm': str((realm or {}).get('name') or ''), 'state': str(t.get('state') or ''),
               'last_used': fnum(t.get('last_used')), 'created': fnum(t.get('created'))}
        if idle and (row['last_used'] or row['created'] or now) < now - idle * 86400:
            out['idle'].append(row)
        d = str((realm or {}).get('directory') or '').lower()
        if not d or d not in dirs:
            c['no_dir'] += 1
            continue
        c['with_dir'] += 1
        st = states.get(name)
        if st is None:
            out['unchecked'].append(dict(row, at=0))
            continue
        c['last'] = max(c['last'], st['at'])
        c['first'] = min(c['first'] or st['at'], st['at'])
        if not every or now - st['at'] > 2 * every + 3600:
            out['unchecked'].append(dict(row, at=st['at']))
        row = dict(row, since=st['since'], at=st['at'], pwx=st.get('pwx') or 0,
                   ax=st.get('ax') or 0)
        for f in st['f']:
            out[f].append(row)
        c['wrong' if st['f'] else 'well'] += 1
        if pw_soon and row['pwx'] and now < row['pwx'] <= now + pw_soon * 86400 and \\
                not {'missing', 'pw_expired'} & set(st['f']):
            out['pw_soon'].append(row)
        if acct_soon and row['ax'] and now < row['ax'] <= now + acct_soon * 86400 and \\
                not {'missing', 'expired'} & set(st['f']):
            out['acct_soon'].append(row)
    out['pw_soon'].sort(key=lambda r: r['pwx'])
    out['acct_soon'].sort(key=lambda r: r['ax'])
    return out, c


def _dirrep_words(lang, k):
    \"\"\"(title, what it means and what to do, level) of a part.\"\"\"
    return {
        'missing': (_al(lang, 'Zmizeli z adresáře – token pořád existuje',
                        'Gone from the directory - the token is still here'),
                    _al(lang, 'Účet v adresáři už není (smazaný nebo přejmenovaný), ale jeho token '
                              'zůstal. Token odeberte, nebo opravte jméno.',
                        'The account is no longer in the directory (deleted or renamed), but its '
                        'token is still here. Take the token away, or put the name right.'), 'bad'),
        'disabled': (_al(lang, 'Účet vypnutý', 'Account switched off'),
                     _al(lang, 'Účet je v adresáři vypnutý. Pokud člověk odešel, odeberte i token.',
                         'The account is switched off in the directory. Where the person has '
                         'left, take the token away too.'), 'warn'),
        'locked': (_al(lang, 'Zamčený v adresáři', 'Locked out in the directory'),
                   _al(lang, 'Adresář účet zamkl po špatných heslech. Odemkne se sám, nebo ho '
                             'odemkne správce adresáře.',
                       'The directory locked the account out after wrong passwords. It unlocks by '
                       'itself, or the directory\\'s administrator unlocks it.'), 'warn'),
        'pw_expired': (_al(lang, 'Heslo vypršelo', 'Password expired'),
                       _al(lang, 'Přihlášení s heslem selže, dokud si ho člověk nezmění.',
                           'A sign-in with the password fails until it is changed.'), 'warn'),
        'expired': (_al(lang, 'Účet vypršel', 'Account expired'),
                    _al(lang, 'Platnost účtu v adresáři skončila (accountExpires).',
                        'The account itself has expired in the directory (accountExpires).'),
                    'bad'),
        'pw_soon': (_al(lang, 'Heslo brzy vyprší', 'Password expires soon'),
                    _al(lang, 'Do %d dní. Ať si ho člověk změní včas.',
                        'Within %d days. Worth changing in time.')
                    % int(CONFIG.get('dirrep_pw_soon') or 0), 'info'),
        'acct_soon': (_al(lang, 'Účet brzy vyprší', 'Account expires soon'),
                      _al(lang, 'Do %d dní. Prodlužte ho, nebo token odeberte.',
                          'Within %d days. Extend it, or take the token away.')
                      % int(CONFIG.get('dirrep_acct_soon') or 0), 'info'),
        'idle': (_al(lang, 'Nepoužité tokeny', 'Tokens not used'),
                 _al(lang, 'Nepoužité k přihlášení %d dní nebo vůbec od vytvoření. Potřebuje je '
                           'ještě někdo?',
                     'Not used to sign in for %d days, or never since they were made. Does anybody '
                     'still need them?') % int(CONFIG.get('dirrep_idle') or 0), 'info'),
        'unchecked': (_al(lang, 'Neověřené účty', 'Accounts not looked at'),
                      _al(lang, 'Realm má adresář, ale účet se nepodařilo ověřit, nebo dlouho ne '
                                '(adresář neodpověděl, nebo je ověřování vypnuté).',
                          'The realm has a directory, but the account could not be looked at, or '
                          'not lately (the directory did not answer, or the look is switched '
                          'off).'), 'warn'),
    }[k]


def _dirrep_tok(lang, state):
    return {'active': _al(lang, 'zapnutý', 'on'), 'disabled': _al(lang, 'vypnutý', 'off'),
            'pending': _al(lang, 'nezaregistrovaný', 'not enrolled')}.get(state, state or '–')


def dirrep_build(store, lang='cs', now=None):
    \"\"\"The directory report as a mail: (subject, html, text, how many accounts it names).\"\"\"
    now = now or time.time()
    site = str(CONFIG.get('site_name') or socket.gethostname())
    data, c = dirrep_data(store, now)
    every = CONFIG.get('dirrep_every') or 'weekly'
    span = {'daily': 86400, 'weekly': 7 * 86400}.get(every, 31 * 86400)
    parts = [k for k in DIRREP_ORDER if dirrep_wants(k)]
    named = set()
    for k in parts:
        named.update(r['name'] for r in data[k])
    new = set(r['name'] for k in parts if k in DIR_FLAGS for r in data[k]
              if r.get('since') and r['since'] >= now - span)
    kind_w = {'daily': _al(lang, 'Denní', 'Daily'), 'weekly': _al(lang, 'Týdenní', 'Weekly'),
              'monthly': _al(lang, 'Měsíční', 'Monthly')}.get(every, '')
    title = _al(lang, 'Účty v adresáři', 'Accounts in the directory')
    day = time.strftime('%d.%m.%Y', time.localtime(now))
    body = ['<p style="margin:0 0 12px;font-size:14px;color:#374151">%s <b>%s</b> · %s</p>' % (
        _h(_al(lang, 'Stav k', 'As of')), _h(_al_when(now)), _h(_al(
            lang, 'vlastníci tokenů, jak je adresář má', 'the token owners, as the directory has them')))]
    body.append(_rep_tiles([
        (_al(lang, 'tokenů', 'tokens'), str(c['tokens']), 'info'),
        (_al(lang, 's účtem v adresáři', 'with an account in a directory'), str(c['with_dir']), 'info'),
        (_al(lang, 'v pořádku', 'all well'), str(c['well']), 'good'),
        (_al(lang, 'v reportu', 'in the report'), str(len(named)), 'bad' if named else 'good'),
        (_al(lang, 'nově', 'new'), str(len(new)), 'warn' if new else 'good')]))
    if not c['every']:
        body.append(_al_card('warn', _al(lang, 'Ověřování účtů je vypnuté', 'The look at the accounts is off'), [
            _h(_al(lang, 'Nastavení → Tokeny: samočinné ověřování účtů vlastníků v adresáři je vypnuté – '
                         'report vychází z posledního ověření (Ověřit teď v Tokenech).',
                   'Settings → Tokens: looking at the owners\\' accounts by itself is off - the report '
                   'says what the last look found (Look now on the Tokens page).'))]))
    if not parts:
        body.append('<p style="margin:0 0 6px;font-size:13.5px;color:#374151">%s</p>' % _h(_al(
            lang, 'V nastavení reportu není zapnutá žádná část.', 'No part of the report is switched on in its settings.')))
    if parts and not named:
        body.append(_al_card('good', _al(lang, 'Vše v pořádku', 'All is well'), [_h(_al(
            lang, 'Žádný účet s tokenem nemá nic z toho, co report hlídá.',
            'No account with a token has any of what the report looks for.'))]))
    text = ['%s - %s' % (title, site), _al_when(now), '',
            _al(lang, 'Tokenů %d, s účtem v adresáři %d, v pořádku %d, v reportu %d, nově %d.',
                'Tokens %d, with a directory account %d, all well %d, in the report %d, new %d.')
            % (c['tokens'], c['with_dir'], c['well'], len(named), len(new)), '']
    hu, hn, hr = _al(lang, 'Uživatel', 'User'), _al(lang, 'Jméno', 'Name'), _al(lang, 'Realm', 'Realm')
    for k in parts:
        rows = data[k]
        head, words, level = _dirrep_words(lang, k)
        body.append(_al_h('%s · %d' % (head, len(rows))))
        body.append('<p style="margin:0 0 6px;font-size:12.5px;color:#6b7280">%s</p>' % _h(words))
        shown = rows[:DIRREP_MOST]

        def who(r):
            out = _h(r['name'])
            if r['name'] in new and k in DIR_FLAGS:
                out += (' <span style="font-size:10.5px;font-weight:700;color:%s;background:%s;'
                        'border-radius:4px;padding:1px 5px">%s</span>'
                        % (AL_COLORS['warn'][2], AL_COLORS['warn'][1], _h(_al(lang, 'NOVĚ', 'NEW'))))
            return out
        if k in DIR_FLAGS:
            table = _rep_table([hu, hn, hr, _al(lang, 'Od', 'Since'), _al(lang, 'Token', 'Token'),
                                _al(lang, 'Naposledy použit', 'Last used')],
                               [[who(r), _h(r['display']), _h(r['realm']), _h(_al_when(r.get('since'))),
                                 _h(_dirrep_tok(lang, r['state'])),
                                 _h(_al_when(r['last_used']) if r['last_used'] else _al(lang, 'nikdy', 'never'))]
                                for r in shown])
        elif k in ('pw_soon', 'acct_soon'):
            at = 'pwx' if k == 'pw_soon' else 'ax'
            table = _rep_table([hu, hn, hr, _al(lang, 'Vyprší', 'Expires'), '#' + _al(lang, 'Dní', 'Days')],
                               [[who(r), _h(r['display']), _h(r['realm']), _h(_al_when(r[at])),
                                 str(max(0, int((r[at] - now) // 86400)))] for r in shown])
        elif k == 'idle':
            table = _rep_table([hu, hn, hr, _al(lang, 'Naposledy použit', 'Last used'),
                                _al(lang, 'Vytvořen', 'Made'), _al(lang, 'Token', 'Token')],
                               [[who(r), _h(r['display']), _h(r['realm']),
                                 _h(_al_when(r['last_used']) if r['last_used'] else _al(lang, 'nikdy', 'never')),
                                 _h(_al_when(r['created'])), _h(_dirrep_tok(lang, r['state']))] for r in shown])
        else:
            table = _rep_table([hu, hn, hr, _al(lang, 'Naposledy ověřen', 'Last looked at')],
                               [[who(r), _h(r['display']), _h(r['realm']),
                                 _h(_al_when(r['at']) if r.get('at') else _al(lang, 'nikdy', 'never'))]
                                for r in shown])
        body.append(table)
        if len(rows) > len(shown):
            body.append('<p style="margin:0 0 6px;font-size:12.5px;color:#6b7280">%s</p>' % _h(_al(
                lang, '… a dalších %d - celý seznam v Tokenech (předvolené filtry).',
                '... and %d more - the whole list in Tokens (the ready-made filters).') % (len(rows) - len(shown))))
        text.append('%s (%d):' % (head, len(rows)))
        text += ['- %s%s%s' % (r['name'], (' (%s)' % r['display']) if r['display'] else '',
                               ' *' if r['name'] in new and k in DIR_FLAGS else '') for r in shown] or ['-']
        text.append('')
    seen = (_al(lang, 'Účty naposledy ověřeny %s (nejstarší %s); tokenů bez adresáře %d.',
                'The accounts last looked at %s (the oldest %s); tokens with no directory %d.')
            % (_al_when(c['last']), _al_when(c['first']), c['no_dir']))
    body.append('<p style="margin:12px 0 0;font-size:12.5px;color:#6b7280">%s <a href="%s" '
                'style="color:#1d4ed8;text-decoration:none">%s</a></p>' % (
                    _h(seen), _h(alerts_link().rstrip('/') + '/#tokens'),
                    _h(_al(lang, 'Otevřít tokeny →', 'Open the tokens →'))))
    text.append(seen)
    foot = _h(_al(lang, 'Poslal %s z %s, %s. Nastavení → Upozornění a reporty → Report adresáře.',
                  'Sent by %s from %s, %s. Settings → Alerts and reports → A directory report.')
              % (node_name(), site, _al_when(now)))
    page = _al_page(lang, '%s · %s' % (kind_w, title) if kind_w else title, 'otp · ' + site,
                    AL_COLORS['bad' if named else 'good'][2], ''.join(body), foot, width=0)
    subject = _al(lang, '[otp] %s: %d v reportu, %d nově - %s - %s',
                  '[otp] %s: %d in the report, %d new - %s - %s') % (title, len(named), len(new), day, site)
    return subject, page, '\\n'.join(text), len(named)


def dirrep_send(store, to=None, by='', reader=None, scheduled=False):
    \"\"\"The directory report by mail. Scheduled, with nothing in it and "not sent when all is
    well" on: not sent ({'skipped': True}).\"\"\"
    lang = report_lang()
    to = to or _alerts_to('dirrep_to')
    if not to:
        raise ValueError('no address to send the directory report to - Send it to, or the '
                         'report\\'s or the alerts\\' addresses')
    subject, page, text, named = dirrep_build(reader or store, lang)
    if scheduled and not named and CONFIG.get('dirrep_quiet'):
        return {'ok': True, 'skipped': True, 'to': to}
    try:
        msg = _al_msg(subject, page, text, to)
    except MailError as e:
        raise ValueError(str(e))
    entry = alert_send(store, msg, to, 'dirreport', [])
    if by:
        store.add_event('settings', '%s sent the directory report to %s%s' % (
            by, ', '.join(to), '' if entry['ok'] else ' - it did not go: %s' % entry.get('said')),
            'info', who=by)
    return entry


def report_send(store, since=None, until=None, to=None, by='', reader=None):"""),
# on its schedule, by the node that sends the alerts
("""                        log_sparing('report-fail', 'the report did not go: %s' % e, 'warn',
                                    every=3600)
        except Exception as e:                          # noqa: BLE001
            log_sparing('alerts', 'the alerts: %s' % e, 'warn', every=900)
""",
 """                        log_sparing('report-fail', 'the report did not go: %s' % e, 'warn',
                                    every=3600)
            # The directory report (1.0.352): as the report - once a period, claimed by one node,
            # given back when it did not go, tried again in 30 min.
            if CONFIG.get('dirrep') and report_due(key='dirrep') and \\
                    time.monotonic() - float(ALERT_WORK.get('dirrep_fail') or -1e9) > 1800:
                _s, _u, pid = report_period(key='dirrep')
                was_sent = store.get_meta('dirrep:sent')
                if was_sent != pid and claim_once(store, 'dirrep:sent', pid):
                    try:
                        entry = dirrep_send(store, reader=daemon.reader(), scheduled=True)
                        if not entry.get('ok') and entry.get('queued') != 'waiting':
                            raise ValueError(entry.get('said') or 'not sent')
                    except Exception as e:      # noqa: BLE001
                        ALERT_WORK['dirrep_fail'] = time.monotonic()
                        try:
                            if store.get_meta('dirrep:sent') == pid:
                                store.set_meta('dirrep:sent', was_sent or '')
                        except Exception:       # noqa: BLE001
                            pass
                        log_sparing('dirrep-fail', 'the directory report did not go: %s' % e,
                                    'warn', every=3600)
        except Exception as e:                          # noqa: BLE001
            log_sparing('alerts', 'the alerts: %s' % e, 'warn', every=900)
"""),
("""            'to': _alerts_to(), 'report_to': _alerts_to('report_to'),
""",
 """            'to': _alerts_to(), 'report_to': _alerts_to('report_to'),
            'dirrep_to': _alerts_to('dirrep_to'),
            'dirrep': {'on': bool(CONFIG.get('dirrep')), 'every': CONFIG.get('dirrep_every') or 'weekly',
                       'sent': store.get_meta('dirrep:sent') == report_period(key='dirrep')[2],
                       'look_h': CONFIG.get('dir_check_hours', 4)},
"""),
])

# ---- 4. on the pages: looked at, sent now --------------------------------------------------------
edit('90a_alerts_api.py', [
("""        if act == 'forget':
            # On the node that sends only (1.0.234)""",
 """        if act == 'dir_preview':                        # the directory report (1.0.352)
            subject, page, _t, _n = dirrep_build(h.reader, report_lang())
            return {'subject': subject, 'html': page}
        if act == 'dir_report':
            entry = dirrep_send(h.store, by=s['name'], reader=h.reader)
            if not entry['ok'] and entry.get('queued') != 'waiting':
                raise ValueError('it did not go: %s' % entry.get('said'))
            return dict(alerts_view(h.store), message='the directory report went to %s'
                        % ', '.join(entry['to']) if entry['ok']
                        else 'it waits in the outgoing mail: %s' % entry.get('said'))
        if act == 'forget':
            # On the node that sends only (1.0.234)"""),
])
# ---- 5. the look at the owners' accounts: switched on and off by itself, how often --------------
edit('00_head.py', [
("""    'dir_check_hours': 4,
    'high_security': 0,
""",
 """    'dir_check_hours': 4,
    # Looked at by itself at all (1.0.352): off, only Look now on the Tokens page looks.
    'dir_check': 1,
    'high_security': 0,
"""),
("""'token_trash_days': (0, 3650), 'dir_check_hours': (0, 168),""",
 """'token_trash_days': (0, 3650), 'dir_check_hours': (0, 168), 'dir_check': (0, 1),"""),
("""    'dir_check_hours': 'Look at the owners\\' accounts in the directory every (hours)',
""",
 """    'dir_check': 'Look at the owners\\' accounts in the directory by itself',
    'dir_check_hours': 'Look at the owners\\' accounts in the directory every (hours)',
"""),
("""                       'waits for it. 0: never looked at.',
""",
 """                       'waits for it. 0: never looked at.',
    'dir_check': 'On: each token\\'s owner is looked up in the directory of their realm in the '
                 'background, every so many hours as set below. Off: only when Look now is pressed '
                 'on the Tokens page - the flags, the filters and the directory report then say '
                 'what that last look found.',
"""),
("""'token_trash_days', 'dir_check_hours',""",
 """'token_trash_days', 'dir_check', 'dir_check_hours',"""),
("""    'dirrep_quiet': ['dirrep', '1'],
""",
 """    'dirrep_quiet': ['dirrep', '1'],
    'dir_check_hours': ['dir_check', '1'],
"""),
])

edit('60_engine.py', [
("""def dir_state_read(v):""",
 """def dir_check_every():
    \"\"\"Seconds between two looks at the owners' accounts by itself (1.0.344); 0 when switched off
    (dir_check, 1.0.352) or every 0 hours.\"\"\"
    if not CONFIG.get('dir_check', 1):
        return 0
    try:
        return max(0, min(168, int(CONFIG.get('dir_check_hours', 4)))) * 3600
    except (TypeError, ValueError):
        return 4 * 3600


def dir_state_read(v):"""),
])

edit('80_daemon.py', [
("""        try:
            every = max(0, min(168, int(CONFIG.get('dir_check_hours', 4)))) * 3600
        except (TypeError, ValueError):
            every = 4 * 3600
        if not every and not force:""",
 """        every = dir_check_every()
        if not every and not force:"""),
])

edit('90_api.py', [
("""    try:
        every = int(CONFIG.get('dir_check_hours', 4))
    except (TypeError, ValueError):
        every = 4
    return {'counts': token_pick_counts(h.store),""",
 """    every = dir_check_every() // 3600                   # 0: switched off (1.0.352)
    return {'counts': token_pick_counts(h.store),"""),
])

edit('88z_alerts.py', [
("""    try:
        every = max(0, min(168, int(CONFIG.get('dir_check_hours', 4)))) * 3600
    except (TypeError, ValueError):
        every = 4 * 3600

    def days(k):""",
 """    every = dir_check_every()

    def days(k):"""),
("""                       'look_h': CONFIG.get('dir_check_hours', 4)},""",
 """                       'look_h': dir_check_every() // 3600},"""),
])
print('p352 server ok')
