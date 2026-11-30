"""t_fix.py - 1.0.340: Names from the directory takes the name as the directory has it now (pressed
by hand), the hourly fill only names tokens without one; Settings - Accounts: the groups and what
each may do right under the groups picked from the directory.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, sys, tempfile, atexit
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.340'
V = '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r340_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx340', 'api_port': 29962}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
st = m.Storage(m.open_db()); st.db.make_tables(); m.sealing_key(make=True)

# ==== 1 Names from the directory
st.directory_save({'name': 'AD', 'hosts': 'dc.example', 'base': 'DC=vcloud,DC=local'}, 'test')
st.realm_save({'name': 'V', 'suffix': 'vcloud.local', 'directory': 'AD', 'lookup': 'upn'}, 'test')
tk = m.Tokens(st)
for n in ('albrechj@vcloud.local', 'bantj@vcloud.local', 'novak@vcloud.local', 'gone@vcloud.local'):
    tk.enroll(n, 'test')
st.db.run("UPDATE tokens SET display = ? WHERE name = ?", ('albrechj', 'albrechj@vcloud.local'))
st.db.run("UPDATE tokens SET display = ? WHERE name = ?", ('Jaroslav Bant', 'bantj@vcloud.local'))
st.db.run("UPDATE tokens SET display = '' WHERE name IN (?, ?)", ('novak@vcloud.local', 'gone@vcloud.local'))
AD = {'albrechj@vcloud.local': 'Jiri Albrecht', 'bantj@vcloud.local': 'Jaroslav Bant',
      'novak@vcloud.local': 'Jan Novak'}
asked = []


class FakeAD(object):
    name = 'AD'

    def find_user(self, name, how):
        asked.append(name)
        return {'display': AD[name]} if name in AD else None


class FakeD(object):
    pass


d = FakeD()
d.store = st
d.dirs = {'ad': FakeAD()}
fill = m.Daemon.fill_names


def shown(n):
    return st.db.row('SELECT display FROM tokens WHERE name = ?', (n,))['display']


# the hourly fill, as before: only tokens without a name asked
got = fill(d, limit=100)
ok('hourly: only those without a name asked', sorted(asked) == ['gone@vcloud.local', 'novak@vcloud.local'], asked)
ok('hourly: the one without a name named', shown('novak@vcloud.local') == 'Jan Novak' and got['filled'] == 1, got)
ok('hourly: a name changed in the directory left as it was', shown('albrechj@vcloud.local') == 'albrechj')

# pressed by hand: every token, as the directory has it now
AD['novak@vcloud.local'] = 'Jan Novak-Svoboda'
st.db.run("UPDATE tokens SET display = '' WHERE name = ?", ('gone@vcloud.local',))
del asked[:]
got = fill(d, by='admin', refresh=True)
ok('by hand: every token asked', sorted(asked) == sorted(['albrechj@vcloud.local', 'bantj@vcloud.local',
                                                           'novak@vcloud.local', 'gone@vcloud.local']), asked)
ok('by hand: the name changed in the directory taken', shown('albrechj@vcloud.local') == 'Jiri Albrecht')
ok('by hand: a surname changed taken', shown('novak@vcloud.local') == 'Jan Novak-Svoboda')
ok('by hand: one the same left', shown('bantj@vcloud.local') == 'Jaroslav Bant')
ok('by hand: one not in the directory left as it was', shown('gone@vcloud.local') == '')
ok('by hand: counted - 2 renamed, 0 named, 1 not found',
   got['renamed'] == 2 and got['filled'] == 0 and got['not_found'] == 1, got)
ev = st.db.rows("SELECT * FROM events WHERE words LIKE 'names from the directory:%' ORDER BY id DESC LIMIT 1")
ok('by hand: said in the events, with the renamed', ev and '2 renamed as the directory has it now' in
   str(ev[0].get('words')), ev)

# changed on the other node meanwhile: not written over
AD['bantj@vcloud.local'] = 'Jaroslav Bant Jr'
real = FakeAD.find_user


def meanwhile(self, name, how):
    if name == 'bantj@vcloud.local':
        st.db.run("UPDATE tokens SET display = ? WHERE name = ?", ('typed meanwhile', name))
    return real(self, name, how)


FakeAD.find_user = meanwhile
got = fill(d, by='admin', refresh=True)
FakeAD.find_user = real
ok('by hand: a name changed meanwhile not written over', shown('bantj@vcloud.local') == 'typed meanwhile', got)

# ==== 2 the API and the pages
src = open(V + '/otp.py').read()
i = src.index("if act == 'fill_names':")
ok('the API asks every token', 'fill_names(by=who, refresh=True)' in src[i:i + 300])
ok('the API says how many renamed', "got['renamed']" in src[i:i + 700])
ix = open(V + '/web/admin/index.php').read()
a, g, k = (ix.index('<div id="sect-people"></div>'), ix.index('The groups, and what each one may do'),
           ix.index('<h2>Signing in with Windows (Kerberos)</h2>'))
ok('the groups card right under the groups picked from the directory', a < g < k, (a, g, k))
ok('the groups card there once', ix.count('The groups, and what each one may do') == 1)
ok('the button says it renames', 'a name changed there is changed here too' in ix)
js = open(V + '/web/assets/admin.js').read()
ok('a rename shown as good', '(d.filled || d.renamed)' in js)
cs = json.load(open(V + '/web/lang/cs.json'))
blob = json.dumps(cs, ensure_ascii=False)
ok('Czech: the new message', 'přejmenován' in blob)
print('ALL %d / %d' % (sum(R), len(R)))
