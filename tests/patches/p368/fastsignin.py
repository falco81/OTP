"""1.0.368: an administrator of the directory signs in without the groups of the whole domain.

The role came from ad.groups_of(entry, True): every group of the domain the account is in, with the
in-chain rule - seconds on a large AD, and twice for Kerberos and a certificate (asked once to know
the person, once to sign them in). The role is now asked of the role's groups alone, as the
role's look every few minutes has been since 1.0.364 (admin_role_of: a base search of the account
per group, in-chain, the primary group too): the same role, in milliseconds.

The list of every group, kept with the account (accounts.group_list - shown nowhere a decision
is made, exported with the configuration), is read after the sign-in, in the background, as before.
The tools that show the groups (Try a sign-in, Try my browser's ticket) still ask for them all."""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts') + '/'


def sub(path, pairs):
    s = open(path, encoding='utf-8').read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:90])
        s = s.replace(a, b)
    open(path, 'w', encoding='utf-8').write(s)


sub(P + '90_api.py', [
    # 1. the question of the directory: the groups of the domain only when they are to be shown
    ("""def admin_ask_directory(h, name, password, proven=False):
    \"\"\"One sign-in, asked of the directory in `admin_directory`, and what it
    earns here. Nothing is made and no session is opened. `proven` (1.0.274, 1.0.275): the
    person is proven by a Kerberos ticket or a client certificate already - no password is asked, and nothing is
    counted against the account's cap of wrong passwords.\"\"\"""",
     """def admin_ask_directory(h, name, password, proven=False, groups=True):
    \"\"\"One sign-in, asked of the directory in `admin_directory`, and what it
    earns here. Nothing is made and no session is opened. `proven` (1.0.274, 1.0.275): the
    person is proven by a Kerberos ticket or a client certificate already - no password is asked, and nothing is
    counted against the account's cap of wrong passwords. `groups` (1.0.368): every group the
    account is in, for a tool that shows them; a sign-in asks the role's groups alone (seconds
    fewer on a large AD) and its 'groups' is None.\"\"\""""),
    ("""    if proven:
        have = ad.groups_of(entry, True)
        return {'ok': True, 'name': who, 'role': admin_role_for(have, ad), 'dn': entry['dn'],
                'display': entry.get('display') or '', 'directory': ad.name, 'entry': entry,
                'groups': sorted({cn for _, cn in have}, key=str.lower)}""",
     """    if proven:
        return admin_said_ok(ad, who, entry, groups)"""),
    ("""    dir_pw_done(h, held, False)
    have = ad.groups_of(entry, True)
    return {'ok': True, 'name': who, 'role': admin_role_for(have, ad), 'dn': entry['dn'],
            'display': entry.get('display') or '', 'directory': ad.name, 'entry': entry,
            'groups': sorted({cn for _, cn in have}, key=str.lower)}""",
     """    dir_pw_done(h, held, False)
    return admin_said_ok(ad, who, entry, groups)


def admin_said_ok(ad, who, entry, groups=True):
    \"\"\"What a sign-in the directory took earns (1.0.368): with `groups`, every group as before
    (the role read from them); without, the role asked of its groups alone - the same role
    (admin_role_of, as the look every few minutes since 1.0.364) - and 'groups' None.\"\"\"
    if groups:
        have = ad.groups_of(entry, True)
        role, listed = admin_role_for(have, ad), sorted({cn for _, cn in have}, key=str.lower)
    else:
        role, listed = admin_role_of(ad, entry), None
    return {'ok': True, 'name': who, 'role': role, 'dn': entry['dn'],
            'display': entry.get('display') or '', 'directory': ad.name, 'entry': entry,
            'groups': listed}


ADMIN_GROUPS_LATER = set()
ADMIN_GROUPS_LOCK = threading.Lock()


def admin_groups_later(store, ad, name, entry):
    \"\"\"The account's list of every group (accounts.group_list) read after its sign-in (1.0.368),
    in the background: what it was kept for (a look, the configuration's copy) never waited on.
    One at a time per account; a directory not answering leaves the list as it was. In a cluster
    the account made by the other node is waited for a minute at most.\"\"\"
    key = str(name).lower()
    with ADMIN_GROUPS_LOCK:
        if key in ADMIN_GROUPS_LATER:
            return
        ADMIN_GROUPS_LATER.add(key)

    def run():
        try:
            have = ad.groups_of(entry, True)
            listed = '; '.join(sorted({cn for _, cn in have}, key=str.lower))[:2000]
            for _ in range(30):
                acc = store.account(name)
                if acc:
                    if (acc.get('source') == 'directory' and
                            str(acc.get('dn') or '').lower() == str(entry['dn']).lower() and
                            str(acc.get('group_list') or '') != listed and dbguard_account_ok(store.db, acc)):
                        store.set_account(name, group_list=listed)
                    return
                time.sleep(2)
        except Exception as e:                          # noqa: BLE001
            log_sparing('admin-groups', 'the groups of %s were not read after the sign-in: %s'
                        % (name, e), 'warn')
        finally:
            with ADMIN_GROUPS_LOCK:
                ADMIN_GROUPS_LATER.discard(key)
    threading.Thread(target=run, name='admin-groups', daemon=True).start()"""),
    # 2. the sign-in: the role's groups alone, the list of all of them after
    ("""    said = admin_ask_directory(h, name, password, proven=proven)
    if said is None:
        return None""",
     """    said = admin_ask_directory(h, name, password, proven=proven, groups=False)
    if said is None:
        return None"""),
    ("""    acc = h.store.account(name)
    groups = '; '.join(said['groups'])[:2000]
    if acc:""",
     """    acc = h.store.account(name)
    # Every group (1.0.368): read after the sign-in, not before it - kept as it was meanwhile.
    fresh = said['groups'] is not None
    groups = '; '.join(said['groups'])[:2000] if fresh else (str((acc or {}).get('group_list') or ''))
    if acc:"""),
    ("""        h.store.set_account(name, role=role, display=entry.get('display') or '',
                            dn=entry['dn'], group_list=groups)""",
     """        h.store.set_account(name, role=role, display=entry.get('display') or '',
                            dn=entry['dn'], group_list=groups)
        if not fresh:
            admin_groups_later(h.store, h.d.dirs.get(said['directory'].lower()), name, entry)"""),
    ("""        dir_account_far(h.store, name, role, said, entry, groups)
    else:""",
     """        dir_account_far(h.store, name, role, said, entry, groups)
        if not fresh:
            admin_groups_later(h.store, h.d.dirs.get(said['directory'].lower()), name, entry)
    else:"""),
    ("""        h.store.add_account(name, role, None, source='directory',
                            note='signed in from %s' % said['directory'],
                            display=entry.get('display') or '', dn=entry['dn'], groups=groups)""",
     """        h.store.add_account(name, role, None, source='directory',
                            note='signed in from %s' % said['directory'],
                            display=entry.get('display') or '', dn=entry['dn'], groups=groups)
        if not fresh:
            admin_groups_later(h.store, h.d.dirs.get(said['directory'].lower()), name, entry)"""),
])
# 3. Kerberos and a certificate: the person known without the groups of the domain when signing in
sub(P + '90g_kerberos_api.py', [
    ("def krb_who(h, token):", "def krb_who(h, token, groups=True):"),
    ("    said = admin_ask_directory(h, user, '', proven=True)\n    return principal, user, said",
     "    said = admin_ask_directory(h, user, '', proven=True, groups=groups)\n    return principal, user, said"),
    ("        principal, user, said = krb_who(h, token)\n",
     "        principal, user, said = krb_who(h, token, groups=False)    # signing in: the role alone (1.0.368)\n"),
])
sub(P + '90c_certlogin_api.py', [
    ("def cert_who(h, pem):", "def cert_who(h, pem, groups=True):"),
    ("    said = admin_ask_directory(h, upn, '', proven=True)\n",
     "    said = admin_ask_directory(h, upn, '', proven=True, groups=groups)\n"),
    ("        f, said = cert_who(h, pem)\n",
     "        f, said = cert_who(h, pem, groups=False)    # signing in: the role alone (1.0.368)\n"),
])
print('p368 fastsignin ok')
