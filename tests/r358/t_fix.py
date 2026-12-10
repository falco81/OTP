"""1.0.358: Tokens - rows on a page, the state's pills on one line, the Clear button. The page's files as
installed, then the browser test (rows358.js - not named ui_*, so the full run runs it once, from here)."""
import subprocess, sys, os
R = []
def ok(w, c, more=''):
    R.append(bool(c)); print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:300]))
web = '/var/www/otp'
idx = open(os.path.join(web, 'admin/index.php')).read()
ok('the page offers 1000, 2000, 5000 rows', '<option>500</option><option>1000</option><option>2000</option><option>5000</option>' in idx)
js = open(os.path.join(web, 'assets/admin.js')).read()
ok('the script: Clear painted on every load and knows the filters', js.count("sbPaint('") >= 5 and 'busy: function () { return !!TK_PICK; }' in js)
css = open(os.path.join(web, 'assets/otp.css')).read()
ok('the style: Clear not faded when off; the pills in a row', '.btn.sb-clear{opacity' not in css and '.tk-sw{display:flex' in css)
out = subprocess.run(['node', 'rows358.js'], cwd=os.path.dirname(os.path.abspath(__file__)), capture_output=True, text=True, timeout=900).stdout
for line in out.splitlines():
    if line.startswith(('ok', 'FAIL')): print('  ' + line)
last = [l for l in out.splitlines() if l.startswith('ALL ')]
a, b = (map(int, last[-1].split()[1::2]) if last else (0, 1))
ok('the browser: %s' % (last[-1] if last else 'nothing said'), last and a == b and b > 10)
print('ALL %d / %d' % (sum(R), len(R)))
