"""t_fix.py - 1.0.368: an administrator of the directory signs in with the role asked of the role's
groups alone (a base search of the account each, in-chain) - not every group of the domain first.
The same role as before in every case; the list of every group kept with the account read after the
sign-in; Kerberos and a certificate sign in by the same; the tools that show the groups unchanged.

    python3 t_fix.py VERSION        (OTP_DIR=folder to load another build)
"""
import importlib.util, json, os, shutil, sys, tempfile, atexit, time
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.368'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r368_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx368', 'api_port': 29968}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
open(D + '/guard.json', 'w').write('{}')
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.CONFIG.update({'db_engine': 'sqlite', 'node_name': 'fx368'})

USER_SID = '01050000000000051500000057040000ae080000050d000051040000'
DU_SID = bytes.fromhex('01050000000000051500000057040000ae080000050d000001020000')
DU = 'CN=Domain Users,CN=Users,DC=corp,DC=loc'
FULL = 'CN=OTP-Admins,OU=Skupiny,OU=Systémové objekty,DC=corp,DC=loc'
TOKEN = 'CN=OTP-Helpdesk (L1),OU=Groups,DC=corp,DC=loc'
READ = 'CN=OTP-Read,OU=Groups,DC=corp,DC=loc'
INNER = 'CN=IT-Lekari\\, provoz,OU=Groups,DC=corp,DC=loc'     # inside OTP-Admins
DEEP = 'CN=IT-Deep,OU=Groups,DC=corp,DC=loc'                    # inside IT-Lekari
ALL_DU = 'CN=Everyone-DU,OU=Groups,DC=corp,DC=loc'               # Domain Users is in it
OTHER = 'CN=Somewhere,OU=Groups,DC=corp,DC=loc'
P_FULL = 'CN=Novak Jan,OU=People,DC=corp,DC=loc'                # in OTP-Admins itself
P_DEEP = 'CN=Deep User,OU=People,DC=corp,DC=loc'                 # IT-Deep > IT-Lekari > OTP-Admins
P_TOKEN = 'CN=Help Desk,OU=People,DC=corp,DC=loc'                # in OTP-Helpdesk (L1)
P_BOTH = 'CN=Both,OU=People,DC=corp,DC=loc'                      # in OTP-Read and OTP-Helpdesk
P_NONE = 'CN=No Groups,OU=People,DC=corp,DC=loc'                 # Domain Users only
CHAIN = {P_FULL: {FULL, OTHER}, P_DEEP: {DEEP, INNER, FULL}, P_TOKEN: {TOKEN}, P_BOTH: {READ, TOKEN},
         P_NONE: set(), DU: {ALL_DU}}
SAM = {'otp-admins': FULL, 'otp-read': READ}


def ber_value(flt, tag):
    i = flt.find(bytes([tag]))
    n = flt[i + 1]
    if n & 0x80:
        k = n & 0x7f
        n = int.from_bytes(flt[i + 2:i + 2 + k], 'big')
        return flt[i + 2 + k:i + 2 + k + n].decode()
    return flt[i + 2:i + 2 + n].decode()


class Link(object):
    def __init__(self, asks):
        self.asks = asks

    def search(self, base, flt, attrs, scope=2, limit=0, paged=False):
        self.asks.append((base, scope, flt))
        if DU_SID in flt:
            return [{'dn': DU, 'attrs': {'cn': ['Domain Users']}}]
        if b'1.2.840.113556.1.4.1941' in flt and scope == 0:          # the new way: the account itself
            attr, value = ber_value(flt, 0x82), ber_value(flt, 0x83)
            assert attr == 'memberOf', attr
            have = {g.lower() for g in CHAIN.get(base, set())}
            return [{'dn': base, 'attrs': {'cn': ['x']}}] if value.lower() in have else []
        if b'1.2.840.113556.1.4.1941' in flt:                          # the old way: the whole domain
            out = set()
            for who in (P_FULL, P_DEEP, P_TOKEN, P_BOTH, P_NONE, DU):
                if who.encode() in flt:
                    out |= CHAIN.get(who, set())
            return [{'dn': g, 'attrs': {'cn': [m.cn_of(g)]}} for g in sorted(out)]
        low = flt.lower()
        if b'samaccountname' in low:
            for k, g in SAM.items():
                if k.encode() in low:
                    return [{'dn': g, 'attrs': {'cn': [m.cn_of(g)], 'sAMAccountName': [k]}}]
            return []
        return []


