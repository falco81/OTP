"""1.0.361 (web, OUTDIR): the snapshot card of 1.0.360 made right - its time line as a bar with a legend
under it (the marks overlapped and the words in the bar were cut), its note in three lines, the first
question of "It was not put back" not a destroying one. The card's code and looks are taken whole from
p360/web.py, as they are now, in place of what 1.0.360 shipped."""
import sys, pathlib, re
W = pathlib.Path(sys.argv[1]) / 'web'
src = (pathlib.Path(__file__).resolve().parent.parent / 'p360/web.py').read_text()

# the card's code: from rvEsc to drawHaRep, in the replacement text of p360
i = src.index('/* ---- A node put back to an older copy of its disk (1.0.360)')
j = src.index('\nfunction drawHaRep(d, live) {', i)
new_js = src[i:j + 1]
js = W / 'assets/admin.js'
s = js.read_text()
a = s.index('/* ---- A node put back to an older copy of its disk (1.0.360)')
b = s.index('\nfunction drawHaRep(d, live) {', a)
assert s.count('/* ---- A node put back to an older copy of its disk (1.0.360)') == 1
js.write_text(s[:a] + new_js + s[b + 1:])

# the looks: the block appended at the end of otp.css
m = 'css.write_text(css.read_text() + r"""'
k = src.index(m) + len(m)
new_css = src[k:src.index('""")', k)]
head = '/* ==========================================================================\n   Snapshots and disk backups (1.0.360)'
css = W / 'assets/otp.css'
s = css.read_text()
assert s.count(head) == 1 and new_css.lstrip('\n').startswith(head)
a = s.index(head)
css.write_text(s[:a].rstrip('\n') + '\n' + new_css.lstrip('\n'))

# the note on the card
idx = W / 'admin/index.php'
s = idx.read_text()
a = s.index('<div class="card full rv-card" id="rv-card" hidden>')
p0 = s.index('<p class="note">', a); p1 = s.index('</p>', p0) + 4
n0 = src.index('<p class="note">', src.index('id="rv-card" hidden>')); n1 = src.index('</p>', n0) + 4
idx.write_text(s[:p0] + src[n0:n1] + s[p1:])
for f in (js, css, idx):
    assert 'rv-tl-mark' not in f.read_text() or f == idx, f
print('web 361 ok')
