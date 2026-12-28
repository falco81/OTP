"""1.0.378 web: the tuning popup reads every node again after a run (no stale count, no second run),
and says why wal_buffers is written with shared_buffers. python3 web.py <out/otp-VER/web>"""
import sys, pathlib
W = pathlib.Path(sys.argv[1])


def sub(f, a, b, n=1):
    p = W / f
    s = p.read_text()
    c = s.count(a)
    assert c == n, (f, c, a[:80])
    p.write_text(s.replace(a, b))


JS = 'assets/admin.js'
sub(JS, """  tr.appendChild(el('td', 'muted small', it.why || ''));
  return tr;
}
function tnDraw() {""", """  var why = el('td', 'muted small', it.why || '');
  /* PostgreSQL works wal_buffers out from shared_buffers (1.0.378): written with it. */
  if (it.follows === 'shared_buffers' && it.change) {
    why.appendChild(document.createTextNode(' '));
    why.appendChild(el('span', 'tag info', 'with shared_buffers'));
  }
  tr.appendChild(why);
  return tr;
}
function tnDraw() {""")
sub(JS, """  var going = tnGoing(d);
  host.appendChild(el('p', 'note', 'Each node works its settings out for its own machine.""",
"""  var going = tnGoing(d);
  /* A run has just ended (1.0.378): what each node says is read again before anything is offered. */
  var settling = !going && nodes.some(function (n) { return n.stale; });
  host.appendChild(el('p', 'note', 'Each node works its settings out for its own machine.""")
sub(JS, """  var order = d.order || [];
  if (ADMIN && !going) {
    var bar = el('div', 'tn-bar' + (d.both_why_not ? '' : ' ready'));""",
"""  var order = d.order || [];
  if (settling) {
    var sb = el('div', 'tn-bar tn-settling');
    var si = el('span', 'tn-bar-ic');
    si.appendChild(rvIcon('refresh', 20, 'tn-spin'));
    sb.appendChild(si);
    var stx = el('div', 'tn-bar-t');
    stx.appendChild(el('b', '', 'Reading every node again after the run'));
    stx.appendChild(el('span', 'muted small', 'Each node works its settings out anew once its PostgreSQL is back - a few seconds.'));
    sb.appendChild(stx);
    host.appendChild(sb);
  } else if (ADMIN && !going) {
    var bar = el('div', 'tn-bar' + (d.both_why_not ? '' : ' ready'));""")
sub(JS, """    var mine = going === n.name && (j.state === 'running' || j.state === 'asked');
    var p = n.plan || {};
    var c = el('div', 'tn-node' + (TN.view === n.name ? ' tn-on' : '') + (mine ? ' tn-going' : (n.unknown ? ' tn-unknown' : (n.changes ? ' tn-todo' : ' tn-ok'))));""",
"""    var mine = going === n.name && (j.state === 'running' || j.state === 'asked');
    var p = n.plan || {};
    var c = el('div', 'tn-node' + (TN.view === n.name ? ' tn-on' : '') + (mine ? ' tn-going' : (n.stale ? ' tn-unknown' : (n.unknown ? ' tn-unknown' : (n.changes ? ' tn-todo' : ' tn-ok')))));""")
sub(JS, """    st.appendChild(el('span', 'tn-big', mine ? 'Being tuned' : (n.unknown ? 'not known yet' : (n.changes ? (n.changes === 1 ? '1 change' : num(n.changes) + ' changes') : 'Tuned'))));
    c.appendChild(st);
    var rs = (p.rows || []).filter(function (r) { return r.change && r.restart; }).map(function (r) { return r.name; });
    c.appendChild(el('div', 'small muted', n.unknown ? 'it says within a few minutes once it runs 1.0.377'""",
"""    st.appendChild(el('span', 'tn-big', mine ? 'Being tuned' : (n.stale ? 'Reading again' : (n.unknown ? 'not known yet' : (n.changes ? (n.changes === 1 ? '1 change' : num(n.changes) + ' changes') : 'Tuned')))));
    c.appendChild(st);
    var rs = (p.rows || []).filter(function (r) { return r.change && r.restart; }).map(function (r) { return r.name; });
    c.appendChild(el('div', 'small muted', n.stale ? 'its settings after the run - in a few seconds' : n.unknown ? 'it says within a few minutes once it runs 1.0.377'""")
sub(JS, """    if (ADMIN && !n.unknown && (n.changes || (p.pending || []).length) && !mine) {
      var act = el('div', 'tn-act');""", """    if (ADMIN && !n.unknown && !n.stale && (n.changes || (p.pending || []).length) && !mine) {
      var act = el('div', 'tn-act');""")
sub(JS, """      if (n.changes) t.appendChild(el('span', 'tn-count', String(n.changes)));
      t.onclick = function () { TN.view = n.name; tnDraw(); };""", """      if (n.changes && !n.stale) t.appendChild(el('span', 'tn-count', String(n.changes)));
      t.onclick = function () { TN.view = n.name; tnDraw(); };""")
sub(JS, """    var ch = (v.plan.rows || []).filter(function (r) { return r.change; }).length;
    host.appendChild(el('h4', '', ch ? 'What would change on ' + v.name : 'Nothing to change on ' + v.name + ': every setting is right for its machine'));""",
"""    var ch = (v.plan.rows || []).filter(function (r) { return r.change; }).length;
    host.appendChild(el('h4', '', v.stale ? 'What ' + v.name + ' said before the run - read again in a few seconds' : (ch ? 'What would change on ' + v.name : 'Nothing to change on ' + v.name + ': every setting is right for its machine')));""")
sub(JS, """  host.appendChild(how);
  if (going) tnAgain(2000);
}""", """  host.appendChild(how);
  if (going) tnAgain(2000);
  else if (settling) tnAgain(3000);
}""")
CSS = """.tn-settling{border-color:var(--line)}
@keyframes tn-spin{to{transform:rotate(360deg)}}
.tn-spin{animation:tn-spin 1.2s linear infinite}
@media (prefers-reduced-motion:reduce){.tn-spin{animation:none}}
"""
for f in ('assets/otp.css',):
    p = W / f
    s = p.read_text()
    if '.tn-settling' not in s:
        a = '.tn-bar.ready{'
        assert s.count(a) == 1, (f, s.count(a))
        s = s.replace(a, CSS + a)
        p.write_text(s)
print('web 378 ok')