def directory():
    d = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})
    asks = []
    d.asked = lambda do: do(Link(asks))
    return d, asks


def entry(dn, prim=True):
    return {'dn': dn, 'member_of': sorted(g for g in CHAIN.get(dn, set()) if g not in (INNER, FULL) or dn != P_DEEP),
            'primary_sid': m.primary_group_sid(USER_SID, '513').hex() if prim else '',
            'display': dn.split(',')[0][3:], 'sam': dn.split(',')[0][3:].lower().replace(' ', '')}


# ---- 1. the same role as before, every case --------------------------------------------------
ok('admin_said_ok is there, admin_ask_directory takes groups', hasattr(m, 'admin_said_ok') and
   'groups' in m.admin_ask_directory.__code__.co_varnames)
CONFIGS = [
    {'admin_group_full': FULL, 'admin_group_token': TOKEN, 'admin_group_readonly': READ},
    {'admin_group_full': 'OTP-Admins', 'admin_group_token': TOKEN, 'admin_group_readonly': 'OTP-Read'},
    {'admin_group_full': '', 'admin_group_token': TOKEN, 'admin_group_readonly': ALL_DU},
    {'admin_group_full': DU, 'admin_group_token': '', 'admin_group_readonly': ''},
    {'admin_group_full': INNER, 'admin_group_token': '', 'admin_group_readonly': READ},
    {'admin_group_full': OTHER + '; ' + FULL, 'admin_group_token': '', 'admin_group_readonly': ''},
    {'admin_group_full': FULL.upper(), 'admin_group_token': TOKEN.lower(), 'admin_group_readonly': ''},
    {'admin_group_full': '', 'admin_group_token': '', 'admin_group_readonly': ''},
]
diff, n, domain = [], 0, []
for ci, cfg in enumerate(CONFIGS):
    m.CONFIG.update(cfg)
    for who in (P_FULL, P_DEEP, P_TOKEN, P_BOTH, P_NONE):
        for prim in (True, False):
            d1, _ = directory()
            d2, asks = directory()
            old = m.admin_said_ok(d1, 'x', entry(who, prim), True)
            new = m.admin_said_ok(d2, 'x', entry(who, prim), False)
            n += 1
            if old['role'] != new['role']:
                diff.append((ci, who[:14], prim, old['role'], new['role']))
            if any(a[1] == 2 and b'1941' in a[2] for a in asks):
                domain.append((ci, who[:14]))
ok('the same role as with every group, %d cases (direct, 3 deep, primary group, by name, by DN, '
   'letters\' case, two groups, none)' % n, not diff and n == 80, diff)
ok('...never a search of the whole domain for the chain', not domain, domain)
m.CONFIG.update(CONFIGS[0])
d, asks = directory()
said = m.admin_said_ok(d, 'novak', entry(P_FULL), False)
ok('signing in: the role, no list of groups (None), one base search', said['role'] == 'fulladmin' and
   said['groups'] is None and len([a for a in asks if b'1941' in a[2]]) == 1, (said['role'], said['groups'], asks))
d, asks = directory()
said = m.admin_said_ok(d, 'novak', entry(P_FULL), True)
ok('a tool that shows them: every group, as before', said['groups'] == ['Domain Users', 'Everyone-DU', 'OTP-Admins', 'Somewhere'],
   said['groups'])
d, _ = directory()
ok('in none: no role (refused, as before)', m.admin_said_ok(d, 'x', entry(P_NONE), False)['role'] is None)
d, _ = directory()
ok('the order: full administrator before the token administrator', m.admin_said_ok(d, 'x', entry(P_BOTH), False)['role'] == 'tokenadmin')
m.CONFIG.update({'admin_group_full': READ, 'admin_group_token': TOKEN, 'admin_group_readonly': ''})
d, _ = directory()
ok('...in both role groups: the higher one', m.admin_said_ok(d, 'x', entry(P_BOTH), False)['role'] == 'fulladmin')
m.CONFIG.update(CONFIGS[0])

d = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})
def gone(do):
    raise m.LdapUnreachable('no answer')
d.asked = gone
try:
    m.admin_said_ok(d, 'x', entry(P_FULL), False)
    ok('the directory gone: raised (503 above), never a role', False)
