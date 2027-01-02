"""t_fix.py VERSION - 1.0.380: a certificate whose line breaks were lost (as a one-line field of the
page left it: "-----BEGIN CERTIFICATE-----MIIB...") put right wherever it is kept and used; one that
cannot be read refused with words that say what to do; a real TLS connection to a server whose
authority is kept with its lines joined; the page's tall fields = the server's."""
import os, re, sys, json, time, ssl, socket, tempfile, threading, subprocess
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.380'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r380-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'otp1'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


def run(*a):
    subprocess.run(a, check=True, capture_output=True)


# a CA, a server certificate for localhost from it, a second CA
run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', D + '/ca.key', '-out', D + '/ca.pem',
    '-days', '30', '-subj', '/CN=test ca', '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign')
run('openssl', 'req', '-newkey', 'rsa:2048', '-nodes', '-keyout', D + '/srv.key', '-out', D + '/srv.csr', '-subj', '/CN=localhost')
open(D + '/ext', 'w').write('subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n')
run('openssl', 'x509', '-req', '-in', D + '/srv.csr', '-CA', D + '/ca.pem', '-CAkey', D + '/ca.key', '-CAcreateserial',
    '-out', D + '/srv.pem', '-days', '30', '-extfile', D + '/ext')
run('openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', D + '/ca2.key', '-out', D + '/ca2.pem',
    '-days', '30', '-subj', '/CN=other ca')
CA = open(D + '/ca.pem').read()
CA2 = open(D + '/ca2.pem').read()

# ---- pem_fix --------------------------------------------------------------------------------------
ok('a good PEM comes back the same, line for line', m.pem_fix(CA).strip() == CA.strip())
forms = {
    'the line breaks lost (the case seen: -----BEGIN CERTIFICATE-----MIIB...)': CA.replace('\n', ''),
    'spaces for line breaks': CA.replace('\n', ' '),
    'indented lines': '\n'.join('    ' + l for l in CA.split('\n')),
    'a literal backslash-n': CA.replace('\n', '\\n'),
    'CRLF': CA.replace('\n', '\r\n'),
    'tabs and blank lines': CA.replace('\n', '\n\t\n'),
    'two authorities joined on one line': (CA + CA2).replace('\n', ''),
}
for what, bad in forms.items():
    fixed = m.pem_fix(bad)
    ok('%s: put right, TLS reads it' % what, m.pem_readable(fixed) == '', m.pem_readable(fixed))
ok('...the case seen gives exactly the original', m.pem_fix(CA.replace('\n', '')).strip() == CA.strip())
ok('...two joined: both kept', m.pem_fix((CA + CA2).replace('\n', '')).count('BEGIN CERTIFICATE') == 2)
ok('text without a PEM block: as it came', m.pem_fix('hello world') == 'hello world' and m.pem_fix('') == '')
ok('a broken one still says why it cannot be read', m.pem_readable('-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n') != '')
ok('...and the joined one before the fix cannot (the error seen)', 'no start line' in m.pem_readable(CA.replace('\n', '')), m.pem_readable(CA.replace('\n', '')))

# ---- kept: check_setting ----------------------------------------------------------------------------
for key in m.PEM_SETTINGS:
    got = m.check_setting(key, CA.replace('\n', ''))
    ok('%s saved with its line breaks lost: kept put right' % key, got.strip() == CA.strip(), got[:80])
try:
    m.check_setting('isemon_ca', '-----BEGIN CERTIFICATE-----\nnot base64 at all!\n-----END CERTIFICATE-----')
    ok('a certificate that cannot be read: refused', False)
except m.BadSetting as e:
    ok('a certificate that cannot be read: refused, saying to paste it again as it is', 'paste it again' in str(e), e)
try:
    m.check_setting('siem_ca', 'just text')
    ok('not a PEM: refused', False)
except m.BadSetting as e:
    ok('not a PEM: refused', 'PEM' in str(e), e)
ok('empty: still allowed (the system\'s authorities)', m.check_setting('isemon_ca', '') == '')
ok('a good PEM saved as it is', m.check_setting('isemon_ca', CA).strip() == CA.strip())

# ---- used: a real TLS connection, the authority kept with its lines joined ---------------------------
srv = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
srv.load_cert_chain(D + '/srv.pem', D + '/srv.key')
ls = socket.socket()
ls.bind(('127.0.0.1', 0))
ls.listen(5)
port = ls.getsockname()[1]


def serve():
    for _ in range(4):
        try:
            c, _a = ls.accept()
            t = srv.wrap_socket(c, server_side=True)
            t.sendall(b'hi')
            t.close()
        except Exception:                               # noqa: BLE001
            pass


threading.Thread(target=serve, daemon=True).start()


def connect(ctx):
    s = socket.create_connection(('127.0.0.1', port), timeout=5)
    t = ctx.wrap_socket(s, server_hostname='localhost')
    got = t.recv(2)
    t.close()
    return got


m.CONFIG['isemon_ca'] = CA.replace('\n', '')           # kept so before 1.0.380 (the node of the case)
m.CONFIG['isemon_verify'] = 1
m.CONFIG['isemon_mtls'] = 0
try:
    ok('isemon over TLS with the authority kept joined: connects, the certificate checked', connect(m.isemon_tls_ctx()) == b'hi')
except Exception as e:                                  # noqa: BLE001
    ok('isemon over TLS with the authority kept joined: connects, the certificate checked', False, e)
m.CONFIG['isemon_ca'] = CA2.replace('\n', '')
try:
    connect(m.isemon_tls_ctx())
    ok('another authority: still refused (checking not weakened)', False)
except ssl.SSLCertVerificationError:
    ok('another authority: still refused (checking not weakened)', True)
except Exception as e:                                  # noqa: BLE001
    ok('another authority: still refused (checking not weakened)', False, e)
store = m.Storage(m.open_db())
store.db.make_tables()
pr = m.isemon_tls_probe(store, '127.0.0.1', port, CA.replace('\n', ''), True, False)
ok('the "Try" of the dialog with a joined authority: goes through', pr.get('ok') is not False and all(s['ok'] for s in pr['steps']), pr['steps'])

# ---- every place that reads an authority puts it right first -------------------------------------
src = open(V + '/otp.py').read()
for what, rx in (('isemon', r"pem_fix\(str\(CONFIG\.get\('isemon_ca'\)"), ('SIEM', r"pem_fix\(str\(CONFIG\.get\('siem_ca'\)"),
                 ('ACME', r"pem_fix\(str\(CONFIG\.get\('acme_ca_pem'\)"), ('mail', r"pem_fix\(mail_ca_pem\(store\)\)"),
                 ('Jira', r"pem_fix\(str\(self\.c\.get\('ca_pem'\)"), ('directory (LDAP)', r"self\.ca_pem = pem_fix\(")):
    ok('%s puts its authority right before TLS reads it' % what, re.search(rx, src))
ok('the isemon dialog refuses a given authority that cannot be read', "isemon\\'s authority cannot be read" in src)

# ---- the page: every tall setting of the server is a box of many lines -------------------------------
js = open(V + '/web/assets/admin.js').read()
tall = set(re.findall(r'(\w+): 1', re.search(r'var TALL = \{(.*?)\};', js, re.S).group(1)))
ok('the page\'s tall fields hold every one of the server\'s (%d)' % len(m.SETTING_TALL), set(m.SETTING_TALL) <= tall, set(m.SETTING_TALL) - tall)
ok('the certificates in monospace, 5 lines', "TALL_PEM[s.key] ? 5 : 2" in js)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
