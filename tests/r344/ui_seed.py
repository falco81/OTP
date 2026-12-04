"""ui_seed.py up|down - tokens ui344-* on the installed otp, a few with flags of the directory."""
import sys, json, time
sys.path.insert(0, '/usr/local/lib/otp'); sys.argv = ['x']
import otp
otp.load_config(saved=None)
st = otp.Storage(otp.open_db())
tk = otp.Tokens(st)
NAMES = ['ui344-%02d@ui.test' % i for i in range(1, 13)]
FLAGS = {NAMES[0]: 'missing', NAMES[1]: 'disabled', NAMES[2]: 'locked pw_expired', NAMES[3]: 'expired',
         NAMES[4]: '', NAMES[5]: ''}
what = sys.argv[1] if len(sys.argv) > 1 else 'up'
for n in NAMES:
    st.token_drop(n)
    st.drop_meta(otp.DIR_STATE + n)
for r in st.db.rows("SELECT k, v FROM meta WHERE k LIKE 'trash:%'"):
    if '"ui344-' in r['v']:
        st.drop_meta(r['k'])
if what == 'up':
    for i, n in enumerate(NAMES):
        tk.enroll(n, 'ui344', pending=(i % 5 == 4), display='UI Tester %02d' % (i + 1))
        if n in FLAGS:
            st.set_meta(otp.DIR_STATE + n, json.dumps({'f': FLAGS[n], 'at': int(time.time()) - 600,
                                                       'since': int(time.time()) - 86400 * 3}))
    st.token_write(NAMES[6], {'failures': 3})
print('seeded' if what == 'up' else 'cleaned')
