"""t_fix.py - 1.0.364: a realm's groups asked one by one, by the account itself (a base search with
the in-chain rule on memberOf) - not by a search of the whole domain for all its groups.
The built otp.py loaded as a module; the directory a stand-in that answers as AD would.

    python3 t_fix.py VERSION        (OTP_DIR=folder to load another build)
"""
import importlib.util, json, os, shutil, sys, tempfile, atexit, time
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.364'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r364_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx364', 'api_port': 29964}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)

USER_SID = '01050000000000051500000057040000ae080000050d000051040000'
DU_SID = bytes.fromhex('01050000000000051500000057040000ae080000050d000001020000')
DU = 'CN=Domain Users,CN=Users,DC=corp,DC=loc'
VPN = 'CN=AnyConnect,OU=Cisco AnyConnect VPN,OU=Skupiny,OU=Systémové objekty,DC=corp,DC=loc'
INNER = 'CN=VPN-Lekari,OU=Skupiny,DC=corp,DC=loc'          # inside VPN
VDI = 'CN=VDI-ExternalAccess,OU=Groups,DC=corp,DC=loc'
ALL_DU = 'CN=Everyone-DU,OU=Groups,DC=corp,DC=loc'          # has Domain Users in it
OTHER = 'CN=Somewhere,OU=Groups,DC=corp,DC=loc'
DIRECT = 'CN=Křivinka Jan\\, MUDr.,OU=2IK,DC=corp,DC=loc'   # in AnyConnect itself
NESTED = 'CN=Nested User,OU=People,DC=corp,DC=loc'          # in VPN-Lekari, which is in AnyConnect
NOBODY = 'CN=No Groups,OU=People,DC=corp,DC=loc'            # only Domain Users

# Who is in what, the chain worked out as AD does (lower-case DNs).
CHAIN = {DIRECT: {VPN}, NESTED: {INNER, VPN}, NOBODY: set(), DU: {ALL_DU}}
SAM = {'anyconnect': VPN, 'vdi-externalaccess': VDI}


def ber_value(flt):
    """The value of an extensible match (tag 0x83) and its attribute (0x82), from the bytes."""
    def take(tag):
        i = flt.find(bytes([tag]))
        n = flt[i + 1]
        if n & 0x80:
            k = n & 0x7f
            n = int.from_bytes(flt[i + 2:i + 2 + k], 'big')
            return flt[i + 2 + k:i + 2 + k + n].decode()
        return flt[i + 2:i + 2 + n].decode()
    return take(0x82), take(0x83)


class Link(object):
    def __init__(self, asks):
        self.asks = asks

    def search(self, base, flt, attrs, scope=2, limit=0, paged=False):
        self.asks.append((base, scope, flt))
        if DU_SID in flt:
            return [{'dn': DU, 'attrs': {'cn': ['Domain Users']}}]
        if b'1.2.840.113556.1.4.1941' in flt and scope == 0:
            attr, value = ber_value(flt)
            assert attr == 'memberOf', attr
            have = {g.lower() for g in CHAIN.get(base, set())}
            return [{'dn': base, 'attrs': {'cn': ['x']}}] if value.lower() in have else []
        if b'sAMAccountName' in flt or b'samaccountname' in flt.lower():
            for k, g in SAM.items():
                if k.encode() in flt.lower():
                    return [{'dn': g, 'attrs': {'cn': [m.cn_of(g)]}}]
            return []
        if b'1.2.840.113556.1.4.1941' in flt:             # the old way: the whole domain
            raise AssertionError('the whole domain searched: %r' % flt[:60])
        return []


def directory():
    d = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})
    asks = []
    d.asked = lambda do: do(Link(asks))
    return d, asks


def entry(dn, prim=True):
    return {'dn': dn, 'member_of': [INNER] if dn == NESTED else sorted(CHAIN.get(dn, set())),
            'primary_sid': m.primary_group_sid(USER_SID, '513').hex() if prim else ''}


W = [{'group': VPN, 'reply': 'a'}, {'group': VDI, 'reply': 'b'}]

ok('Directory has wanted_hit and in_group', hasattr(m.Directory, 'wanted_hit') and hasattr(m.Directory, 'in_group'))

# 1 a member of AnyConnect itself: one base search of the account, nothing of the whole domain
d, asks = directory()
hit = d.wanted_hit(entry(DIRECT), W, True)
ok('in AnyConnect itself: AnyConnect, the first of the realm', hit is W[0], hit)
ok('... asked once, a base search of the account', len(asks) == 1 and asks[0][0] == DIRECT and asks[0][1] == 0, asks)
d.wanted_hit(entry(DIRECT), W, True)
ok('... kept a minute: not asked again', len(asks) == 1, asks)

