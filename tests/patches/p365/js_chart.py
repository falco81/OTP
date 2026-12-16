"""1.0.365: the overview's chart in the Spectro look's colours (read from its tokens: an SVG
attribute takes no light-dark()); the Classic look's colours exactly as before."""
W = '/home/claude/build/out/otp-1.0.365/web/assets/'


def edit(f, pairs):
    s = open(W + f).read()
    for a, b in pairs:
        assert s.count(a) == 1, (f, a[:60], s.count(a))
        s = s.replace(a, b)
    open(W + f, 'w').write(s)


edit('core.js', [("function api(what, body, wait, ctl) {",
"""/* The look the page is drawn in (1.0.365): window.OTP_LOOK = {look, theme}, said by the page. */
function lookIs(name) { return ((window.OTP_LOOK || {}).look || 'classic') === name; }
/* A colour for an SVG attribute (1.0.365): the Classic look's own as it always was; the Spectro
   look's read off its token through an element's computed colour - its colours are light-dark()
   pairs, which an SVG attribute cannot take (from the Spectro look, acme 1.0.195). */
function cssVar(name, fallback) {
  try {
    var probe = document.createElement('span');
    probe.style.display = 'none';
    probe.style.color = 'var(' + name + ')';
    document.body.appendChild(probe);
    var v = getComputedStyle(probe).color;
    probe.remove();
    return (v && v.trim()) || fallback;
  } catch (e) { return fallback; }
}
function lookCol(token, classic) { return lookIs('spectro') ? cssVar(token, classic) : classic; }

function api(what, body, wait, ctl) {""")])

edit('admin.js', [
    ("stroke: '#262c37', 'stroke-width': 1}));", "stroke: lookCol('--line', '#262c37'), 'stroke-width': 1}));"),
    ("    var label = make('text', {x: padL - 8, y: y + 4, fill: '#5b6472', 'font-size': 11, 'text-anchor': 'end'});",
     "    var label = make('text', {x: padL - 8, y: y + 4, fill: lookCol('--tx-mut', '#5b6472'), 'font-size': 11, 'text-anchor': 'end'});"),
    ("    [['reject', '#f85149', -1], ['accept', '#3fb950', 0]].forEach(function (one) {",
     "    [['reject', lookCol('--crit', '#f85149'), -1], ['accept', lookCol('--ok', '#3fb950'), 0]].forEach(function (one) {"),
    ("    var t = make('text', {x: padL + step * i + step / 2, y: H - 8, fill: '#5b6472', 'font-size': 11,",
     "    var t = make('text', {x: padL + step * i + step / 2, y: H - 8, fill: lookCol('--tx-mut', '#5b6472'), 'font-size': 11,"),
    ("        + (p.accept ? '<span style=\"color:#3fb950\">'", "        + (p.accept ? '<span style=\"color:' + lookCol('--ok', '#3fb950') + '\">'"),
    ("        + (p.reject ? '<span style=\"color:#f85149\">'", "        + (p.reject ? '<span style=\"color:' + lookCol('--crit', '#f85149') + '\">'"),
    ("        + '<span style=\"color:#8b949e\">'", "        + '<span style=\"color:' + lookCol('--tx-dim', '#8b949e') + '\">'"),
])
print('js chart 365 ok')
