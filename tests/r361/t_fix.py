"""1.0.361: the snapshot card's time line, note and questions as installed (the card in a browser is
r360/t_fix.py's rv360.js, run by the full run from there)."""
R = []
def ok(w, c, more=''):
    R.append(bool(c)); print(('ok   ' if c else 'FAIL ') + w + ('' if c or not more else ' (%s)' % str(more)[:300]))
a = '/var/www/otp/assets/'
js = open(a + 'admin.js').read(); css = open(a + 'otp.css').read(); idx = open('/var/www/otp/admin/index.php').read()
ok('the time line: a legend, no marks over each other', "'Gone from this node'" in js and 'rv-tl-mark' not in js and 'rv-tl-mark' not in css and '.rv-tl-legend' in css)
ok('the first question of "It was not put back" is not a destroying one', "'It was not', function () {" in js and "  }, false);\n}\nfunction rvChains" in js)
ok('the note in three lines', 'Each heartbeat carries a link of a' in idx and 'cannot write again the links' not in idx)
ok('the card\'s looks once only', css.count('Snapshots and disk backups (1.0.360)') == 1)
print('ALL %d / %d' % (sum(R), len(R)))
