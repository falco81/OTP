"""t_fix.py VERSION - 1.0.376, round 5 of the bug hunt (in-process, SQLite, a fake SMTP server on
high ports): a cluster-wide setting saved equal to this node's config.json value is kept for the
other node; an SMTP password, account and greeting with letters outside ASCII; a mail still being
sent is not taken back as stuck and sent twice; an alert mail that cannot be made keeps its "over"
notices; the pages' sources (helpdesk answers, whois switch, polls)."""
import os, sys, json, time, tempfile, socket, threading, types
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.376'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r376-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'otp1', 'report': 1}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


store = m.Storage(m.open_db())
store.db.make_tables()
m.sealing_key(make=True)
m.HA_STORE['store'] = store

# ---- a fake SMTP server ------------------------------------------------------
LOG = []


def serve(delay_data=0):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('127.0.0.1', 0))
    s.listen(5)

    def one(c):
        f = c.makefile('rb')
        w = lambda x: c.sendall(x.encode() + b'\r\n')
        w('220 fake ESMTP')
        indata = False
        for line in f:
            l = line.decode('utf-8', 'replace').rstrip('\r\n')
            if indata:
                if l == '.':
                    indata = False
                    time.sleep(delay_data)
                    w('250 queued')
                    LOG.append('msg')
                continue
            LOG.append(l)
            u = l.upper()
            if u.startswith('EHLO'):
                c.sendall(b'250-fake\r\n250-AUTH PLAIN LOGIN CRAM-MD5\r\n250 SIZE 1000000\r\n')
            elif u.startswith('AUTH PLAIN'):
                import base64
                got = base64.b64decode(l.split()[2]).decode('utf-8')
                LOG.append('plain:' + got.replace('\0', '|'))
                w('235 ok')
            elif u.startswith('AUTH LOGIN'):
                import base64
                LOG.append('login-user:' + base64.b64decode(l.split()[2]).decode('utf-8'))
                w('334 UGFzc3dvcmQ6')
                pw = f.readline().decode().strip()
                LOG.append('login-pw:' + base64.b64decode(pw).decode('utf-8'))
                w('235 ok')
            elif u.startswith('AUTH CRAM-MD5'):
                w('334 PDEyMzQ1QGV4YW1wbGU+')
                f.readline()
                w('235 ok')
            elif u.startswith(('MAIL', 'RCPT', 'RSET', 'NOOP')):
                w('250 ok')
            elif u.startswith('DATA'):
                w('354 go')
                indata = True
            elif u.startswith('QUIT'):
                w('221 bye')
                break
            else:
                w('502 no')
        c.close()

    def loop():
        while True:
            c, _ = s.accept()
            threading.Thread(target=one, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return s.getsockname()[1]


from email.message import EmailMessage  # noqa: E402


def a_msg(subj='x'):
    msg = EmailMessage()
    msg['Subject'] = subj
    msg['From'] = 'otp@example.cz'
    msg['To'] = 'a@example.cz'
    msg.set_content('hi')
    return msg


# 1. a cluster-wide setting saved equal to this node's file value is kept
store.db.run('DELETE FROM settings')


class Dm:
    pass


d = Dm()
d.store = store
d.cluster_nodes = lambda: ['otp1', 'otp2']
d.changed = lambda *a: None
d.reload_all = lambda *a: m.load_config(saved=store.settings_saved())
d.conf_serial = '0'
try:
    m.Daemon.save_settings(d, {'report': 1, 'report_to': 'ops@example.cz'}, by='admin')
except Exception as e:                                   # noqa: BLE001
    ok('1 saved', False, e)
rows = store.settings_saved()
ok('1 report=1 kept as a row for the other node (equal to this node\'s config.json value)',
   rows.get('report') in (1, '1', True), rows)
json.dump({'db_engine': 'sqlite', 'node_name': 'otp2'}, open(D + '/config.json', 'w'))
m.load_config(saved=store.settings_saved())
ok('1 the other node (no file value) sees report on', int(m.CONFIG.get('report') or 0) == 1, m.CONFIG.get('report'))
# the default saved where no file has the key: dropped as before
m.Daemon.save_settings(d, {'report_to': ''}, by='admin')
ok('1 the default with no file having it is dropped as before', 'report_to' not in store.settings_saved(),
   store.settings_saved())
json.dump({'db_engine': 'sqlite', 'node_name': 'otp1'}, open(D + '/config.json', 'w'))
m.load_config(saved=store.settings_saved())

# 2. SMTP with letters outside ASCII
port = serve()
m.CONFIG.update(mail_mode='smtp', smtp_host='127.0.0.1', smtp_port=port, smtp_security='none',
                smtp_auth='plain', smtp_user='jiří', smtp_password=m.seal_secret('heslo-žluťoučký'),
                mail_from='otp@example.cz', smtp_timeout_s=20)
for a in ('plain', 'login', 'auto'):
    m.CONFIG['smtp_auth'] = a
    del LOG[:]
    try:
        m.mail_send(store, a_msg(), ['a@example.cz'])
        sent = True
    except Exception as e:                               # noqa: BLE001
        sent = e
    ok('2 %s with a password and an account outside ASCII sent' % a, sent is True, sent)
    seen = ' '.join(LOG)
    ok('2 %s: the server got them in UTF-8' % a,
       ('plain:|jiří|heslo-žluťoučký' in seen) or ('login-user:jiří' in seen and 'login-pw:heslo-žluťoučký' in seen), seen[:300])
m.CONFIG.update(smtp_auth='plain', smtp_user='otp', smtp_password=m.seal_secret('ascii-pw'))
del LOG[:]
m.mail_send(store, a_msg(), ['a@example.cz'])
ok('2 an ASCII password still goes the old way', 'plain:|otp|ascii-pw' in ' '.join(LOG), LOG[:6])
m.CONFIG.update(smtp_auth='cram-md5', smtp_user='jiří', smtp_password=m.seal_secret('žluť'))
try:
    m.mail_send(store, a_msg(), ['a@example.cz'])
    got = 'sent'
except m.MailError as e:
    got = str(e)
except Exception as e:                                   # noqa: BLE001
    got = 'CRASH %s: %s' % (type(e).__name__, e)
ok('2 CRAM-MD5 outside ASCII: said as a MailError, not a crash', 'outside ASCII' in got, got)
m.CONFIG.update(smtp_auth='none', mail_helo='otp-brno.česko.cz')
del LOG[:]
try:
    m.mail_send(store, a_msg(), ['a@example.cz'])
    got = True
except Exception as e:                                   # noqa: BLE001
    got = e
ok('2 a greeting name outside ASCII sent (IDNA)', got is True, got)
ok('2 the greeting in its IDNA form', any(l.upper().startswith('EHLO XN--') or 'xn--' in l for l in LOG), LOG[:3])
m.CONFIG['mail_helo'] = ''

# 3. a mail still being sent here is not taken back as stuck
port3 = serve(delay_data=6)
m.CONFIG.update(smtp_port=port3, smtp_auth='none', smtp_timeout_s=300)
del LOG[:]
th = threading.Thread(target=lambda: m.mail_deliver(store, a_msg('alert'), ['a@example.cz'], kind='alert'))
th.start()
time.sleep(1.5)
real = m.time
shim = types.SimpleNamespace(**{k: getattr(real, k) for k in dir(real) if not k.startswith('__')})
shim.time = lambda: real.time() + 601
m.time = shim
try:
    m.mailq_tick(store)
    states = [r['state'] for r in m.mailq_all(store)]
finally:
    m.time = real
ok('3 the tick leaves a mail being sent here as sending', 'sending' in states and 'waiting' not in states, states)
m.mailq_tick(store)
th.join(30)
time.sleep(0.5)
ok('3 sent once', LOG.count('msg') == 1, LOG.count('msg'))

# 4. an alert mail that cannot be made keeps its "over" notices
src = open(V + '/otp.py', encoding='utf-8').read()
ok('4 the alert mail made inside a try, put back when it cannot be', "the alert mail could not be made" in src
   and "if msg is not None else {'ok': False}" in src)

# 5. the pages
W = V + '/web/assets/'
hd = open(W + 'helpdesk.js', encoding='utf-8').read()
ad = open(W + 'admin.js', encoding='utf-8').read()
ok('5 helpdesk try/run read the test\'s no', "hdAsk('run'" in hd and "hdAsk('try'" in hd)
ok('5 Kerberos ad read its no', "apiAnswer('kerberos', {action: 'ad'})" in ad)
ok('5 the person icons and My account behind see.whois', ad.count("MAY('see.whois')") >= 3)
ok('5 Try my certificate behind see.whois', "rbacGate(tryb, 'see.whois'" in ad)
ok('5 the four polls one at a time', all(x in ad for x in ('AC.polling', 'SE.polling', 'SK.polling', 'SD.polling')))
ok('5 helpdesk JSON text kept across tabs, numbers shown as saved', 'HD.extraBad' in hd and 'i.onchange' in hd)

print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
