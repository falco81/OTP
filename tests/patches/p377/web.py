"""1.0.377 pages: the tuning popup for every node of a cluster; /api/dbtune let through by PHP."""
import sys

W = (sys.argv[1] if len(sys.argv) > 1 else '/home/claude/build/out/otp-1.0.377/web').rstrip('/') + '/'


def sub(f, pairs):
    s = open(W + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(W + f, 'w').write(s)


# ---- PHP: the new endpoint, read and asked (1.0.370's lesson: a card the PHP never let through) --
p = open(W + 'admin/index.php').read()
assert p.count("        'dbsums' => '/api/dbsums',\n") == 2
p = p.replace("        'dbsums' => '/api/dbsums',\n",
              "        'dbsums' => '/api/dbsums',\n        'dbtune' => '/api/dbtune',\n")
open(W + 'admin/index.php', 'w').write(p)

JS = r'''/* ---- the database server tuned on every node (1.0.377) ---------------------------------
   Each node works its settings out for its own machine and says so; "Put it in on both nodes"
   asks them one at a time - the one not holding the VIP address first - and each node's root
   helper does it without an administrator's password. */
var TN = {d: null, view: '', timer: 0, inflight: false, quiet: 0, ticket: -1, sure: false};
var TN_STEPS = [['set', 'Settings put in'], ['maint', 'Out of service'], ['vip', 'VIP address moved'],
                ['restarted', 'PostgreSQL restarted'], ['repl', 'Replication back'], ['back', 'Back in service']];
function tnSteps(j) {
  if (j.restart === false) return [['set', 'Settings put in'], ['back', 'In effect at once']];
  return TN_STEPS;
}
function tnForget() {
  clearTimeout(TN.timer);
  TN.ticket = -1;
  TN.sure = false;
  tuneForget();
}
function tnGoing(d) {
  var jobs = (d && d.jobs) || {};
  return Object.keys(jobs).filter(function (k) {
    var j = jobs[k];
    return j.state === 'running' || j.state === 'asked' || (j.state === 'done' && (j.then || []).length && !j.chained);
  })[0] || '';
}
function tnAgain(ms) {
  clearTimeout(TN.timer);
  TN.timer = setTimeout(function () { if (modalStill(TN.ticket)) tnLoad(); }, ms);
}
function tnLoad(button) {
  if (TN.inflight) return;
  TN.inflight = true;
  if (button) busy(button, true);
  api('dbtune').then(function (d) {
    TN.inflight = false;
    if (!modalStill(TN.ticket)) return;
    if (button) busy(button, false);
    TN.d = d;
    TN.quiet = 0;
    tnDraw();
  }).catch(function (e) {
    TN.inflight = false;
    if (!modalStill(TN.ticket)) return;
    if (button) busy(button, false);
    /* This node's PostgreSQL restarting: said, and looked at again. */
    if (tnGoing(TN.d) && TN.quiet < 90) {
      TN.quiet += 1;
      var host = $('tn-host');
      var q = $('tn-quiet') || el('div', 'ds-quiet');
      q.id = 'tn-quiet';
      clear(q);
      q.appendChild(rvIcon('refresh', 16, 'ds-quiet-ic'));
      q.appendChild(el('span', '', 'The database of this node is restarting - the popup carries on by itself in a few seconds'));
      if (host && !q.parentNode) host.insertBefore(q, host.firstChild);
      tnAgain(2000);
      return;
    }
    oops(e);
  });
}
function tnOpen(d) {
  TN.d = d;
  TN.sure = false;
  var nodes = d.nodes || [];
  var me = nodes.filter(function (n) { return n.me; })[0] || nodes[0] || {};
  var first = nodes.filter(function (n) { return n.changes; })[0];
  if (!TN.view || !nodes.some(function (n) { return n.name === TN.view; })) TN.view = (first || me).name;
  modal('Tuning PostgreSQL on every node', function (body) {
    var host = el('div', 'tn-host');
    host.id = 'tn-host';
    body.appendChild(host);
  }, [
    {words: 'Read again', icon: 'refresh', left: true, go: function (b) { tnLoad(b); }},
    {words: 'This node only, with a password…', icon: 'key', left: true, admin: true,
     go: function () { clearTimeout(TN.timer); tuneLook(); }},
    {words: 'Close', close: true}
  ], 'tune');
  TN.ticket = modalTicket();
  MODAL_CLOSE = tnForget;
  tnDraw();
}
function tnFacts(p) {
  /* Each its own words, each translated (one joined line was not). */
  var box = el('div', 'tn-facts');
  if (!p) return box;
  var parts = [];
  if (p.ram) parts.push(el('span', '', bytes(p.ram) + ' of memory'));
  if (p.cpus) parts.push(el('span', '', p.cpus === 1 ? '1 processor' : num(p.cpus) + ' processors'));
  parts.push(el('span', '', p.disk === 'hdd' ? 'a disk that spins' : 'SSD'));
  if (p.pg) parts.push(noI18n(el('span', '', String(p.pg))));
  parts.forEach(function (s, i) {
    if (i) box.appendChild(noI18n(el('span', 'tn-dot', '·')));
    box.appendChild(s);
  });
  return box;
}
function tnJob(name, j, d) {
  var st = j.state || 'asked';
  var steps = tnSteps(j);
  var marks = j.marks || [];
  if (st === 'done') marks = steps.map(function (x) { return x[0]; });
  var box = el('div', 'ds-job tn-job ' + st);
  var head = el('div', 'ds-job-head');
  var ic = el('span', 'ds-job-ic');
  ic.appendChild(rvIcon(st === 'done' ? 'check' : (st === 'failed' ? 'cancel' : 'gear'), 20));
  head.appendChild(ic);
  var tt = el('div', 'ds-job-title');
  tt.appendChild(el('b', '', ({asked: 'Asked of ' + name, running: 'Tuning the database server of ' + name,
    done: 'The database server of ' + name + ' is tuned', failed: 'The database server of ' + name + ' was not tuned'})[st] || st));
  var sub = st === 'asked' ? name + ' takes it up within a few seconds' : (j.by ? 'asked by ' + j.by : '');
  if (sub) tt.appendChild(el('span', 'muted small', sub));
  head.appendChild(tt);
  var t0 = (j.began || j.at || 0), t1 = (st === 'done' || st === 'failed') ? (j.ended || j.at) : Date.now() / 1000;
  if (t0) head.appendChild(el('span', 'ds-job-time', dsDur(t1 - t0)));
  box.appendChild(head);
  var cur = (st === 'running' || st === 'asked') ? (steps.filter(function (x) { return marks.indexOf(x[0]) < 0; })[0] || [''])[0] : '';
  var badAt = st === 'failed' ? (steps.filter(function (x, i) {
    return marks.indexOf(x[0]) < 0 && !steps.slice(i + 1).some(function (y) { return marks.indexOf(y[0]) >= 0; });
  })[0] || [''])[0] : '';
  var rail = el('ol', 'ds-steps');
  steps.forEach(function (x, i) {
    var done = marks.indexOf(x[0]) >= 0 || steps.slice(i + 1).some(function (y) { return marks.indexOf(y[0]) >= 0; });
    var cls = done ? 'done' : (x[0] === cur && st === 'running' ? 'now' : (x[0] === badAt ? 'bad' : ''));
    var li = el('li', 'ds-step ' + cls);
    var dot = el('span', 'ds-dot');
    if (done) dot.appendChild(rvIcon('check', 12));
    else if (cls === 'bad') dot.appendChild(rvIcon('cancel', 12));
    else dot.appendChild(el('span', '', String(i + 1)));
    li.appendChild(dot);
    li.appendChild(el('span', 'ds-step-l', x[1]));
    rail.appendChild(li);
  });
  box.appendChild(rail);
  var pc = Math.round(100 * steps.filter(function (x) { return marks.indexOf(x[0]) >= 0; }).length / steps.length);
  if (st === 'running' || st === 'asked') box.appendChild(upBar(Math.max(pc, st === 'asked' ? 3 : 8), '', null, true));
  var others = (d.nodes || []).filter(function (n) { return n.name !== name; }).map(function (n) { return n.name; }).join(', ');
  var words = '';
  if (st === 'running') {
    words = ({set: 'The settings are put in as the postgres account and read again',
      maint: name + ' goes out of service - ' + others + ' answers RADIUS',
      vip: 'Waiting for the VIP address to move to ' + others,
      restarted: 'PostgreSQL of ' + name + ' restarts, for the settings that take only at a start',
      repl: 'Waiting for the replication to go both ways again',
      back: name + ' comes back into service'})[cur] || '';
  }
  if (words) box.appendChild(el('div', 'ds-job-words', words));
  if (st === 'done') {
    box.appendChild(el('div', 'ds-job-words good', j.restart === false
      ? 'Every setting took at once - nothing was restarted.'
      : 'Every setting is in effect on ' + name + '; it is back in service.'));
    var then = j.then || [];
    if (then.length && !j.chained) {
      var nx = el('div', 'tn-next');
      nx.appendChild(rvIcon('clock', 16));
      nx.appendChild(el('span', '', 'Next: ' + then.join(', ') + ' - asked by ' + name + ' once it has been back in service for 20 s.'));
      box.appendChild(nx);
    }
    if (j.chain_said) {
      var cb = el('div', 'ds-job-bad');
      cb.appendChild(el('b', '', (then[0] || 'The next node') + ' was not asked: ' + j.chain_said));
      cb.appendChild(el('span', '', 'Put it right, then Put it in on both nodes again - what is done stays done.'));
      box.appendChild(cb);
    }
  }
  if (st === 'failed') {
    var bad = el('div', 'ds-job-bad');
    bad.appendChild(el('b', '', j.said || 'it ended without saying why'));
    /* Out of service and not back: only after PostgreSQL restarted - before that (the VIP address
       not moved) the command puts the node back into service itself. */
    bad.appendChild(el('span', '', marks.indexOf('restarted') >= 0 && marks.indexOf('back') < 0
      ? name + ' may still be in maintenance - put it right, then Settings → Maintenance, or on it: otp --maintenance off.'
      : 'Nothing was restarted. The nodes after it were not asked.'));
    box.appendChild(bad);
  }
  if ((j.lines || []).length) {
    var det = el('details', 'ds-lines');
    if (st === 'failed') det.open = true;
    det.appendChild(el('summary', '', 'What it says'));
    det.appendChild(noI18n(el('pre', 'lines', (j.lines || []).join('\n'))));
    box.appendChild(det);
  }
  return box;
}
function tnAsk(node, button) {
  busy(button, true);
  api('dbtune', {action: 'apply', node: node}).then(function (x) {
    toast(x.message || 'asked', 'good');
    TN.sure = false;
    TN.quiet = 0;
    tnLoad();
  }).catch(function (e) { busy(button, false); oops(e); });
}
function tnSure(host, d, node) {
  var nodes = d.nodes || [];
  var order = node === '*' ? (d.order || []) : [node];
  var box = el('div', 'tn-sure');
  box.appendChild(el('b', '', node === '*' && order.length > 1 ? 'Put it in on both nodes, one at a time' : 'Put it in on ' + (node === '*' ? order[0] : node)));
  var ol = el('ol', 'tn-order');
  order.forEach(function (name, i) {
    var n = nodes.filter(function (x) { return x.name === name; })[0] || {};
    var li = el('li');
    li.appendChild(noI18n(el('b', '', name)));
    li.appendChild(el('span', 'muted', n.restart
      ? (d.cluster ? (n.vip ? 'out of service, the VIP address moves to the other node (it holds it now), PostgreSQL restarts, back once the replication goes both ways'
        : 'out of service, PostgreSQL restarts, back once the replication goes both ways')
        : 'PostgreSQL restarts - RADIUS does not answer for those seconds')
      : 'every setting takes at once - nothing restarts'));
    if (n.me && n.restart) li.appendChild(el('span', 'tag info', 'this page goes quiet a moment'));
    ol.appendChild(li);
  });
  box.appendChild(ol);
  box.appendChild(el('p', 'small muted', 'Each node is tuned for its own machine. Never both at once: the next one is asked only once the one before is back in service. Undo stays on each node: This node only, with a password.'));
  var row = el('div', 'tn-sure-row');
  var yes = cmdButton(node === '*' ? 'Yes, put it in' : 'Yes, put it in on ' + node, 'gear', 'primary');
  yes.onclick = function () { tnAsk(node, yes); };
  var no = cmdButton('No, leave it', 'close', '');
  no.onclick = function () { TN.sure = false; tnDraw(); };
  row.appendChild(yes);
  row.appendChild(no);
  box.appendChild(row);
  host.appendChild(box);
}
function tnRow(it) {
  var tr = el('tr', it.change ? 'tune-change' : '');
  tr.appendChild(noI18n(el('td', 'mono', it.name)));
  tr.appendChild(noI18n(el('td', 'mono', tuneValue(it.now))));
  var want = el('td', 'mono ' + (it.change ? 'good' : 'muted'));
  want.appendChild(noI18n(el('span', '', tuneValue(it.want))));
  if (it.waiting || (it.pending && !it.change)) { want.appendChild(document.createTextNode(' ')); want.appendChild(el('span', 'tag warn', 'waiting for a start')); }
  tr.appendChild(want);
  tr.appendChild(el('td', it.restart ? 'warn' : 'muted', it.takes || (it.restart ? 'at the next start' : 'at once')));
  tr.appendChild(el('td', 'muted small', it.why || ''));
  return tr;
}
function tnDraw() {
  var d = TN.d || {};
  var host = $('tn-host');
  if (!host) return;
  clear(host);
  var nodes = d.nodes || [];
  var jobs = d.jobs || {};
  var going = tnGoing(d);
  host.appendChild(el('p', 'note', 'Each node works its settings out for its own machine. Put in from here: one node at a time, as root by its own helper - no password. Where a setting takes only at a start, that node goes out of service, the VIP address moves to the other node, PostgreSQL restarts, and the node comes back once the replication goes both ways.'));
  /* The run going on, or the last one of the hour. */
  var show = going || Object.keys(jobs).filter(function (k) {
    return Date.now() / 1000 - (jobs[k].ended || jobs[k].at || 0) < 3600;
  }).sort(function (x, y) { return (jobs[y].ended || jobs[y].at || 0) - (jobs[x].ended || jobs[x].at || 0); })[0];
  if (show) host.appendChild(tnJob(show, jobs[show], d));
  /* What is asked for: both, in their order, or why not. */
  var order = d.order || [];
  if (ADMIN && !going) {
    var bar = el('div', 'tn-bar' + (d.both_why_not ? '' : ' ready'));
    var bi = el('span', 'tn-bar-ic');
    bi.appendChild(rvIcon(d.both_why_not ? (order.length ? 'clock' : 'check') : 'gear', 20));
    bar.appendChild(bi);
    var bt = el('div', 'tn-bar-t');
    if (!order.length) {
      bt.appendChild(el('b', '', 'Every node is tuned for its machine'));
      bt.appendChild(el('span', 'muted small', 'Nothing to change on any node.'));
    } else {
      bt.appendChild(el('b', '', order.length > 1 ? 'Both nodes, one after the other' : order[0] + ' only - the other has nothing to change'));
      var ow = el('span', 'tn-chain');
      order.forEach(function (name, i) {
        if (i) ow.appendChild(rvIcon('next', 14, 'tn-arrow'));
        var n = nodes.filter(function (x) { return x.name === name; })[0] || {};
        var chip = el('span', 'tn-chip' + (n.vip ? ' vip' : ''));
        chip.appendChild(noI18n(el('b', '', name)));
        if (n.vip) chip.appendChild(el('span', '', 'VIP'));
        ow.appendChild(chip);
      });
      bt.appendChild(ow);
      bt.appendChild(el('span', d.both_why_not ? 'tn-why bad' : 'muted small', d.both_why_not
        || (order.length > 1 ? 'The node holding the VIP address goes last: the address moves once, to a node already done.' : '')));
    }
    bar.appendChild(bt);
    if (order.length) {
      var go = cmdButton(order.length > 1 ? 'Put it in on both nodes' : 'Put it in on ' + order[0], 'gear', 'primary');
      go.disabled = !!d.both_why_not;
      go.onclick = function () { TN.sure = '*'; tnDraw(); };
      bar.appendChild(go);
    }
    host.appendChild(bar);
    if (TN.sure && !going) tnSure(host, d, TN.sure);
  }
  /* The machines are not alike: said, as each is tuned for its own. */
  var rams = nodes.map(function (n) { return n.plan && n.plan.ram || 0; }).filter(Boolean);
  var cpus = nodes.map(function (n) { return n.plan && n.plan.cpus || 0; }).filter(Boolean);
  if (rams.length > 1 && (Math.max.apply(null, rams) > Math.min.apply(null, rams) * 1.15 || Math.max.apply(null, cpus) !== Math.min.apply(null, cpus))) {
    var diff = el('div', 'tn-diff');
    diff.appendChild(rvIcon('flag', 16));
    diff.appendChild(el('span', '', 'The machines are not alike - each node is tuned for its own, as its card says. If one has less memory or fewer processors than it should, give them to it first, then read again.'));
    host.appendChild(diff);
  }
  var grid = el('div', 'tn-grid');
  nodes.forEach(function (n) {
    var j = jobs[n.name] || {};
    var mine = going === n.name && (j.state === 'running' || j.state === 'asked');
    var p = n.plan || {};
    var c = el('div', 'tn-node' + (TN.view === n.name ? ' tn-on' : '') + (mine ? ' tn-going' : (n.unknown ? ' tn-unknown' : (n.changes ? ' tn-todo' : ' tn-ok'))));
    c.onclick = function (ev) { if (ev.target.closest('button')) return; TN.view = n.name; tnDraw(); };
    var top = el('div', 'tn-top');
    top.appendChild(rvIcon('db', 18, 'tn-ic'));
    top.appendChild(noI18n(el('b', '', n.name)));
    if (n.me) top.appendChild(el('span', 'tag info', 'this page'));
    if (n.vip) top.appendChild(el('span', 'tag', 'VIP address'));
    if (n.maint && !mine) top.appendChild(el('span', 'tag warn', 'in maintenance'));
    if (!n.alive) top.appendChild(el('span', 'tag bad', 'not heard from'));
    c.appendChild(top);
    if (!n.unknown) c.appendChild(tnFacts(p));
    var st = el('div', 'tn-state');
    st.appendChild(el('span', 'tn-big', mine ? 'Being tuned' : (n.unknown ? 'not known yet' : (n.changes ? (n.changes === 1 ? '1 change' : num(n.changes) + ' changes') : 'Tuned'))));
    c.appendChild(st);
    var rs = (p.rows || []).filter(function (r) { return r.change && r.restart; }).map(function (r) { return r.name; });
    c.appendChild(el('div', 'small muted', n.unknown ? 'it says within a few minutes once it runs 1.0.377'
      : (n.changes ? (rs.length ? 'PostgreSQL restarts for ' + rs.join(', ') : 'all at once - nothing restarts')
        : ((p.pending || []).length ? 'waiting for a start: ' + p.pending.join(', ') : 'every setting is right for this machine'))));
    if (ADMIN && !n.unknown && (n.changes || (p.pending || []).length) && !mine) {
      var act = el('div', 'tn-act');
      var b1 = cmdButton('Only ' + n.name, 'gear', '');
      b1.disabled = !!n.why_not || !!going;
      b1.onclick = function () { TN.sure = n.name; tnDraw(); };
      act.appendChild(b1);
      if (n.why_not && n.why_not !== d.both_why_not) act.appendChild(el('span', 'ds-why', n.why_not));
      c.appendChild(act);
    }
    grid.appendChild(c);
  });
  host.appendChild(grid);
  var v = nodes.filter(function (n) { return n.name === TN.view; })[0];
  if (v && v.plan && (v.plan.rows || []).length) {
    var tabs = el('div', 'tn-tabs');
    nodes.forEach(function (n) {
      var t = el('button', 'tn-tab' + (n.name === TN.view ? ' on' : ''));
      t.type = 'button';
      t.appendChild(noI18n(el('span', '', n.name)));
      if (n.changes) t.appendChild(el('span', 'tn-count', String(n.changes)));
      t.onclick = function () { TN.view = n.name; tnDraw(); };
      tabs.appendChild(t);
    });
    host.appendChild(tabs);
    var ch = (v.plan.rows || []).filter(function (r) { return r.change; }).length;
    host.appendChild(el('h4', '', ch ? 'What would change on ' + v.name : 'Nothing to change on ' + v.name + ': every setting is right for its machine'));
    host.appendChild(listTable(['Setting', 'Now', 'For this machine', 'Takes', 'Why'], v.plan.rows, tnRow, 'plain tune-table'));
  }
  var how = el('details', 'ds-how');
  how.appendChild(el('summary', '', 'Or as root on each node'));
  how.appendChild(el('p', 'small muted', 'What it would change, then put in - in a cluster the node goes out of service and the VIP address moves away first, as from here. One node at a time.'));
  ['otp --pg-tune', 'otp --pg-tune apply --yes'].forEach(function (line) {
    var box = el('div', 'after-cmd');
    box.appendChild(noI18n(el('code', 'mono', line)));
    var cp = cmdButton('Copy', 'copy', 'small after-copy');
    cp.onclick = function () { copyText(line, cp, 'the command is on the clipboard'); };
    box.appendChild(cp);
    how.appendChild(box);
  });
  host.appendChild(how);
  if (going) tnAgain(2000);
}

'''

sub('assets/admin.js', [
    ('''function openTune() {
  TUNE = {user: '', pass: '', ram: '', cpus: '', disk: '', plan: null};
  modal('Tuning the database server for its machine', function (body) {
    body.appendChild(el('p', 'note', 'Reading what the machine has and what the server is set to, and timing a few small writes…'));
  }, [{words: 'Close', close: true}], 'tune');
  MODAL_CLOSE = tuneForget;
  tuneLook();
}''', '''function openTune() {
  TUNE = {user: '', pass: '', ram: '', cpus: '', disk: '', plan: null};
  modal('Tuning the database server for its machine', function (body) {
    body.appendChild(el('p', 'note', 'Reading what the machine has and what the server is set to, and timing a few small writes…'));
  }, [{words: 'Close', close: true}], 'tune');
  MODAL_CLOSE = tuneForget;
  /* A cluster (1.0.377): every node, from here. Anything else as before. */
  var ticket = modalTicket();
  api('dbtune').then(function (d) {
    if (!modalStill(ticket)) return;
    if (d && d.cluster && (d.nodes || []).length > 1) tnOpen(d);
    else tuneLook();
  }).catch(function () { if (modalStill(ticket)) tuneLook(); });
}'''),
    ('''/* ---- erasing what was collected ----------------------------------------- */''',
     JS + '''/* ---- erasing what was collected ----------------------------------------- */'''),
])

CSS = '''/* The database server tuned on every node (1.0.377) */
.tn-bar{display:flex;align-items:center;gap:14px;padding:14px 16px;margin:4px 0 14px;border:1px solid var(--line);border-radius:var(--r);background:var(--panel2)}
.tn-bar.ready{border-color:color-mix(in srgb,var(--info) 45%,transparent);background:linear-gradient(135deg,color-mix(in srgb,var(--info) 10%,transparent),transparent 70%)}
.tn-bar-ic{display:inline-flex;align-items:center;justify-content:center;width:38px;height:38px;border-radius:50%;flex:none;background:color-mix(in srgb,var(--info) 14%,transparent);color:var(--info)}
.tn-bar-t{display:flex;flex-direction:column;gap:5px;min-width:0;flex:1}
.tn-bar-t b{font-size:16px}
.tn-bar .btn{flex:none}
.tn-chain{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.tn-chip{display:inline-flex;align-items:center;gap:6px;padding:2px 10px;border-radius:999px;border:1px solid var(--line);background:var(--panel);font-size:13px}
.tn-chip.vip span{font-size:10px;font-weight:700;letter-spacing:.04em;color:var(--info)}
.tn-arrow{color:var(--tx-dim)}
.tn-why{font-size:13px;line-height:1.35}
.tn-why.bad{color:var(--warn)}
.tn-sure{border:1px solid color-mix(in srgb,var(--warn) 45%,transparent);border-radius:var(--r);padding:14px 16px;margin:-4px 0 14px;background:color-mix(in srgb,var(--warn) 7%,transparent)}
.tn-sure > b{font-size:16px}
.tn-order{margin:10px 0 8px;padding-left:22px;display:flex;flex-direction:column;gap:6px}
.tn-order li{line-height:1.4}
.tn-order li b{margin-right:8px}
.tn-order li .tag{margin-left:8px}
.tn-sure-row{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px}
.tn-diff{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;margin:0 0 14px;border-radius:var(--r);font-size:13px;color:var(--tx);background:color-mix(in srgb,var(--warn) 10%,transparent);border:1px solid color-mix(in srgb,var(--warn) 35%,transparent)}
.tn-diff svg{color:var(--warn);flex:none;margin-top:1px}
.tn-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;margin:0 0 14px}
.tn-node{border:1px solid var(--line);border-radius:var(--r);padding:14px 16px;background:var(--panel2);display:flex;flex-direction:column;gap:6px;cursor:pointer;transition:border-color .15s,box-shadow .15s}
.tn-node:hover{border-color:color-mix(in srgb,var(--info) 40%,var(--line))}
.tn-node.tn-on{box-shadow:0 0 0 2px color-mix(in srgb,var(--info) 45%,transparent)}
.tn-node.tn-todo{border-color:color-mix(in srgb,var(--warn) 45%,transparent)}
.tn-node.tn-ok{border-color:color-mix(in srgb,var(--ok) 45%,transparent);background:linear-gradient(135deg,color-mix(in srgb,var(--ok) 9%,transparent),transparent 65%)}
.tn-node.tn-going{border-color:color-mix(in srgb,var(--info) 55%,transparent);background:linear-gradient(135deg,color-mix(in srgb,var(--info) 12%,transparent),transparent 65%)}
.tn-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.tn-top b{font-size:16px}
.tn-ic{color:var(--tx-dim)}
.tn-node.tn-todo .tn-ic{color:var(--warn)}
.tn-node.tn-ok .tn-ic{color:var(--ok)}
.tn-node.tn-going .tn-ic{color:var(--info)}
.tn-facts{display:flex;flex-wrap:wrap;align-items:center;gap:4px 6px;font-size:13px;color:var(--tx-dim)}
.tn-dot{opacity:.6}
.tn-state{display:flex;align-items:baseline;gap:10px}
.tn-big{font-size:22px;font-weight:600}
.tn-node.tn-todo .tn-big{color:var(--warn)}
.tn-node.tn-ok .tn-big{color:var(--ok)}
.tn-node.tn-going .tn-big{color:var(--info)}
.tn-node.tn-unknown .tn-big{font-size:16px;color:var(--tx-dim);font-weight:500}
.tn-act{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:6px}
.tn-next{display:flex;align-items:center;gap:8px;margin-top:10px;font-size:13px;color:var(--info)}
.tn-tabs{display:flex;gap:6px;flex-wrap:wrap;margin:4px 0 2px;border-bottom:1px solid var(--line)}
.tn-tab{display:inline-flex;align-items:center;gap:8px;padding:8px 14px;border:0;border-bottom:2px solid transparent;background:none;color:var(--tx-dim);font:inherit;cursor:pointer;margin-bottom:-1px}
.tn-tab:hover{color:var(--tx)}
.tn-tab.on{color:var(--tx);border-bottom-color:var(--info);font-weight:600}
.tn-count{display:inline-flex;align-items:center;justify-content:center;min-width:20px;height:20px;padding:0 6px;border-radius:999px;font-size:12px;font-weight:700;background:color-mix(in srgb,var(--warn) 18%,transparent);color:var(--warn)}
@media (max-width:640px){
  .tn-bar{flex-direction:column;align-items:stretch}
  .tn-bar-ic{display:none}
  .tn-bar .btn{width:100%}
}
'''

sub('assets/otp.css', [
    ('''.ds-foot{margin-top:12px}
''', '''.ds-foot{margin-top:12px}
''' + CSS),
])
print('web 377 ok')