# 2 nested: in a group inside AnyConnect
d, asks = directory()
ok('in a group inside AnyConnect: AnyConnect', d.wanted_hit(entry(NESTED), W, True) is W[0])
ok('... nested off: memberOf alone - not let in, nothing asked of the chain',
   d.wanted_hit(entry(NESTED, prim=False), W, False) is None
   and not any(b'1941' in a[2] for a in asks[1:]), asks)

# 3 in none: refused; the primary group asked once, its chain looked at
d, asks = directory()
ok('in none: None', d.wanted_hit(entry(NOBODY), W, True) is None)
ok('... no search of the whole domain (scope 2) for the chain', not any(a[1] == 2 and b'1941' in a[2] for a in asks), asks)

# 4 the primary group: a group with Domain Users in it, and Domain Users named itself
d, asks = directory()
ok('a group with Domain Users in it lets in by the primary group',
   d.wanted_hit(entry(NOBODY), [{'group': ALL_DU}], True) == {'group': ALL_DU})
ok('Domain Users itself named', d.wanted_hit(entry(NOBODY), [{'group': DU}], True) == {'group': DU})
d, asks = directory()
ok('... and not without a primary group (not AD)', d.wanted_hit(entry(NOBODY, prim=False), [{'group': DU}], True) is None)

# 5 the realm's order: the first one wins, as before
d, _ = directory()
CHAIN[DIRECT] = {VPN, VDI}
ok('in both: the first in the realm\'s order', d.wanted_hit(entry(DIRECT), W, True) is W[0])
d, _ = directory()
ok('... the other order: the other one', d.wanted_hit(entry(DIRECT), [W[1], W[0]], True) is W[1])
CHAIN[DIRECT] = {VPN}

# 6 a group named without its place: the one group group_dns says it is
d, _ = directory()
ok('a name alone (sAMAccountName): that group', d.wanted_hit(entry(DIRECT), [{'group': 'AnyConnect'}], True) == {'group': 'AnyConnect'})
ok('a name nobody has: no match', d.wanted_hit(entry(DIRECT), [{'group': 'NoSuchGroup'}], True) is None)

# 7 the same answer as the old way (groups_of + group_matches) for every account and list
def old_way(e, wanted, nested):
    have = [(g, m.cn_of(g)) for g in CHAIN.get(e['dn'], set())]
    if e.get('primary_sid'):
        have.append((DU, 'Domain Users'))
        have += [(g, m.cn_of(g)) for g in CHAIN[DU]]
    if not nested:
        have = [(g, m.cn_of(g)) for g in e['member_of']] + ([(DU, 'Domain Users')] if e.get('primary_sid') else [])
    return m.group_matches(wanted, have, None)
same = []
for who in (DIRECT, NESTED, NOBODY):
    for wl in (W, [W[1]], [{'group': ALL_DU}], [{'group': OTHER}], [{'group': DU}, W[0]]):
        for nested in (True, False):
            d, _ = directory()
            e = entry(who)
            same.append((who[:12], nested, d.wanted_hit(e, wl, nested) == old_way(e, wl, nested)))
ok('the same answer as groups_of + group_matches, every case', all(x[2] for x in same), [x for x in same if not x[2]])

# 8 the directory not answering: said as before (LdapUnreachable), never "not a member"
d = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})
def gone(do):
    raise m.LdapUnreachable('no answer')
d.asked = gone
try:
    d.wanted_hit(entry(DIRECT), W, True)
    ok('the directory gone: raised', False)
except m.LdapUnreachable:
    ok('the directory gone: LdapUnreachable, as before', True)

# 9 the RADIUS path and the admin role use it; old stand-ins without it still work
src = open(V + '/otp.py').read()
ok('RADIUS: the realm\'s groups by wanted_hit', "ad.wanted_hit(entry, wanted, bool(realm.get('nested', 1)))" in src)
ok('the admin role looked at again by the role groups alone', 'role = admin_role_of(ad, entry)' in src)
class Old(object):
    def groups_of(self, entry, nested=True):
        return [(VPN, 'AnyConnect')]
m.CONFIG['admin_group_full'] = VPN
ok('admin_role_of: a stand-in with groups_of alone still answered', m.admin_role_of(Old(), entry(DIRECT)) == 'fulladmin')
d, asks = directory()
ok('admin_role_of: full administrator by AnyConnect, one base search', m.admin_role_of(d, entry(DIRECT)) == 'fulladmin'
   and all(a[1] == 0 for a in asks if b'1941' in a[2]), asks)

# 10 the time: a thousand sign-ins of different people - a base search each, no domain search
d, asks = directory()
t = time.time()
for i in range(1000):
    CHAIN['CN=U%d,OU=People,DC=corp,DC=loc' % i] = {VPN}
    d.wanted_hit(entry('CN=U%d,OU=People,DC=corp,DC=loc' % i), W, True)
ok('1000 people: one search each, all base', len(asks) == 1000 and all(a[1] == 0 for a in asks), len(asks))

print('ALL %d / %d' % (sum(R), len(R)))
