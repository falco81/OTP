"""1.0.369: what of the account's state in the directory a realm refuses on, each on its own.

Before, one switch (check_disabled, "Refuse an account switched off in the directory") stood for
five things at once on RADIUS: switched off, its state not readable, the account run out, locked
out, the password expired. Now each can be let through on its own (realms.state_off: those let
through, a comma list); check_disabled stays the switch of them all. As it comes - nothing in
state_off - every realm refuses all of them, exactly as before; check_disabled off lets all of them
through, as before. A version before 1.0.369 reads check_disabled alone (on while any is refused):
stricter, never looser."""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts') + '/'
W = os.environ.get('OTP_WEB', '') + '/'


def sub(path, pairs):
    s = open(path, encoding='utf-8').read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:90])
        s = s.replace(a, b)
    open(path, 'w', encoding='utf-8').write(s)


sub(P + '20_db.py', [("        aliases {T})'''),", "        aliases {T}, state_off {T})'''),")])

sub(P + '60_engine.py', [
    ("def computer_account(r):",
     '''# What of an account's state a realm may let through (1.0.369), in the order they are asked.
ACCOUNT_STATES = ('disabled', 'expired', 'locked', 'pw_expired')


def realm_states_off(realm):
    """The states of an account a realm lets through on RADIUS (1.0.369): all of them with
    check_disabled off (as before), else those in state_off - none as it comes."""
    if not realm.get('check_disabled', 1):
        return set(ACCOUNT_STATES)
    said = realm.get('state_off') or ''
    if isinstance(said, str):
        said = said.split(',')
    return {str(x).strip() for x in said if str(x).strip() in ACCOUNT_STATES}


def entry_refused_by(entry, realm):
    """Why the realm refuses the account's state now, or None (1.0.369): entry_unusable, each
    state asked only where the realm does not let it through. Its state not readable goes with
    "switched off" - not knowing is not taken as in use."""
    off = realm_states_off(realm)
    if entry.get('disabled') and 'disabled' not in off:
        return 'it is disabled in the directory'
    if entry.get('uac_unread') and 'disabled' not in off:
        return 'the directory does not say whether it is in use (userAccountControl cannot be read)'
    if entry.get('expires') and entry['expires'] < time.time() and 'expired' not in off:
        return 'it expired %s' % stamp(entry['expires'])
    if entry.get('locked') and 'locked' not in off:
        return 'it is locked out in the directory'
    if entry.get('pw_expired') and 'pw_expired' not in off:
        return 'its password has expired in the directory'
    return None


def computer_account(r):'''),
])

sub(P + '70_radius_server.py', [
    ("""            if realm.get('check_disabled', 1):
                why = entry_unusable(entry)
                if why:
                    d.step('the account is in use', False, why)
                    if entry.get('disabled'):
                        return d.refuse('the account is disabled in the directory')
                    if entry.get('expires') and entry['expires'] < time.time():
                        return d.refuse('the account has expired in the directory')
                    return d.refuse('the account may not sign in: %s' % why)""",
     """            if realm.get('check_disabled', 1):
                # Each state as the realm says (1.0.369): as it comes, all of them, as before.
                why = entry_refused_by(entry, realm)
                if why:
                    d.step('the account is in use', False, why)
                    if why == 'it is disabled in the directory':
                        return d.refuse('the account is disabled in the directory')
                    if why.startswith('it expired '):
                        return d.refuse('the account has expired in the directory')
                    return d.refuse('the account may not sign in: %s' % why)
                let = sorted(s for s in realm_states_off(realm) if (
                    entry.get(s) if s not in ('disabled', 'expired') else
                    (entry.get('disabled') or entry.get('uac_unread')) if s == 'disabled' else
                    (entry.get('expires') and entry['expires'] < time.time())))
                if let:
                    # Let through by the realm's choice: said in the log, never silently.
                    d.step('the account is in use', True, 'let through by the realm: %s' % ', '.join(
                        {'disabled': 'switched off', 'expired': 'the account run out', 'locked': 'locked out',
                         'pw_expired': 'the password expired'}[s] for s in let))"""),
])

