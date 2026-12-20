"""t_phpmap.py - 1.0.371: every api('name') the admin pages call is let through by the PHP front.

1.0.370 shipped the Data checksums card with a browser test that answered /api/dbsums itself,
so nobody saw that admin/index.php had no 'dbsums' in its lists: on a real server the card
stayed hidden. This reads the lists and the page script, and asks the real front too."""
import os, re, ssl, sys, urllib.request
D = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-' + (sys.argv[1] if len(sys.argv) > 1 else '1.0.371')
R = []
def ok(c, m): R.append(bool(c)); print(('PASS ' if c else 'FAIL ') + m)
php = open(D + '/web/admin/index.php').read()
js = open(D + '/web/assets/admin.js').read()
reads = php[php.index('$reads = ['):php.index('$writes = [')]
w0 = php.index('$writes = [')
writes = php[w0:php.index('if ($post)', w0)]
rk = set(re.findall(r"'([a-z0-9-]+)' => '/api/", reads))
wk = set(re.findall(r"'([a-z0-9-]+)' => '/api/", writes))
SPECIAL = {'logout', 'acme-push-hello'}                 # handled before the lists
calls = re.findall(r"\bapi\('([a-z0-9-]+)'(\s*,\s*[^)]+)?\)", js)
for name, args in sorted(set(calls)):
    if name in SPECIAL:
        continue
    if args:
        ok(name in wk or name in rk, "api('%s', ...) is in the PHP lists" % name)
    else:
        ok(name in rk, "api('%s') is a read the PHP front lets through" % name)
ok('dbsums' in rk and 'dbsums' in wk, 'dbsums is both a read and a write')
# the installed front, asked for real: not "unknown endpoint" (401 without a session is fine)
try:
    ctx = ssl._create_unverified_context()
    try:
        urllib.request.urlopen('https://127.0.0.1/admin/?api=dbsums', context=ctx, timeout=10)
        code, body = 200, ''
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read().decode('utf8', 'replace')
    ok('unknown endpoint' not in body, 'the installed front knows dbsums (%s)' % code)
except Exception as e:                                  # noqa: BLE001
    ok(False, 'the installed front answers: %s' % e)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
