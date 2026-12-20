"""1.0.372 round 1: the directory - the owners looked at in the background under the realm's other
suffixes too (as RADIUS finds them); a search base the directory lacks is an error, not 'nobody';
"Look now" ends with its own look; a directory failing while the role is read says so (503/refused);
a group whose name could not be looked up is not taken for 'not a member'."""
P = '/home/claude/build/parts/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == len(b) if isinstance(b, list) else n == 1, (f, n, a[:80])
        s = s.replace(a, b if not isinstance(b, list) else b[0])
    open(P + f, 'w').write(s)


s = open(P + '80_daemon.py').read()
a = """                entry = ad.find_user(name, lookup)"""
assert s.count(a) == 3, s.count(a)
s = s.replace(a, """                # under the realm's other suffixes too, as RADIUS finds them (1.0.372): a token
                # novak@dpmo.cz whose UPN is novak@dpmo.local was 'gone from the directory'
                entry = Authenticator.find_person(ad, name, lookup, realm)""")
a = """        if not self.DIR_STATE_LOCK.acquire(blocking=False):
            return None                                 # one look at a time
        try:
            return self._dir_states(by, quiet, force)
        finally:
            self.DIR_STATE_DONE[0] += 1
            self.DIR_STATE_LOCK.release()"""
assert s.count(a) == 1
s = s.replace(a, """        # One look at a time. A look asked for ("Look now") waits for the one running (1.0.372):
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
            self.DIR_STATE_LOCK.release()""")
a = """    DIR_STATE_DONE = [0]        # looks ended since the start (1.0.367): "Look now" knows its own is over"""
assert s.count(a) == 1
s = s.replace(a, """    DIR_STATE_DONE = [0]        # looks asked for, ended since the start (1.0.367, 1.0.372)""")
open(P + '80_daemon.py', 'w').write(s)

sub('30_ldap.py', [
    ("""                    if code not in (LDAP_OK, 4, LDAP_NO_SUCH_OBJECT):""",
     """                    if code == LDAP_NO_SUCH_OBJECT and scope != 0:
                        # The search base itself is not there (an OU renamed, a typo): not
                        # 'nobody is called so' - every owner would be gone from the directory
                        # (1.0.372). An entry asked of by its own DN (scope 0) may well be gone.
                        raise LdapError('the search base %s is not in the directory' % base[:200],
                                        code)
                    if code not in (LDAP_OK, 4, LDAP_NO_SUCH_OBJECT):"""),
])

sub('60_engine.py', [
    ("""        if not nested:                  # memberOf, read with the account: nothing more asked
            return group_matches(wanted, self.groups_of(entry, False), self)
        for one in wanted:""",
     """        if not nested:                  # memberOf, read with the account: nothing more asked
            return group_matches(wanted, self.groups_of(entry, False), self)
        failed = None
        for one in wanted:"""),
    ("""                except LdapError as e:
                    log_sparing('group-dns', 'the group %s could not be looked up in %s: %s'
                                % (said, self.name, e), 'warn')
                    dns = []
            for g in dns:
                if self.in_group(entry, g):
                    return one
        return None""",
     """                except LdapError as e:
                    log_sparing('group-dns', 'the group %s could not be looked up in %s: %s'
                                % (said, self.name, e), 'warn')
                    failed = failed or LdapError('the group %s could not be looked up: %s'
                                                 % (said, e), getattr(e, 'code', None))
                    dns = []
            for g in dns:
                if self.in_group(entry, g):
                    return one
        if failed:
            # In none of those read, one not read (1.0.372): not 'in none of the groups' - an
            # administrator was signed out everywhere for a group the directory would not look up.
            raise failed
        return None"""),
])

sub('90_api.py', [
    ("""    if groups:
        have = ad.groups_of(entry, True)
        role, listed = admin_role_for(have, ad), sorted({cn for _, cn in have}, key=str.lower)
    else:
        role, listed = admin_role_of(ad, entry), None""",
     """    try:
        if groups:
            have = ad.groups_of(entry, True)
            role, listed = admin_role_for(have, ad), sorted({cn for _, cn in have}, key=str.lower)
        else:
            role, listed = admin_role_of(ad, entry), None
    except LdapUnreachable as e:
        # After the password (1.0.372): a 500 and no event, where it is the directory gone
        raise ApiError(503, 'the directory cannot be reached', str(e))
    except LdapError as e:
        return {'ok': False, 'said': 'the groups could not be read: %s' % e, 'dn': entry['dn'],
                'directory': ad.name}"""),
])
print('ldap 372 ok')