sub(P + '50_storage.py', [
    ("""                for k, dflt in (('nested', 1), ('check_disabled', 1)):
                    if r.get(k) is None:
                        r[k] = dflt""",
     """                for k, dflt in (('nested', 1), ('check_disabled', 1)):
                    if r.get(k) is None:
                        r[k] = dflt
                # The states it lets through (1.0.369): a list, none as it comes.
                r['state_off'] = [x for x in str(r.get('state_off') or '').split(',') if x in ACCOUNT_STATES]"""),
    ("""        row = {'name': name, 'suffix': suffix, 'directory': directory, 'lookup': lookup,
               'auth_mode': mode, 'group_list': json.dumps(groups),""",
     """        # The states of the account let through (1.0.369): kept as they were where not given
        # (the command line, a page or a file of before), none for a new realm.
        if 'state_off' in data and data.get('state_off') is not None:
            said = data.get('state_off')
            if isinstance(said, str):
                said = said.split(',')
            if not isinstance(said, list):
                raise ValueError('state_off is a list of %s' % ', '.join(ACCOUNT_STATES))
            bad = [str(x) for x in said if str(x).strip() and str(x).strip() not in ACCOUNT_STATES]
            if bad:
                raise ValueError('state_off: %s is not one of %s' % (', '.join(bad), ', '.join(ACCOUNT_STATES)))
            state_off = [x for x in ACCOUNT_STATES if x in {str(y).strip() for y in said}]
        else:
            state_off = [x for x in str((old or {}).get('state_off') or '').split(',') if x in ACCOUNT_STATES]
        row = {'name': name, 'suffix': suffix, 'directory': directory, 'lookup': lookup,
               'auth_mode': mode, 'group_list': json.dumps(groups), 'state_off': ','.join(state_off),"""),
])

sub(P + '95_cli.py', [
    ("""                       "check_disabled, reply, enabled, position, token_name, nested, methods, "
                       "aliases)"),""",
     """                       "check_disabled, reply, enabled, position, token_name, nested, methods, "
                       "aliases, state_off)"),"""),
])

if W != '/':
    sub(W + 'assets/admin.js', [
        ("""    var dis = switchBox(r.check_disabled);""",
         """    /* What of the account's state refuses (1.0.369): each on its own - as it comes all of them, as
       the one switch was. That switch off: all of them off. */
    var stOff = (r.check_disabled === 0 || r.check_disabled === '0') ? ['disabled', 'expired', 'locked', 'pw_expired'] : (r.state_off || []);
    var st = {};
    ['disabled', 'expired', 'locked', 'pw_expired'].forEach(function (k) { st[k] = switchBox(stOff.indexOf(k) < 0); });"""),
        ("""    g2b.appendChild(formField('Refuse an account switched off in the directory', dis));""",
         """    g2b.appendChild(formField('Refuse an account switched off in the directory', st.disabled,
      'Also one whose state the directory does not say. Off: let through on RADIUS - written in the log each time.'));
    g2b.appendChild(formField('Refuse an account that has expired', st.expired,
      'Its end date (accountExpires) has passed.'));
    g2b.appendChild(formField('Refuse an account locked out', st.locked,
      'Locked out after too many wrong passwords in the directory.'));
    g2b.appendChild(formField('Refuse an account whose password has expired', st.pw_expired,
      'With the code alone, the VPN asks the directory for the password itself and may offer to change it. With the password asked here, the directory refuses an expired password anyway.'));"""),
        ("""check_disabled: dis._get(),""",
         """check_disabled: ['disabled', 'expired', 'locked', 'pw_expired'].some(function (k) { return st[k]._get(); }) ? 1 : 0,
        state_off: ['disabled', 'expired', 'locked', 'pw_expired'].filter(function (k) { return !st[k]._get(); }),"""),
        ("""        } else dc.textContent = '–';
        tr.appendChild(dc);""",
         """        } else dc.textContent = '–';
        /* What of the account's state it lets through (1.0.369): said in the list, not only in the form. */
        var lets = !r.directory ? [] : ((r.check_disabled === 0 || r.check_disabled === '0') ? ['disabled', 'expired', 'locked', 'pw_expired'] : (r.state_off || []));
        if (lets.length) {
          dc.appendChild(el('br'));
          var lt = el('span', 'tag warn');
          if (lets.length === 4) lt.appendChild(el('span', '', 'lets every account state through'));
          else {
            lt.appendChild(el('span', '', 'lets through:'));
            lets.forEach(function (k, i) {
              lt.appendChild(document.createTextNode(i ? ', ' : ' '));
              lt.appendChild(el('span', '', {disabled: 'switched off', expired: 'run out', locked: 'locked out', pw_expired: 'password expired'}[k]));
            });
          }
          lt.title = 'On RADIUS, an account in this state in the directory is not refused - written in the log each time';
          dc.appendChild(lt);
        }
        tr.appendChild(dc);"""),
    ])
print('p369 states ok')
