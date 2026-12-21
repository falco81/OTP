

# ---- Signing in with Windows (Kerberos) on the pages (1.0.274) ----------------------------
def _krb_token_of(b):
    raw = str(b.get('token') or '').strip()
    if raw.lower().startswith('negotiate '):
        raw = raw[10:].strip()
    if not raw:
        raise KrbError('the browser sent no ticket')
    if len(raw) > KRB_TOKEN_MAX * 2:
        raise KrbError('the ticket is larger than any Kerberos ticket')
    try:
        return base64.b64decode(raw, validate=True)
    except (ValueError, binascii.Error):
        raise KrbError('the ticket is not base64')


def krb_who(h, token, groups=True):
    """(principal, user, said of the directory) of a ticket - raises KrbError or ApiError."""
    principal = krb_accept(token)
    user, realm = krb_principal_split(principal)
    want = krb_realm_wanted(h.store)
    if not want:
        raise KrbError('the realm whose people may sign in is not known - set Kerberos realm')
    if realm != want:
        raise KrbError('%s is of the realm %s, and only %s signs in here' % (principal, realm, want))
    bad = name_letters_problem(user)
    if bad:
        raise KrbError('%s: %s' % (principal, bad))
    said = admin_ask_directory(h, user, '', proven=True, groups=groups)
    return principal, user, said


@route('POST', '/api/auth/kerberos')
def _auth_kerberos(h):
    """The pages hand the browser's "Authorization: Negotiate" here (no sign-in yet)."""
    if not CONFIG.get('admin_kerberos'):
        raise ApiError(404, 'signing in with Kerberos is off')
    if not CONFIG.get('admin_directory'):
        raise ApiError(409, 'signing in with Kerberos needs the directory of the administrators')
    tries = int(CONFIG.get('login_tries') or 5)
    key = h.throttle('kerberos', tries * 4, int(CONFIG.get('login_wait_min') or 15),
                     ip_tries=max(50, tries * 10), what='refused tickets')
    b = h.body()
    try:
        token = _krb_token_of(b)
        principal, user, said = krb_who(h, token, groups=False)    # signing in: the role alone (1.0.368)
    except KrbError as e:
        h.failed(key)
        h.store.add_event('sign-ins', 'a Kerberos sign-in from %s was refused: %s' % (h.client_ip(), e),
                          'warn')
        raise ApiError(401, str(e), extra={'code': 'kerberos'})
    if said is None:
        raise ApiError(409, 'signing in with Kerberos needs the directory of the administrators')
    # Once in the whole cluster: the library's replay cache is this node's own, and the same
    # ticket handed to the other node (behind the VIP address, after it moved) was taken there.
    if not once_take(h.store, 'krb', principal, hashlib.sha256(token).hexdigest()):
        h.failed(key)
        h.store.add_event('sign-ins', 'a Kerberos ticket of %s from %s was used already' % (
            principal, h.client_ip()), 'warn', who=principal)      # who (1.0.357)
        raise ApiError(401, 'this ticket was used already (a replay?)', extra={'code': 'kerberos'})
    acc = h.store.account(user, checked=True)
    if acc and acc.get('source') != 'directory':
        h.failed(key)
        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: %s is an account of '
                          'this server - it signs in with its password' % (principal, h.client_ip(), user),
                          'warn', who=principal)
        raise ApiError(401, '%s is an account of this server with a password of its own - Kerberos '
                       'signs in only accounts of the directory' % user, extra={'code': 'kerberos'})
    if not said.get('ok'):
        h.failed(key)
        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: %s' % (
            principal, h.client_ip(), said.get('said') or '?'), 'warn', who=principal)
        raise ApiError(401, 'the directory does not let %s in: %s' % (user, said.get('said') or '?'),
                       extra={'code': 'kerberos'})
    if not said.get('role'):
        h.failed(key)
        h.store.add_event('sign-ins', '%s (Kerberos) from %s: none of the groups given a role here '
                          'holds them' % (principal, h.client_ip()), 'warn', who=principal)
        raise ApiError(401, '%s is known, and none of the groups given a role here holds it' % principal,
                       extra={'code': 'kerberos'})
    try:
        ok = admin_from_directory(h, user, '', proven=True)
    except ApiError as e:
        if e.status < 500:              # the directory not reached is no wrong try (1.0.287)
            h.failed(key)
        raise
    if not ok or ok.get('disabled'):
        h.failed(key)
        h.store.add_event('sign-ins', '%s (Kerberos) from %s was refused: the account is switched off'
                          % (principal, h.client_ip()), 'warn', who=principal)
        raise ApiError(401, 'the account %s is switched off here' % user, extra={'code': 'kerberos'})
    return admin_signed_in(h, ok, how='Kerberos')


