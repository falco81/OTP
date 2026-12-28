"""1.0.379 web: Read again asks every node at once; the popup shows it asking, who answered, and
when each node last worked its settings out. python3 web.py <out/otp-VER/web>"""
import sys, pathlib
W = pathlib.Path(sys.argv[1])


def sub(f, a, b, n=1):
    p = W / f
    s = p.read_text()
    c = s.count(a)
    assert c == n, (f, c, a[:80])
    p.write_text(s.replace(a, b))


JS = 'assets/admin.js'
# the button
sub(JS, """    {words: 'Read again', icon: 'refresh', left: true, go: function (b) { tnLoad(b); }},
    {words: 'This node only, with a password…'""", """    {words: 'Read again', icon: 'refresh', left: true, go: function (b) { tnRead(b); }},
    {words: 'This node only, with a password…'""")
sub(JS, """function tnFacts(p) {""", """/* Read again (1.0.379): every node asked at once to work its settings out anew; the popup follows
   who has answered, for 30 s at most. */
function tnRead(button) {
  if (TN.reading) return;
  if (button) busy(button, true);
  api('dbtune', {action: 'read'}).then(function (r) {
    if (button) busy(button, false);
    if (!modalStill(TN.ticket)) return;
    TN.reading = {at: r.asked_at || 0, until: Date.now() + 30000};
    TN.readSaid = '';
    tnDraw();
    tnAgain(800);
  }).catch(function (e) {
    if (button) busy(button, false);
    oops(e);
  });
}
function tnAnswered(n, at) {
  return !!(n.plan && (n.plan.at || 0) >= at);
}
function tnReadState(d) {
  /* {asking: [names], answered: [names], silent: [names]} while reading; null when not */
  var r = TN.reading;
  if (!r) return null;
  var nodes = (d && d.nodes) || [];
  var out = {asking: [], answered: [], silent: []};
  nodes.forEach(function (n) {
    if (tnAnswered(n, r.at)) out.answered.push(n.name);
    else if (!n.alive) out.silent.push(n.name);
    else out.asking.push(n.name);
  });
  if (!out.asking.length || Date.now() > r.until) {
    /* done: said once, then the popup as usual */
    var late = out.asking.concat(out.silent);
    TN.reading = null;
    TN.readSaid = late.length ? late : '';
    if (!late.length) toast(nodes.length > 1 ? 'Every node read again just now' : 'Read again just now', 'ok');
    return null;
  }
  return out;
}
function tnAge(n, d) {
  var at = n.plan && n.plan.at;
  if (!at) return '';
  var skew = d && d.now ? d.now - Date.now() / 1000 : 0;
  return ago(at - skew);
}
function tnFacts(p) {""")
# drawing: the reading bar and cards
sub(JS, """  var settling = !going && nodes.some(function (n) { return n.stale; });""",
"""  var settling = !going && nodes.some(function (n) { return n.stale; });
  var rd = tnReadState(d);""")
sub(JS, """  var order = d.order || [];
  if (settling) {""", """  var order = d.order || [];
  if (rd) {
    var rb = el('div', 'tn-bar tn-settling tn-reading');
    var ri = el('span', 'tn-bar-ic');
    ri.appendChild(rvIcon('refresh', 20, 'tn-spin'));
    rb.appendChild(ri);
    var rt = el('div', 'tn-bar-t');
    rt.appendChild(el('b', '', nodes.length > 1 ? 'Asking every node for its settings' : 'Asking for its settings'));
    var chips = el('span', 'tn-chain');
    nodes.forEach(function (n) {
      var got = rd.answered.indexOf(n.name) >= 0;
      var chip = el('span', 'tn-chip tn-ask' + (got ? ' got' : ''));
      chip.appendChild(rvIcon(got ? 'check' : 'clock', 14));
      chip.appendChild(noI18n(el('b', '', n.name)));
      chip.appendChild(el('span', '', got ? 'answered' : (rd.silent.indexOf(n.name) >= 0 ? 'not heard from' : 'asking')));
      chips.appendChild(chip);
    });
    rt.appendChild(chips);
    rt.appendChild(el('span', 'muted small', 'Each node works its settings out anew for its own machine - a few seconds.'));
    rb.appendChild(rt);
    host.appendChild(rb);
  } else if (TN.readSaid) {
    var lb = el('div', 'tn-diff');
    lb.appendChild(rvIcon('flag', 16));
    lb.appendChild(el('span', '', TN.readSaid.join(', ') + ' did not answer within 30 s - its card shows what it said last, and when.'));
    host.appendChild(lb);
  }
  if (rd) {
    /* the bar above says it */
  } else if (settling) {""")
sub(JS, """    var c = el('div', 'tn-node' + (TN.view === n.name ? ' tn-on' : '') + (mine ? ' tn-going' : (n.stale ? ' tn-unknown' : (n.unknown ? ' tn-unknown' : (n.changes ? ' tn-todo' : ' tn-ok')))));""",
"""    var asking = !!rd && rd.asking.indexOf(n.name) >= 0;
    var c = el('div', 'tn-node' + (TN.view === n.name ? ' tn-on' : '') + (mine ? ' tn-going' : ((n.stale || asking) ? ' tn-unknown' : (n.unknown ? ' tn-unknown' : (n.changes ? ' tn-todo' : ' tn-ok')))));""")
sub(JS, """    st.appendChild(el('span', 'tn-big', mine ? 'Being tuned' : (n.stale ? 'Reading again' :""",
"""    st.appendChild(el('span', 'tn-big', mine ? 'Being tuned' : ((n.stale || asking) ? 'Reading again' :""")
sub(JS, """    c.appendChild(el('div', 'small muted', n.stale ? 'its settings after the run - in a few seconds' :""",
"""    c.appendChild(el('div', 'small muted', asking ? 'it works its settings out now' : n.stale ? 'its settings after the run - in a few seconds' :""")
sub(JS, """    if (ADMIN && !n.unknown && !n.stale && (n.changes || (p.pending || []).length) && !mine) {""",
"""    /* When it last worked them out (1.0.379) */
    var age = tnAge(n, d);
    if (age && !asking) {
      var w = el('div', 'tn-read small muted');
      w.appendChild(rvIcon('clock', 12));
      w.appendChild(el('span', '', 'worked out ' + age));
      c.appendChild(w);
    }
    if (ADMIN && !n.unknown && !n.stale && !rd && (n.changes || (p.pending || []).length) && !mine) {""")
sub(JS, """  if (going) tnAgain(2000);
  else if (settling) tnAgain(3000);
}""", """  if (going) tnAgain(2000);
  else if (rd) tnAgain(1200);
  else if (settling) tnAgain(3000);
}""")
sub(JS, """  TN.ticket = -1;
  TN.sure = false;
  tuneForget();
}""", """  TN.ticket = -1;
  TN.sure = false;
  TN.reading = null;
  TN.readSaid = '';
  tuneForget();
}""")
# also no "Put it in" bar while reading (the rd branch above takes its place) - checked: the bar is
# in the else-chain after it.
CSS = """.tn-ask{gap:6px}
.tn-ask > span{color:var(--muted);font-size:12px}
.tn-ask.got{border-color:color-mix(in srgb,var(--ok) 45%,transparent)}
.tn-ask.got svg{color:var(--ok)}
.tn-read{display:flex;align-items:center;gap:6px;margin-top:-2px}
"""
p = W / 'assets/otp.css'
s = p.read_text()
if '.tn-ask{' not in s:
    a = '.tn-settling{'
    assert s.count(a) == 1
    s = s.replace(a, CSS + a)
    p.write_text(s)
print('web 379 ok')