except m.LdapUnreachable:
    ok('the directory gone: LdapUnreachable (503 above), never a role', True)
except m.ApiError as e:
    # 1.0.372: said as the 503 itself, where it escaped the sign-in as a 500
    ok('the directory gone: a 503, never a role', getattr(e, 'status', None) == 503, getattr(e, 'status', None))

# ---- 2. the list of every group, after the sign-in -------------------------------------------
store = m.Storage(m.open_db())
store.db.make_tables()
m.sealing_key(make=True)
store.add_account('novak', 'fulladmin', None, source='directory', note='t', display='Novak', dn=P_FULL, groups='old')
d, _ = directory()
m.admin_groups_later(store, d, 'novak', entry(P_FULL))
for _ in range(50):
    if store.account('novak').get('group_list') != 'old':
        break
    time.sleep(0.1)
ok('read after the sign-in, in the background: the list kept with the account',
   store.account('novak').get('group_list') == 'Domain Users; Everyone-DU; OTP-Admins; Somewhere',
   store.account('novak').get('group_list'))
ok('...the role and the rest of the account as they were', store.account('novak').get('role') == 'fulladmin'
   and store.account('novak').get('dn') == P_FULL)
store.add_account('other', 'readonly', None, source='directory', note='t', display='O', dn=P_TOKEN, groups='kept')
d, _ = directory()
m.admin_groups_later(store, d, 'other', entry(P_FULL))
time.sleep(1.5)
ok('another account under the name now (its DN another): left as it was', store.account('other').get('group_list') == 'kept')
d = m.Directory({'name': 'ad', 'hosts': 'x', 'base': 'DC=corp,DC=loc'})
d.asked = gone
store.set_account('novak', group_list='before')
m.admin_groups_later(store, d, 'novak', entry(P_FULL))
time.sleep(1.5)
ok('the directory not answering: the list left as it was, nothing raised', store.account('novak').get('group_list') == 'before')
d, _ = directory()
m.admin_groups_later(store, d, 'late', entry(P_DEEP))
time.sleep(3)
store.add_account('late', 'fulladmin', None, source='directory', note='t', display='Late', dn=P_DEEP, groups='')
for _ in range(60):
    if store.account('late').get('group_list'):
        break
    time.sleep(0.2)
ok('the account made a moment later (by the other node): filled once it is there',
   'IT-Deep' in str(store.account('late').get('group_list')) and 'OTP-Admins' in str(store.account('late').get('group_list')),
   store.account('late').get('group_list'))
ok('...one at a time per account: none left running', not m.ADMIN_GROUPS_LATER, m.ADMIN_GROUPS_LATER)

# ---- 3. who asks how -------------------------------------------------------------------------
src = open(V + '/otp.py').read()
ok('a sign-in (password, Kerberos, certificate): the role alone',
   'said = admin_ask_directory(h, name, password, proven=proven, groups=False)' in src)
ok('Kerberos signing in: the role alone', 'principal, user, said = krb_who(h, token, groups=False)' in src)
ok('a certificate signing in: the role alone', 'f, said = cert_who(h, pem, groups=False)' in src)
ok('"Try my browser\'s ticket": every group, as before', 'principal, user, said = krb_who(h, _krb_token_of(h.body()))' in src)
ok('"Try a sign-in" and the certificate\'s test: every group, as before',
   "said = admin_ask_directory(h, user, str(b.get('password') or ''))" in src and
   "f, said = cert_who(h, str(b.get('cert') or ''))" in src)
ok('the list read after: on each of the three ways an account is kept', src.count('admin_groups_later(h.store, ') == 3)
ok('nothing else of the certificate\'s checks changed (SID, strong mapping)',
   "raise CertError('the certificate is of another account: its SID is %s, %s\\'s is %s'" in src)

# ---- 4. the time: a hundred sign-ins - one base search each, no domain search ---------------
d, asks = directory()
for i in range(100):
    dn = 'CN=U%d,OU=People,DC=corp,DC=loc' % i
    CHAIN[dn] = {FULL}
    m.admin_said_ok(d, 'u%d' % i, entry(dn), False)
ok('100 sign-ins: one base search each for the role (the primary group not needed)',
   len([a for a in asks if b'1941' in a[2]]) == 100 and all(a[1] == 0 for a in asks if b'1941' in a[2]), len(asks))

print('ALL %d / %d' % (sum(R), len(R)))
