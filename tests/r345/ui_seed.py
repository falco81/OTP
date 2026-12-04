"""ui_seed.py up|down - tokens ui345-* in two domains, a token administrator ui345-tok, the roles as never set.
Its password is made here, kept in /home/claude/run/ui345pw (0600) and never printed."""
import os, secrets, sys
sys.path.insert(0, '/usr/local/lib/otp'); sys.argv = sys.argv[:2]
import otp
otp.load_config(saved=None)
st = otp.Storage(otp.open_db())
tk = otp.Tokens(st)
NAMES = ['ui345-%02d@ui.test' % i for i in range(1, 5)] + ['ui345-%02d@other.test' % i for i in range(5, 7)]
ACC = 'ui345-tok'
PW = '/home/claude/run/ui345pw'
what = sys.argv[1] if len(sys.argv) > 1 else 'up'
for n in NAMES:
    st.token_drop(n)
for r in st.db.rows("SELECT k, v FROM meta WHERE k LIKE 'trash:%'"):
    if '"ui345-' in r['v']:
        st.drop_meta(r['k'])
st.drop_meta(otp.RBAC_META)
otp.RBAC_CACHE.update({'db': None, 'at': 0.0, 'got': None})
if st.account(ACC):
    st.drop_account(ACC)
if what == 'up':
    for i, n in enumerate(NAMES):
        tk.enroll(n, 'ui345', pending=(i == 3), display='UI Roles %02d' % (i + 1))
    pw = 'Ui-' + secrets.token_urlsafe(18) + '-9x'
    fd = os.open(PW, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(pw)
    st.add_account(ACC, 'tokenadmin', pw, note='ui345 test')
elif os.path.exists(PW):
    os.unlink(PW)
print('seeded' if what == 'up' else 'cleaned')
