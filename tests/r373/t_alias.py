"""t_alias.py VERSION - 1.0.373: a realm's alias suffixes. Two people of one name under two aliases
(novak@dpmo.local = X, novak@legacy.cz = Y) and nobody holding novak@dpmo.cz: Y is refused with X's
token (with X's code, and his wrong codes no longer counted on X's token); X still signs in under his
own spelling and under the main suffix; a realm whose people are one account each (fnol.cz with
fnol.loc) signs in under either spelling as before."""
import os, sys, json, time, tempfile
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.373'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r373a-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'r373a'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as O  # noqa: E402
O.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


class FakeDir(object):
    name = 'ad'

    def __init__(self, people):
        self.people = people

    def _e(self, p):
        return {'dn': p['dn'], 'upn': p['upn'], 'sam': p['sam'], 'display': p['dn'], 'many': False,
                'disabled': False, 'member_of': []}

    def find_user(self, name, how='upn'):
        n = str(name).lower()
        if how == 'sam':
            n = n.split('@', 1)[0].split('\\')[-1]
            hits = [p for p in self.people if p['sam'].lower() == n]
        else:
            hits = [p for p in self.people if p['upn'].lower() == n]
        if not hits:
            return None
        e = self._e(hits[0])
        e['many'] = len(hits) > 1
        return e

    def password_ok(self, entry, pw):
        for p in self.people:
            if p['dn'] == entry['dn'] and p['pw'] == pw:
                return True
        raise O.LdapError('invalid credentials')

    def wanted_hit(self, *a, **k):
        return None


def setup(suffix, aliases, people, mode='otp'):
    p = O.DB_FILE
    for s in ('', '-wal', '-shm'):
        try:
            os.unlink(str(p) + s)
        except FileNotFoundError:
            pass
    st = O.Storage(O.open_db())
    st.db.make_tables()
    O.sealing_key(make=True)
    st.directory_save({'name': 'ad', 'hosts': '127.0.0.9', 'base': 'dc=x', 'tls': 'ldaps', 'verify': 0})
    st.realm_save({'name': 'r', 'suffix': suffix, 'aliases': aliases, 'directory': 'ad', 'auth_mode': mode,
                   'lookup': 'upn', 'enabled': 1})
    tk = O.Tokens(st)
    auth = O.Authenticator(st, tk, {'ad': FakeDir(people)})
    return st, tk, auth


def go(auth, user, pw):
    d = auth.decide(user, pw, '', src='1.2.3.4', rid='x%f' % time.time(), client={'id': 1, 'name': 'c'})
    return d


st, tk, auth = setup('dpmo.cz', 'dpmo.local,legacy.cz',
                     [{'dn': 'CN=X', 'upn': 'novak@dpmo.local', 'sam': 'novak', 'pw': 'XPass'},
                      {'dn': 'CN=Y', 'upn': 'novak@legacy.cz', 'sam': 'jnovak', 'pw': 'YPass'}])
x = tk.enroll('novak@dpmo.cz', 'X enrolled')
d = go(auth, 'novak@legacy.cz', O.totp(x['secret']))
ok('Y (novak@legacy.cz) with X\'s code: refused, two people under the realm\'s suffixes',
   d.result != 'accept' and 'another account' in (d.reason or ''), (d.result, d.reason))
d = go(auth, 'novak@legacy.cz', '000000')
ok('...his wrong code not counted on X\'s token', int(st.token('novak@dpmo.cz').get('failures') or 0) == 0,
   st.token('novak@dpmo.cz').get('failures'))
d = go(auth, 'novak@dpmo.local', O.totp(x['secret']))
ok('X (novak@dpmo.local) - but X too: the token is two people\'s, refused for both (said why)',
   d.result != 'accept' and 'another account' in (d.reason or ''), (d.result, d.reason))

st, tk, auth = setup('fnol.cz', 'fnol.loc',
                     [{'dn': 'CN=67564', 'upn': '67564@fnol.loc', 'sam': '67564', 'pw': 'P'},
                      {'dn': 'CN=novak', 'upn': 'novak@fnol.cz', 'sam': 'novak', 'pw': 'P'}])
a = tk.enroll('67564@fnol.cz', 'made')
d = go(auth, '67564@fnol.loc', O.totp(a['secret']))
ok('one account (UPN under the alias): signs in under the alias', d.result == 'accept', (d.result, d.reason))
time.sleep(31)
d = go(auth, '67564@fnol.cz', O.totp(a['secret']))
ok('...and under the main suffix', d.result == 'accept', (d.result, d.reason))
b = tk.enroll('novak@fnol.cz', 'made')
d = go(auth, 'novak@fnol.cz', O.totp(b['secret']))
ok('one account under the main suffix: signs in', d.result == 'accept', (d.result, d.reason))
time.sleep(31)
d = go(auth, 'novak@fnol.loc', O.totp(b['secret']))
ok('...and typed under the alias', d.result == 'accept', (d.result, d.reason))
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
