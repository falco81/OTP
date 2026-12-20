"""1.0.371: the checksums card - switched on from the pages, followed step by step."""
W = '/home/claude/build/out/otp-1.0.371/web/assets/'
s = open(W + 'admin.js').read()
a = s.index('function loadDbSums() {')
b = s.index('function loadDbTls() {')
NEW = r'''var DS = {timer: 0, quiet: 0, d: null};
/* The steps of switching them on (1.0.371), as the node's root helper marks them. */
var DS_STEPS = [['maint', 'Out of service'], ['stopped', 'PostgreSQL stopped'], ['written', 'Checksums written'],
                ['started', 'PostgreSQL started'], ['repl', 'Replication back'], ['back', 'Back in service']];
function dsDur(s) {
  s = Math.max(0, Math.round(s));
  return s < 60 ? s + ' s' : Math.floor(s / 60) + ' min ' + (s % 60) + ' s';
}
function dsAgain(ms) {
  clearTimeout(DS.timer);
  DS.timer = setTimeout(function () { if ($('db-sums-card') && document.body.contains($('db-sums-card'))) loadDbSums(); }, ms);
}
function dsAsk(n, d) {
  var list = d.checksums || [], cluster = d.cluster || list.length > 1;
  var others = list.filter(function (x) { return x.name !== n.name; }).map(function (x) { return x.name; });
  var html = '<b>' + rvEsc(n.name) + '</b> is put out of service, otp and PostgreSQL there are stopped cleanly, ' +
    'a checksum is written into every page of its database' + (n.size ? ' (' + rvEsc(bytes(n.size)) + ')' : '') +
    ', and both are started again. Nothing in the database changes.<br><br>';
  html += cluster ? (rvEsc(others.join(', ')) + ' answers RADIUS meanwhile; ' + rvEsc(n.name) + ' is back in service once the replication goes both ways again - well under a minute for a database this size.')
    : '<span class="bad">A single server: RADIUS and these pages do not answer meanwhile</span> - seconds for a database this size.';
  if (n.me && cluster) html += '<br><br>It is the node of this page: the page goes quiet for those seconds and carries on by itself.';
  confirmThen('Switch the data checksums of ' + n.name + ' on', html, 'Switch them on', function () {
    api('dbsums', {action: 'on', node: n.name}).then(function (x) {
      toast(x.message || ('asked - ' + n.name + ' takes it up within a few seconds'), 'good');
      DS.quiet = 0;
      loadDbSums();
    }).catch(oops);
  }, !cluster);
}
function dsJob(name, j, n, d) {
  var st = j.state || 'asked', cluster = d.cluster || (d.checksums || []).length > 1;
  var steps = DS_STEPS.filter(function (x) { return cluster || x[0] !== 'repl'; });
  var marks = j.marks || [];
  if (st === 'done') marks = steps.map(function (x) { return x[0]; });
  var box = el('div', 'ds-job ' + st);
  var head = el('div', 'ds-job-head');
  var ic = el('span', 'ds-job-ic');
  ic.appendChild(rvIcon(st === 'done' ? 'check' : (st === 'failed' ? 'cancel' : 'shield'), 20));
  head.appendChild(ic);
  var tt = el('div', 'ds-job-title');
  tt.appendChild(el('b', '', ({asked: 'Asked of ' + name, running: 'Switching on the data checksums of ' + name,
    done: 'The data checksums of ' + name + ' are on', failed: 'The data checksums of ' + name + ' were not switched on'})[st] || st));
  var sub = st === 'asked' ? name + ' takes it up within a few seconds' :
    (j.by ? 'asked by ' + j.by : '');
  if (sub) tt.appendChild(noI18n(el('span', 'muted small', sub)));
  head.appendChild(tt);
  var t0 = (j.began || j.at || 0), t1 = (st === 'done' || st === 'failed') ? (j.ended || j.at) : Date.now() / 1000;
  if (t0) head.appendChild(el('span', 'ds-job-time', dsDur(t1 - t0)));
  box.appendChild(head);
  var cur = st === 'running' || st === 'asked' ? (steps.filter(function (x) { return marks.indexOf(x[0]) < 0; })[0] || [''])[0] : '';
  var rail = el('ol', 'ds-steps');
  steps.forEach(function (x, i) {
    var done = marks.indexOf(x[0]) >= 0;
    /* A later step marked: the earlier ones are done (maintenance set by hand says nothing). */
    if (!done) done = steps.slice(i + 1).some(function (y) { return marks.indexOf(y[0]) >= 0; });
    var cls = done ? 'done' : (x[0] === cur && st === 'running' ? 'now' : (st === 'failed' && x[0] === (steps.filter(function (y) { return marks.indexOf(y[0]) < 0; })[0] || [''])[0] ? 'bad' : ''));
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
  var words = '';
  if (st === 'running') {
    words = ({maint: name + ' goes out of service' + (cluster ? ' - the other node answers RADIUS' : ''),
      stopped: 'PostgreSQL of ' + name + ' is stopped cleanly, every write on disk first',
      written: 'A checksum is being written into every page' + (j.size_words ? ' (' + j.size_words + ')' : ''),
      started: 'PostgreSQL of ' + name + ' is started again',
      repl: 'Waiting for the replication to go both ways again',
      back: name + ' comes back into service'})[cur] || '';
  }
  if (words) box.appendChild(el('div', 'ds-job-words', words));
  if (st === 'done') {
    box.appendChild(el('div', 'ds-job-words good', 'Each page PostgreSQL reads on ' + name + ' is checked against its checksum from now on.'));
  }
  if (st === 'failed') {
    var bad = el('div', 'ds-job-bad');
    bad.appendChild(el('b', '', j.said || 'it ended without saying why'));
    bad.appendChild(el('span', '', name + ' stays in maintenance until it is put right - then Settings → Maintenance, or on it: otp --maintenance off. The database is as it was.'));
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
function loadDbSums() {
  var card = $('db-sums-card');
  if (!card) return;
  api('dbsums').then(function (d) {
    DS.d = d;
    DS.quiet = 0;
    dsDraw(card, d);
  }).catch(function () {
    /* This node's otp stopped a moment for its own checksums: said, and looked at again. */
    var j = DS.d && DS.d.jobs && Object.keys(DS.d.jobs).map(function (k) { return DS.d.jobs[k]; })
      .filter(function (x) { return x.state === 'running' || x.state === 'asked'; })[0];
    if (j && DS.quiet < 90) {
      DS.quiet += 1;
      var host = $('db-sums');
      var q = $('ds-quiet') || el('div', 'ds-quiet');
      q.id = 'ds-quiet';
      clear(q);
      q.appendChild(rvIcon('refresh', 16, 'ds-quiet-ic'));
      q.appendChild(el('span', '', 'otp on this node is restarting its database - the page carries on by itself in a few seconds'));
      if (host && !q.parentNode) host.insertBefore(q, host.firstChild);
      dsAgain(2000);
      return;
    }
    card.hidden = true;
  });
}
function dsDraw(card, d) {
  var list = d.checksums || [];
  card.hidden = d.engine !== 'postgres' || !list.length;
  if (card.hidden) return;
  var jobs = d.jobs || {};
  var all = list.every(function (n) { return n.on; });
  var fails = list.reduce(function (m, n) { return m + (n.failures || 0); }, 0);
  var said = $('db-sums-said');
  var onN = list.filter(function (n) { return n.on; }).length;
  var going = Object.keys(jobs).filter(function (k) { return jobs[k].state === 'running' || jobs[k].state === 'asked'; })[0];
  said.textContent = going ? 'being switched on' : (fails ? num(fails) + ' damaged page(s) found' : (all ? (list.length > 1 ? 'on every node' : 'on') : (onN ? 'on ' + num(onN) + ' of ' + num(list.length) + ' nodes' : 'off')));
  said.className = 'right ' + (going ? 'info' : (fails ? 'bad' : (all ? 'good' : 'warn')));
  var host = $('db-sums');
  clear(host);
  /* The node of a run going on, or of the last one this hour, on top. */
  var show = going || Object.keys(jobs).filter(function (k) {
    return Date.now() / 1000 - (jobs[k].ended || jobs[k].at || 0) < 3600;
  }).sort(function (x, y) { return (jobs[y].ended || jobs[y].at || 0) - (jobs[x].ended || jobs[x].at || 0); })[0];
  if (show) host.appendChild(dsJob(show, jobs[show], list.filter(function (n) { return n.name === show; })[0] || {}, d));
  var grid = el('div', 'ds-grid');
  /* The one to do first: another node than this page's, so the page stays up. */
  var next = list.filter(function (n) { return !n.on && !n.unknown && n.why_not === ''; })
    .sort(function (x, y) { return (x.me ? 1 : 0) - (y.me ? 1 : 0); })[0];
  list.forEach(function (n) {
    var c = el('div', 'ds-node ' + (n.unknown ? 'unknown' : (n.failures ? 'bad' : (n.on ? 'on' : 'off'))) + (going === n.name ? ' going' : ''));
    var top = el('div', 'ds-top');
    top.appendChild(rvIcon(n.on ? 'shield' : 'db', 18, 'ds-ic'));
    top.appendChild(noI18n(el('b', '', n.name || '')));
    if (n.me) top.appendChild(el('span', 'tag info', 'this page'));
    if (n.maint && going !== n.name) top.appendChild(el('span', 'tag warn', 'in maintenance'));
    c.appendChild(top);
    var st = el('div', 'ds-state');
    st.appendChild(el('span', 'ds-big', going === n.name ? 'Switching on' : (n.unknown ? 'not known yet' : (n.on ? 'On' : 'Off'))));
    if (!n.unknown && n.size) st.appendChild(el('span', 'muted small', bytes(n.size)));
    c.appendChild(st);
    c.appendChild(el('div', 'small ' + (n.failures ? 'bad' : 'muted'), n.unknown ? 'its health row says it within a few minutes once it runs this version'
      : (n.failures ? num(n.failures) + ' page(s) PostgreSQL found changed by the storage - see docs/the-database.md' : (n.on ? 'each page read is checked against its checksum' : 'a page the storage changed is read as it is, unsaid'))));
    /* Switched on from here (1.0.371) - by a full administrator, where the node says why not. */
    if (!n.on && !n.unknown && typeof n.why_not === 'string' && ADMIN && going !== n.name) {
      var act = el('div', 'ds-act');
      var btn = cmdButton(n.me && list.length > 1 ? 'Switch on here' : 'Switch on', 'shield', next && next.name === n.name ? 'primary' : '');
      btn.disabled = !!n.why_not;
      btn.onclick = function () { dsAsk(n, d); };
      act.appendChild(btn);
      if (n.why_not) act.appendChild(el('span', 'ds-why', n.why_not));
      else if (next && next.name === n.name && list.length > 1 && onN === 0) act.appendChild(el('span', 'ds-why', n.me ? 'then the other node' : 'first - the page stays up meanwhile'));
      c.appendChild(act);
    }
    grid.appendChild(c);
  });
  host.appendChild(grid);
  if (!all) {
    var how = el('details', 'ds-how');
    how.appendChild(el('summary', '', 'Or as root on the node'));
    var steps = el('ol', 'rv-steps');
    var a1 = el('li'); a1.appendChild(el('b', '', 'As root on ' + (list.length > 1 ? 'one node' : 'this server')));
    a1.appendChild(el('span', '', list.length > 1 ? 'It puts that node in maintenance, stops otp and PostgreSQL cleanly, writes a checksum into every page, starts both again and waits for the replication before it is back in service. The other node answers RADIUS meanwhile.'
      : 'It stops otp and PostgreSQL cleanly, writes a checksum into every page and starts both again. RADIUS does not answer for that while - seconds for a database this size.'));
    steps.appendChild(a1);
    if (list.length > 1) {
      var a2 = el('li'); a2.appendChild(el('b', '', 'Then on the other node'));
      a2.appendChild(el('span', '', 'The same command there, once the first is back in service.'));
      steps.appendChild(a2);
    }
    how.appendChild(steps);
    var line = 'sudo otp --pg-checksums on --yes';
    var box = el('div', 'after-cmd');
    box.appendChild(noI18n(el('code', 'mono', line)));
    var cp = cmdButton('Copy', 'copy', 'small after-copy');
    cp.onclick = function () { copyText(line, cp, 'the command is on the clipboard'); };
    box.appendChild(cp);
    how.appendChild(box);
    host.appendChild(how);
    host.appendChild(el('p', 'small muted ds-foot', 'Nothing in otp changes: the same rows, the same replication. Without a battery-backed write cache, or on a disk array that may say written before it is, the checksums are what tell you a page went wrong.'));
  }
  if (going) dsAgain(2000);
}
'''
s = s[:a] + NEW + s[b:]
open(W + 'admin.js', 'w').write(s)
print('ui js 371 ok')
