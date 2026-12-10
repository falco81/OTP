"""1.0.359: the token list's columns hold still. The page's files as installed, then the browser test
(cols359.js - not named ui_*, so the full run runs it once, from here)."""
import subprocess, os
R = []
def ok(w, c, more=''):
    R.append(bool(c)); print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:300]))
a = '/var/www/otp/assets/'
cols = open(a + 'cols.js').read(); js = open(a + 'admin.js').read(); css = open(a + 'otp.css').read()
ok('cols.js: a list\'s own widths where nobody set any', 'function colsDefaultOf(table)' in cols and 'widths = colsDefaultOf(table);' in cols)
ok('admin.js: the token list\'s widths', "COLS_DEFAULT['tk-table'] = {'name':" in js)
ok('otp.css: the least width; the state wraps in its column', '#tk-table table.cols-set{min-width:1300px}' in css and '.tk-sw{display:flex;flex-wrap:wrap;' in css)
out = subprocess.run(['node', 'cols359.js'], cwd=os.path.dirname(os.path.abspath(__file__)), capture_output=True, text=True, timeout=900).stdout
for line in out.splitlines():
    if line.startswith(('ok', 'FAIL')): print('  ' + line)
last = [l for l in out.splitlines() if l.startswith('ALL ')]
a_, b_ = (map(int, last[-1].split()[1::2]) if last else (0, 1))
ok('the browser: %s' % (last[-1] if last else 'nothing said'), last and a_ == b_ and b_ >= 12)
print('ALL %d / %d' % (sum(R), len(R)))
