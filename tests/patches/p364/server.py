"""1.0.364: a realm's groups asked of the directory one by one, by the account itself - not by a
search of the whole domain for every group the account is in. On a large AD that search, with the
in-chain rule (and once more for the primary group), took 2.6-4.2 s of every VPN sign-in; a base
search of the account with (memberOf:1.2.840.113556.1.4.1941:=group) takes milliseconds. The
answer is the same: nested groups and the primary group counted as before, the first group in
the realm's order wins, a name without its place is the one group group_dns says it is."""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = P / name
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, a[:70])
        s = s.replace(a, b)
    p.write_text(s)


edit('60_engine.py', [("""    def primary_group(self, entry):
""", '''    def wanted_hit(self, entry, wanted, nested=True):
        """The first of `wanted` (a realm's or a role's groups, in their order) the account is
        in, or None - as group_matches(wanted, groups_of(entry, nested)) says, asked of the
        directory about these groups alone (1.0.364). groups_of searches the whole domain for
        every group the account is in, with the in-chain rule: seconds on a large AD, on every
        sign-in. Here each group is one base search of the account itself - milliseconds."""
        if not entry:
            return None
        if not nested:                  # memberOf, read with the account: nothing more asked
            return group_matches(wanted, self.groups_of(entry, False), self)
        for one in wanted:
            said = str(one.get('group') if isinstance(one, dict) else one).strip()
            if not said:
                continue
            if '=' in said and ',' in said:
                dns = [said]
            else:
                # A name without its place: the one group it is, as group_matches takes it.
                try:
                    dns = sorted(self.group_dns(said))
                except LdapUnreachable:
                    raise
                except LdapError as e:
                    log_sparing('group-dns', 'the group %s could not be looked up in %s: %s'
                                % (said, self.name, e), 'warn')
                    dns = []
            for g in dns:
                if self.in_group(entry, g):
                    return one
        return None

    def in_group(self, entry, group):
        """Whether the account is in `group` - or in a group inside it, or its primary group is
        (1.0.364). A base search of the account with the in-chain rule on memberOf; the primary
        group, in no memberOf, asked the same way only when the account itself is not. Kept a
        minute, as the groups are."""
        key = ('in', entry['dn'].lower(), dn_norm(group))
        with self.lock:
            got = self.cache.get(key)
            if got and time.time() - got[0] < self.CACHE_S:
                return got[1]

        def of(base):
            return self.asked(lambda link: link.search(
                base, ldap_in_chain('memberOf', group), ('cn',), scope=0, limit=1))
        hit = bool(of(entry['dn']))
        if not hit:
            prim = self.primary_group(entry)
            if prim:
                hit = dn_norm(prim[0]) == dn_norm(group) or bool(of(prim[0]))
        self._cache_put(key, hit)
        return hit

    def primary_group(self, entry):
''')])

edit('70_radius_server.py', [("""                t = time.time()
                try:
                    have = ad.groups_of(entry, bool(realm.get('nested', 1)))
                except LdapError as e:
                    d.step('the groups of %s' % d.user, False, str(e), t)
                    # Only the directory not reached (1.0.224): its own answer - no rights to
                    # read the groups, say - is refused and answered, as before.
                    if isinstance(e, LdapUnreachable):
                        return self.ldap_gone(d, e)
                    return d.refuse('LDAP server(s) have gone away')
                try:
                    hit = group_matches(wanted, have, ad)
                except LdapError as e:""", """                t = time.time()
                have = None
                if not hasattr(ad, 'wanted_hit'):
                    try:
                        have = ad.groups_of(entry, bool(realm.get('nested', 1)))
                    except LdapError as e:
                        d.step('the groups of %s' % d.user, False, str(e), t)
                        # Only the directory not reached (1.0.224): its own answer - no rights
                        # to read the groups, say - is refused and answered, as before.
                        if isinstance(e, LdapUnreachable):
                            return self.ldap_gone(d, e)
                        return d.refuse('LDAP server(s) have gone away')
                try:
                    # The realm's groups alone, one by one (1.0.364): the search of the whole
                    # domain for every group took seconds of each sign-in on a large AD.
                    hit = group_matches(wanted, have, ad) if have is not None else \\
                        ad.wanted_hit(entry, wanted, bool(realm.get('nested', 1)))
                except LdapError as e:"""),
    ("""                           'a member of %d group(s)%s, none of them one of: %s'
                           % (len(have), ' (nested counted)' if realm.get('nested', 1) else '',
                              names), t)""",
     """                           ('a member of %d group(s)' % len(have) if have is not None else
                            'in none of them')
                           + '%s, none of them one of: %s'
                           % (' (nested counted)' if realm.get('nested', 1) else '', names), t)"""),
])

# The administrator's role looked at again while signed in (every few minutes, on a click): the
# role groups alone, the same way.
edit('90_api.py', [("""                role = admin_role_for(ad.groups_of(entry, True), ad)
        except Exception as e:                          # noqa: BLE001""",
                    """                role = admin_role_of(ad, entry)
        except Exception as e:                          # noqa: BLE001"""),
                   ("""def admin_name_parts(name):""", '''def admin_role_of(ad, entry):
    """admin_role_for(ad.groups_of(entry, True), ad), with the role groups alone asked
    (1.0.364) - the groups of the whole domain took seconds on a large AD."""
    if not hasattr(ad, 'wanted_hit'):
        return admin_role_for(ad.groups_of(entry, True), ad)
    for key, role in ROLE_GROUP_KEYS:
        wanted = dn_list(CONFIG.get(key))
        if wanted and ad.wanted_hit(entry, wanted, True):
            return role
    return None


def admin_name_parts(name):''')])
print('server 364 ok')
