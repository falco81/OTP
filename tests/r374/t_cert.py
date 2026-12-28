"""t_cert.py VERSION - 1.0.374: with OCSP off, an issuing authority revoked by the one above it is
refused even when an authority above names no CRL (openssl's -crl_check looked at the person's
certificate alone); a chain where nothing is revoked still signs in. Root -> int (no CDP) -> B
(CDP: A's CRL) -> leaf3, the real cert_check with the CRLs handed in."""
import os, sys, json, runpy, tempfile
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.374'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r374c-')
# The PKI made afresh each run (1.0.377): the files of pki/ held CRLs good for 7 days only.
import subprocess
P = subprocess.run([sys.executable, os.path.dirname(os.path.abspath(__file__)) + '/mkpki.py', D + '/pki'],
                   capture_output=True, text=True, check=True).stdout.strip() + '/'
os.environ['OTP_STATE'] = D
os.environ['OTP_CONFIG'] = D + '/config.json'
json.dump({'db_engine': 'sqlite', 'node_name': 'r374'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
g = runpy.run_path(V + '/otp.py', run_name='otp_test')
rd = lambda f: open(P + f).read()
cas = [rd('root.pem'), rd('int.pem'), rd('b2.pem')]
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


class S:
    def get_meta(self, k):
        return json.dumps({'certs': cas}) if k == g['CERT_META'] else None


g['CERT_DIR'].mkdir(parents=True, exist_ok=True)
g['CERT_CA_FILE'].write_text(''.join(c.strip() + '\n' for c in cas))
CRLS = {}
g['crl_fetch'].__globals__['crl_fetch'] = lambda url, force=False: {'pem': CRLS[url], 'freshest': [],
                                                                     'next': 9e12, 'at': 0}


def tried(mode, a, b):
    CRLS.clear()
    CRLS.update({'http://crl.example.org/a.crl': rd(a), 'http://crl.example.org/b.crl': rd(b)})
    g['CONFIG'].update({'admin_cert_crl': 1, 'admin_cert_ocsp': mode})
    try:
        return g['cert_check'](S(), rd('leaf3.pem'))['upn']
    except Exception as e:                                  # noqa: BLE001
        return '%s: %s' % (type(e).__name__, e)


for mode in ('off', 'first'):
    got = tried(mode, 'a2.crl', 'b2.crl')
    ok('%s: the issuing authority revoked by the one above: refused' % mode, 'revoked' in str(got), got)
    got = tried(mode, 'a.crl', 'b.crl')
    ok('%s: nothing revoked: signs in' % mode, got == ['alice@corp.example'], got)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
