"""1.0.373: a realm's suffixes - two accounts of one name under two aliases mapped to one token
(novak@dpmo.local and novak@legacy.cz, both to novak@dpmo.cz while nobody holds that UPN): every
spelling of the token's name asked, not only the main suffix's."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('70_radius_server.py', [(
"""    def alias_clash(ad, typed, tname, entry, raise_gone=False):""",
"""    def alias_clash(ad, typed, tname, entry, raise_gone=False, realm=None):"""),
(
"""        if not tname or norm_name(tname) == norm_name(typed):
            return ''
        try:
            # Kept under the bare name: that is an account name to a realm of plain names.
            other = ad.find_user(tname, 'upn' if '@' in str(tname) else 'sam')""",
"""        if not tname:
            return ''
        # Every spelling of the token's name under the realm's suffixes (1.0.373): with nobody
        # holding novak@dpmo.cz, novak@dpmo.local and novak@legacy.cz - two people - both came to
        # the token novak@dpmo.cz, and either signed in as the other with their own phone.
        names = [tname]
        if realm and '@' in str(tname) and realm.get('aliases') and realm.get('token_name') != 'bare':
            names = realm_names(tname, realm)
        names = [n for n in names if norm_name(n) != norm_name(typed)]
        for n in names:
            said = Authenticator._alias_clash_one(ad, typed, n, entry, raise_gone)
            if said:
                return said
        return ''

    @staticmethod
    def _alias_clash_one(ad, typed, tname, entry, raise_gone):
        try:
            # Kept under the bare name: that is an account name to a realm of plain names.
            other = ad.find_user(tname, 'upn' if '@' in str(tname) else 'sam')"""),
(
"""                clash = self.alias_clash(ad, d.user, d.token_name, entry, raise_gone=True)""",
"""                clash = self.alias_clash(ad, d.user, d.token_name, entry, raise_gone=True, realm=realm)"""),
])
sub('90_api.py', [(
"""                clash = Authenticator.alias_clash(ad, name, main, entry or {})""",
"""                clash = Authenticator.alias_clash(ad, name, main, entry or {}, realm=r_of)"""),
(
"""        clash = Authenticator.alias_clash(ad, full, tname, entry, raise_gone=True)""",
"""        clash = Authenticator.alias_clash(ad, full, tname, entry, raise_gone=True, realm=realm)"""),
])
sub('95_cli.py', [(
"""                        clash = Authenticator.alias_clash(ad, norm_name(args.enroll), main, entry or {})""",
"""                        clash = Authenticator.alias_clash(ad, norm_name(args.enroll), main, entry or {},
                                                          realm=r_of)"""),
])
print('alias 373 ok')