@route('GET', '/api/kerberos')
def _kerberos_view(h):
    h.me()
    out = krb_view(h.store)
    out['problems'] = krb_problems(h.store)
    return out


@route('POST', '/api/kerberos')
def _kerberos_do(h):
    act = str(h.body().get('action') or '')
    if act == 'ad':
        # The guide's values from the directory itself (1.0.282): the domain's NetBIOS name, its DNS
        # name (the realm), and the account holding each SPN - a guess of them was wrong where the
        # NetBIOS name is not the first part of the DNS one (MERIT_NT for merit.cz).
        s = h.me('fulladmin')
        ad = h.d.dirs.get(str(CONFIG.get('admin_directory') or '').lower())
        if not ad:
            return {'ok': False, 'said': 'no directory is set for administrators'}
        names = [n['name'] for n in krb_view(h.store).get('names') or [] if n.get('name')]
        try:
            dn = ad.domain_names()
            holders = ad.spn_holders(['HTTP/' + n for n in names])
        except LdapError as e:
            h.store.add_event('directories', '%s asked %s for the names of the domain and the holders of '
                              'the SPNs: %s' % (s['name'], ad.name, str(e)[:200]), 'warn', who=s['name'])
            return {'ok': False, 'directory': ad.name, 'said': 'the directory did not say: %s' % str(e)[:200]}
        # Read from the directory, in the events (1.0.357).
        h.store.add_event('directories', '%s asked %s for the names of the domain and the holders of '
                          'the SPNs (%s)' % (s['name'], ad.name, ', '.join('HTTP/' + n for n in names[:5]) or
                                             'none'), who=s['name'])
        return {'ok': True, 'directory': ad.name, 'netbios': dn.get('netbios') or '', 'dns': dn.get('dns') or '',
                'realm': (dn.get('dns') or '').upper(), 'spn': holders}
    if act == 'check':
        # "Try my browser's ticket": who it would sign in, and as what - nothing opened.
        s = h.me()
        # Tried, and what it said, in the events (1.0.357).

        def told(words, ok=False):
            h.store.add_event('sign-ins', '%s tested a Kerberos ticket: %s' % (s['name'], words),
                              'info' if ok else 'warn', who=s['name'])
        try:
            principal, user, said = krb_who(h, _krb_token_of(h.body()))
        except KrbError as e:
            told('not taken - %s' % e)
            return {'ok': False, 'said': str(e)}
        if said is None:
            told('no directory is set for administrators')
            return {'ok': False, 'said': 'no directory is set for administrators'}
        acc = h.store.account(user, checked=True)
        if acc and acc.get('source') != 'directory':
            told('%s - %s is an account of this server' % (principal, user))
            return {'ok': False, 'principal': principal,
                    'said': '%s is an account of this server - it signs in with its password' % user}
        if not said.get('ok'):
            told('%s, refused by the directory - %s' % (principal, said.get('said') or '?'))
            return {'ok': False, 'principal': principal, 'said': said.get('said') or '?'}
        told('%s would sign in as %s' % (principal, said.get('role')) if said.get('role') else
             '%s: none of the groups given a role here holds it' % principal, bool(said.get('role')))
        return {'ok': bool(said.get('role')), 'principal': principal, 'name': user,
                'role': said.get('role') or '',
                # Every group of the person, to a full administrator only (1.0.373).
                'groups': (said.get('groups') or []) if s.get('role') == 'fulladmin' else [],
                'said': '' if said.get('role') else 'none of the groups given a role here holds it',
                'mfa': bool(CONFIG.get('admin_2fa'))}
    s = h.me('fulladmin')
    if act == 'keytab':
        raw = str(h.body().get('data') or '')
        try:
            data = base64.b64decode(raw, validate=True)
        except (ValueError, binascii.Error):
            raise ApiError(400, 'the file did not arrive whole (not base64)')
        try:
            ents = krb_keytab_put(h.store, data, s['name'])
        except ValueError as e:
            raise ApiError(400, str(e))
        try:
            krb_tick(h.store)
        except Exception:                               # noqa: BLE001
            pass
        out = krb_view(h.store)
        out['problems'] = krb_problems(h.store)
        out['message'] = 'the keytab is put in: %d key(s)%s' % (
            len(ents), ' - each node writes it out within a few seconds'
            if CONFIG.get('ha_mode') == 'replicated' else '')
        return out
    if act == 'drop':
        why = signin_last_way(h.store, 'keytab')
        if why:
            raise ApiError(400, why)
        krb_keytab_drop(h.store, s['name'])
        try:
            krb_tick(h.store)
        except Exception:                               # noqa: BLE001
            pass
        out = krb_view(h.store)
        out['problems'] = krb_problems(h.store)
        out['message'] = 'the keytab is taken away'
        return out
    raise ApiError(400, 'no such action')
