"""1.0.363 (web, OUTDIR): the snapshot card's time line in the page's language - its two counts were in
.mono boxes, which the translation leaves as they are (they hold names, keys, addresses)."""
import sys, pathlib
W = pathlib.Path(sys.argv[1]) / 'web'


def edit(path, pairs):
    p = W / path
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:70])
        s = s.replace(a, b)
    p.write_text(s)


edit('assets/admin.js', [
    ("kw.appendChild(el('span', 'mono', 'up to heartbeat ' + num(here)));",
     "kw.appendChild(el('span', 'rv-tl-n', 'up to heartbeat ' + num(here)));"),
    ("gw.appendChild(el('span', 'mono', 'heartbeats ' + num(here + 1) + '–' + num(seen)));",
     "gw.appendChild(el('span', 'rv-tl-n', 'heartbeats ' + num(here + 1) + '–' + num(seen)));"),
])
edit('assets/otp.css', [(".rv-tl-least{", ".rv-tl-n{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}\n.rv-tl-least{")])
# Settings: the browser's own scroll anchoring off in the pane's scroller. A note shown under a
# switch below the one flipped grew its row, the browser picked an anchor in it and moved the whole
# pane up; the page keeps what is in view in place by itself (settingsHold, 1.0.280).
p = W / 'assets/otp.css'
s = p.read_text()
assert '.ctl-main{overflow-anchor:none}' not in s
p.write_text(s + "\n/* Settings: the page keeps what is in view in place itself (1.0.363) */\n.ctl-main{overflow-anchor:none}\n")
print('web 363 ok')
