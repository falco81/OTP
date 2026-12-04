"""t_fix.py - 1.0.342: the token mail's preview with no sender address set; a read of the SSH server
the root helper did not answer tried again in 30 s and gone once one gets through.

    python3 t_fix.py VERSION
"""
import importlib.util, json, os, shutil, sys, tempfile, time, atexit, threading
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.342'
V = '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r342_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx342', 'api_port': 29962}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.load_config(saved=None)
st = m.Storage(m.open_db())
st.db.make_tables()
m.sealing_key(make=True)

# ==== 1 the preview with no sender address
m.CONFIG.pop('mail_from', None)
for lang in ('cs', 'en'):
    try:
        got = m.text_render(st, 'token_mail', lang)
        ok('1 %s: token mail previewed with no sender address' % lang,
           'JBSW' in got.get('html', '') and got.get('subject'), got.keys())
    except Exception as e:                      # noqa: BLE001
        ok('1 %s: token mail previewed with no sender address' % lang, False, e)
try:
    m.token_mail('a@b.cz', 'bob', {'uri': 'otpauth://totp/x?secret=JBSWY3DPEHPK3PXP', 'secret': 'JBSWY3DPEHPK3PXP',
                                   'issuer': 'OTP', 'digits': 6, 'period': 30}, lang='en')
    ok('1 a mail to be sent with no sender address: still refused', False)
except m.MailError as e:
    ok('1 a mail to be sent with no sender address: still refused', 'no sender address' in str(e))
m.CONFIG['mail_from'] = 'otp@firma.cz'
got = m.text_render(st, 'token_mail', 'en')
ok('1 with a sender address: the preview as before', 'JBSW' in got.get('html', ''))

# ==== 2 a read of sshd not answered: tried again soon, gone once one gets through
calls = []


def ask_busy(a, b, data, wait=60):
    calls.append(data.get('do'))
    raise ValueError('the root helper of this node did not answer in 60 s - busy')


def ask_fine(a, b, data, wait=60):
    calls.append(data.get('do'))
    return {'values': {'port': '22'}, 'there': True}


class Dm(object):
    store = st


def tick():
    before = set(threading.enumerate())
    m.sshd_tick(Dm())
    for t in set(threading.enumerate()) - before:
        t.join(10)


m.root_ask = ask_busy
tick()
now = m.sshd_now(st, m.node_name())
ok('2 a read not answered: said', 'did not answer' in (now.get('error') or '') and now.get('error_read'), now)
m.root_ask = ask_fine
tick()
ok('2 not tried again at once', len(calls) == 1, calls)
m.HOST_WORK['sshd_read'] = time.time() - 31
tick()
now = m.sshd_now(st, m.node_name())
ok('2 tried again after 30 s', len(calls) == 2, calls)
ok('2 a read that got through: the error gone', not now.get('error') and not now.get('error_read'), now)
m.HOST_WORK['sshd_read'] = time.time() - 31
tick()
ok('2 all well: the next read in five minutes, as before', len(calls) == 2, calls)
src = open(V + '/otp.py').read()
ok('3 the helper not answering: said it may be busy', src.count('busy with something else') >= 2)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
