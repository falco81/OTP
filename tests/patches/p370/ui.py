"""1.0.370: the pages - a broken or stalled replication, the other node rebuilt from here,
the upgrade that waits on a node, the data checksums of each node."""
import pathlib, sys
W = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '/home/claude/build/out/otp-1.0.370/web')


def sub(f, pairs):
    p = W / f
    s = p.read_text()
    for a, b in pairs:
        if s.count(a) != 1:
            sys.exit('%s: %d of %r' % (f, s.count(a), a[:70]))
        s = s.replace(a, b)
    p.write_text(s)


JS = r'''
/* ---- a replication that does not go (1.0.370) --------------------------------------------------
   Two kinds: broken - PostgreSQL on the node that writes cannot read its own log where the other
   stands (a write the storage lost), retried every 5 s for ever - and stalled: not taken for a few
   minutes, with nothing said why. The first is put right only by rebuilding the node that reads;
   the second usually by itself. A picture of both directions, then what to do. */
function rpLane(dir, from, to, kind, words) {
  var lane = el('div', 'rp-lane ' + kind + ' ' + dir);
  var top = el('div', 'rp-lane-top');
  top.appendChild(noI18n(el('span', 'rp-lane-nm', from)));
  top.appendChild(rvIcon('next', 13, 'rp-lane-arrow'));
  top.appendChild(noI18n(el('span', 'rp-lane-nm', to)));
  lane.appendChild(top);
  var line = el('div', 'rp-line');
  line.appendChild(el('i', 'rp-dot'));
  lane.appendChild(line);
  lane.appendChild(el('div', 'rp-lane-words', words));
  return lane;
}
function rpNode(name, me, kind, words) {
  var n = el('div', 'rp-node ' + kind);
  var t = el('div', 'rp-node-top');
  t.appendChild(rvIcon('db', 18, 'rp-node-ic'));
  t.appendChild(noI18n(el('b', '', name)));
  if (me) t.appendChild(el('span', 'tag info', 'this page'));
  n.appendChild(t);
  n.appendChild(el('div', 'rp-node-words', words));
  return n;
}
function rpFlow(d, r) {
  var outB = (r.outgoing || []).some(function (x) { return x.broken; });
  var inB = (r.incoming || []).some(function (x) { return x.broken; });
  var outS = (r.stalled || []).some(function (x) { return x.dir === 'out'; });
  var inS = (r.stalled || []).some(function (x) { return x.dir === 'in'; });
  var outIdle = Math.max.apply(null, [0].concat((r.outgoing || []).map(function (x) { return x.idle_s || 0; })));
  var waiting = Math.max.apply(null, [0].concat((r.outgoing || []).map(function (x) { return x.behind || 0; })));
  var flow = el('div', 'rp-flow');
  flow.appendChild(rpNode(d.node, true, outB ? 'src-bad' : '', outB ? 'cannot read its own log for ' + (r.peer_name || r.peer) : 'writes, and keeps what ' + (r.peer_name || r.peer) + ' has not taken'));
  var lanes = el('div', 'rp-lanes');
  lanes.appendChild(rpLane('out', d.node, (r.peer_name || r.peer), outB ? 'bad' : (outS ? 'warn' : 'ok'),
    outB ? 'broken - nothing comes over' : (outS ? 'not taken for ' + span(outIdle) + ' · ' + bytes(waiting) + ' waiting' : 'goes over')));
  lanes.appendChild(rpLane('in', (r.peer_name || r.peer), d.node, inB ? 'bad' : (inS ? 'warn' : 'ok'),
    inB ? 'broken - nothing comes over' : (inS ? 'does not come here' : 'goes over')));
  flow.appendChild(lanes);
  flow.appendChild(rpNode((r.peer_name || r.peer), false, inB ? 'src-bad' : '', inB ? 'cannot read its own log for ' + d.node : (outB || outS ? 'misses what ' + d.node + ' wrote since' : 'takes what ' + d.node + ' writes')));
  return flow;
}
function rpRebuildPeer(d) {
  var peer = (d.replication || {}).peer_name || (d.replication || {}).peer || 'the other node';
  confirmThen('Rebuild ' + peer + ' from ' + d.node,
    'Everything in the database of <b>' + rvEsc(peer) + '</b> is replaced by what <b>' + rvEsc(d.node) + '</b> holds: its tables emptied, every row copied over, and both directions made afresh. ' +
    rvEsc(peer) + ' makes a copy of what it has first, and is out of service for the minute it takes - ' + rvEsc(d.node) + ' answers RADIUS meanwhile.<br><br>' +
    'It is done only if what comes into ' + rvEsc(peer) + ' really does not go; otherwise ' + rvEsc(peer) + ' refuses it.',
    'Rebuild ' + peer, function () {
      api('ha', {action: 'rebuild_peer'}).then(function (x) {
        toast('asked - ' + peer + ' takes it up within a few seconds', 'good');
        if (HA) { HA.peer_rebuild = x.rebuild; }
        RP.watch = Date.now();
        loadHa(true);
      }).catch(oops);
    }, true);
}
var RP = {watch: 0, timer: 0};
function rpProgress(d) {
  var j = d.peer_rebuild;
  if (!j) return null;
  var st = j.state || 'asked';
  var box = el('div', 'rp-prog ' + st);
  var head = el('div', 'rp-prog-head');
  head.appendChild(rvIcon(st === 'done' ? 'check' : (st === 'failed' || st === 'refused' ? 'cancel' : 'refresh'), 16, 'rp-prog-ic'));
  head.appendChild(el('b', '', ({asked: 'Asked of ' + j.node, running: j.node + ' is being rebuilt from ' + d.node,
    done: j.node + ' was rebuilt from ' + d.node, failed: 'The rebuild of ' + j.node + ' failed',
    refused: j.node + ' did not rebuild itself'})[st] || st));
  head.appendChild(el('span', 'muted small', ago(j.at)));
  box.appendChild(head);
  if (st === 'running' || st === 'asked') {
    var pc = j.whole ? Math.round(100 * Math.min(1, (j.done || 0) / j.whole)) : (st === 'asked' ? 2 : 6);
    box.appendChild(upBar(pc, '', null, true));
  }
  if (j.words) box.appendChild(el('div', 'rp-prog-words', j.words));
  if (st === 'done') box.appendChild(el('div', 'rp-prog-words', 'Both directions were made afresh - this card turns green within a minute.'));
  /* Followed every 3 s while it goes, and for a while after it was asked. */
  clearTimeout(RP.timer);
  if ((st === 'asked' || st === 'running') && Date.now() - (j.at * 1000) < 900000) {
    RP.timer = setTimeout(function () { if (HA && document.body.contains(box)) loadHa(true); }, 3000);
  }
  return box;
}
function rpHero(d, r) {
  var broken = (r.broken || [])[0];
  var stalled = (r.stalled || []).filter(function (x) { return !x.broken; })[0];
  var paused = (r.incoming || []).some(function (x) { return !x.enabled; });
  if (!broken && !stalled) return null;
  if (!broken && stalled && stalled.dir === 'in' && paused) return null;     /* paused by hand: Resume */
  var peer = r.peer_name || r.peer || 'the other node';
  var pub = broken ? (broken.dir === 'out' ? d.node : peer) : '';
  var sbr = broken ? (broken.dir === 'out' ? peer : d.node) : '';
  var box = el('div', 'rv-hero rp-hero ' + (broken ? 'crit' : 'warnish'));
  var side = el('div', 'rv-hero-side');
  side.appendChild(rvIcon(broken ? 'chain' : 'clock', 28, 'rv-hero-ic'));
  box.appendChild(side);
  var main = el('div', 'rv-hero-main');
  if (broken) {
    var why = (((broken.dir === 'out' ? (r.outgoing || []) : (r.incoming || [])).filter(function (x) { return x.broken; })[0] || {}).broken || {});
    main.appendChild(el('div', 'rv-kicker', 'Replication broken'));
    main.appendChild(el('h3', 'rv-title', 'Nothing comes over from ' + pub + ' to ' + sbr));
    main.appendChild(el('p', 'rv-lede', 'PostgreSQL on ' + pub + ' cannot read its own log at the place where ' + sbr +
      ' stands. It happens when the storage lost a write PostgreSQL had been told was safe - a host or a disk array switched off with its write cache not yet written. ' +
      'Trying again does not help: ' + sbr + ' has to be rebuilt from ' + pub + '.'));
    main.appendChild(rpFlow(d, r));
    var facts = el('div', 'rv-facts');
    var f1 = el('span', 'rv-fact'); f1.appendChild(rvIcon('clock', 14)); f1.appendChild(el('span', '', 'found')); f1.appendChild(el('span', '', ago(why.at || why.seen))); facts.appendChild(f1);
    if (why.slot) { var f2 = el('span', 'rv-fact'); f2.appendChild(rvIcon('chain', 14)); f2.appendChild(noI18n(el('span', 'mono', why.slot))); facts.appendChild(f2); }
    var other = broken.dir === 'out' ? (r.incoming || []) : (r.outgoing || []);
    var otherOk = other.length && other.every(function (x) { return broken.dir === 'out' ? (x.enabled && x.running && !x.broken) : (x.active && !x.broken); });
    var f3 = el('span', 'rv-fact ' + (otherOk ? 'good' : 'warn')); f3.appendChild(rvIcon(otherOk ? 'check' : 'flag', 14));
    f3.appendChild(el('span', '', otherOk ? 'the other way goes: ' + pub + ' has everything ' + sbr + ' wrote' : 'the other way does not go either'));
    facts.appendChild(f3);
    main.appendChild(facts);
    if (why.why) {
      var det = el('details', 'rp-said');
      det.appendChild(el('summary', '', 'What PostgreSQL says'));
      det.appendChild(noI18n(el('pre', 'lines', why.why)));
      main.appendChild(det);
    }
    var steps = el('ol', 'rv-steps');
    var s1 = el('li'); s1.appendChild(el('b', '', 'Rebuild ' + sbr + ' from ' + pub));
    s1.appendChild(el('span', '', sbr + ' copies what it has first, empties its tables and takes every row from ' + pub + '; both directions are made afresh. It is out of service for the minute it takes - ' + pub + ' answers RADIUS.'));
    steps.appendChild(s1);
    var s2 = el('li'); s2.appendChild(el('b', '', 'Then check'));
    s2.appendChild(el('span', '', 'This card turns green, and otp --ha-compare says the same on both nodes.'));
    steps.appendChild(s2);
    var s3 = el('li'); s3.appendChild(el('b', '', 'Look at the storage'));
    s3.appendChild(el('span', '', 'A write lost after a clean shutdown points at a write cache: the battery of a RAID controller, or a disk array or NAS that says written before it is. The same can hurt any database on it.'));
    steps.appendChild(s3);
    main.appendChild(steps);
    var prog = rpProgress(d);
    if (prog) main.appendChild(prog);
    if (ADMIN) {
      var row = el('div', 'btnrow rv-acts');
      var running = d.peer_rebuild && /^(asked|running)$/.test(d.peer_rebuild.state || '');
      var go = el('button', 'btn cmd danger', sbr === d.node ? 'Rebuild this node from ' + pub + '…' : 'Rebuild ' + sbr + ' from ' + pub + '…');
      go.type = 'button'; go.id = 'rp-rebuild';
      setButtonIcon(go, 'db');
      go.disabled = !!running;
      go.onclick = function () { if (sbr === d.node) { if ($('ha-resync')) $('ha-resync').onclick(); } else rpRebuildPeer(d); };
      row.appendChild(go);
      var cmd = el('div', 'after-cmd rp-cmd');
      var line = 'otp --maintenance on && otp --ha-resync --yes && otp --maintenance off';
      /* Shown a command a line, copied as one that stops at the first that fails. */
      cmd.appendChild(noI18n(el('code', 'mono rp-cmd-lines', 'otp --maintenance on &&\notp --ha-resync --yes &&\notp --maintenance off')));
      var cp = cmdButton('Copy', 'copy', 'small after-copy');
      cp.onclick = function () { copyText(line, cp, 'the command is on the clipboard'); };
      cmd.appendChild(cp);
      main.appendChild(row);
      main.appendChild(el('div', 'small muted rp-or', 'Or as root on ' + sbr + ':'));
      main.appendChild(cmd);
    }
  } else {
    var idle = stalled.dir === 'out';
    main.appendChild(el('div', 'rv-kicker', 'Replication waits'));
    main.appendChild(el('h3', 'rv-title', idle ? peer + ' does not take what ' + d.node + ' writes' : 'What ' + peer + ' writes does not come here'));
    main.appendChild(el('p', 'rv-lede rp-words', stalled.words || ''));
    main.appendChild(el('p', 'rv-lede', (idle
      ? 'It is kept here for ' + peer + ' and comes over by itself once it is taken again - a restart or a short cut is nothing. Longer than that, look at ' + peer + ': is otp and its PostgreSQL running there, and what does otp --ha-status say on it?'
      : 'Errors - what? below says what PostgreSQL said. A node that was only away goes on by itself.')));
    main.appendChild(rpFlow(d, r));
  }
  box.appendChild(main);
  return box;
}
'''

sub('assets/admin.js', [(
    """  host.appendChild(haLinkBar(d));
  var rows = [];
  (r.incoming || []).forEach(function (x) {""",
    """  host.appendChild(haLinkBar(d));
  var hero = rpHero(d, r);                          /* broken or waiting (1.0.370) */
  if (hero) host.appendChild(hero);
  else if (d.peer_rebuild && Date.now() / 1000 - (d.peer_rebuild.at || 0) < 1800) {
    var pr = rpProgress(d);
    if (pr) host.appendChild(pr);
  }
  var rows = [];
  (r.incoming || []).forEach(function (x) {"""), (
    """    rows.push({dir: 'in', from: r.peer, to: d.node, state: !x.enabled ? 'paused' : (x.running ? 'running' : 'not running'),
               ok: x.enabled && x.running,""",
    """    rows.push({dir: 'in', from: (r.peer_name || r.peer), to: d.node, state: x.broken ? 'broken - rebuild this node' : (!x.enabled ? 'paused' : (x.running ? 'running' : 'not running')),
               ok: x.enabled && x.running && !x.broken,"""), (
    """    rows.push({dir: 'out', from: d.node, to: r.peer, state: x.wal_status === 'lost' ? 'lost - rebuild the other node'
               : (x.active ? 'taken' : 'waiting for the other node'), ok: x.active && x.wal_status !== 'lost',""",
    """    rows.push({dir: 'out', from: d.node, to: (r.peer_name || r.peer), state: x.broken ? 'broken - rebuild the other node' : (x.wal_status === 'lost' ? 'lost - rebuild the other node'
               : (x.active ? 'taken' : ((x.idle_s || 0) >= 180 ? 'not taken for ' + span(x.idle_s) : 'waiting for the other node'))),
               ok: x.active && x.wal_status !== 'lost' && !x.broken,"""), (
    """function drawHaAddr(d, live) {""",
    JS.strip('\n') + """
function drawHaAddr(d, live) {"""), (
    """  if (/duplicate key value violates unique constraint/i.test(t))""",
    """  /* Before 'could not receive data from WAL stream' (1.0.370): the same line ends in this, and it
     was said to need nothing - for a day of errors every 5 s. */
  if (/could not find record (while sending logically-decoded data|for logical decoding)|invalid record length at|invalid magic number|invalid resource manager ID|requested WAL segment \\S+ has already been removed|record with incorrect prev-link/i.test(t)) return 'BROKEN: PostgreSQL on the other node cannot read its own log where this node stands - a write its storage lost. It does not go on by itself: rebuild this node from the other (Settings → High availability → Rebuild).';
  if (/duplicate key value violates unique constraint/i.test(t))"""), (
    """  } else if (UPG.reloading) {""",
    """  } else if (p && p.stuck && state === 'running') {
    /* A node that never took up its turn (1.0.370): why, and the way out, not "waiting" for good. */
    var sk = el('div', 'upband-stuck');
    sk.appendChild(rvIcon('flag', 15));
    sk.appendChild(el('span', '', p.stuck.node + ' never began its part - nothing was changed on any node yet.'));
    if (ADMIN) {
      var go2 = el('a', 'fgo', 'Open High availability');
      go2.href = '#settings/ha';
      sk.appendChild(go2);
    }
    line.appendChild(sk);
  } else if (UPG.reloading) {"""), (
    """    (upTable.querySelector('table') || upTable).classList.add('up-plan-table');
    ph.appendChild(upTable);""",
    """    (upTable.querySelector('table') || upTable).classList.add('up-plan-table');
    ph.appendChild(upTable);
    if (plan.stuck && plan.state === 'running') {
      var stk = el('div', 'up-stuck');
      stk.appendChild(rvIcon('flag', 18, 'up-stuck-ic'));
      var sw = el('div', '');
      sw.appendChild(el('b', '', plan.stuck.node + ' has not begun its part for ' + span(plan.stuck.for_s)));
      sw.appendChild(el('div', '', plan.stuck.why || ''));
      sw.appendChild(el('div', 'small muted', 'Nothing was changed on any node yet. Stop it below, put the cause right, and start it again.'));
      stk.appendChild(sw);
      ph.appendChild(stk);
    }"""), (
    """function loadDbTls() {""",
    r"""/* The data checksums of each node (1.0.370): PostgreSQL then says a page the storage changed under
   it, instead of reading it as it is. Switched on by root on each node in turn, the other answering. */
function loadDbSums() {
  var card = $('db-sums-card');
  if (!card) return;
  api('dbsums').then(function (d) {
    var list = d.checksums || [];
    card.hidden = d.engine !== 'postgres' || !list.length;
    if (card.hidden) return;
    var all = list.every(function (n) { return n.on; });
    var fails = list.reduce(function (m, n) { return m + (n.failures || 0); }, 0);
    var said = $('db-sums-said');
    var onN = list.filter(function (n) { return n.on; }).length;
    said.textContent = fails ? num(fails) + ' damaged page(s) found' : (all ? (list.length > 1 ? 'on every node' : 'on') : (onN ? 'on ' + num(onN) + ' of ' + num(list.length) + ' nodes' : 'off'));
    said.className = 'right ' + (fails ? 'bad' : (all ? 'good' : 'warn'));
    var host = $('db-sums');
    clear(host);
    var grid = el('div', 'ds-grid');
    list.forEach(function (n) {
      var c = el('div', 'ds-node ' + (n.unknown ? 'unknown' : (n.failures ? 'bad' : (n.on ? 'on' : 'off'))));
      var top = el('div', 'ds-top');
      top.appendChild(rvIcon(n.on ? 'shield' : 'db', 18, 'ds-ic'));
      top.appendChild(noI18n(el('b', '', n.name || '')));
      if (n.me) top.appendChild(el('span', 'tag info', 'this page'));
      c.appendChild(top);
      var st = el('div', 'ds-state');
      st.appendChild(el('span', 'ds-big', n.unknown ? 'not known yet' : (n.on ? 'On' : 'Off')));
      if (!n.unknown && n.size) st.appendChild(el('span', 'muted small', bytes(n.size)));
      c.appendChild(st);
      c.appendChild(el('div', 'small ' + (n.failures ? 'bad' : 'muted'), n.unknown ? 'its health row says it within a few minutes once it runs this version'
        : (n.failures ? num(n.failures) + ' page(s) PostgreSQL found changed by the storage - see docs/the-database.md' : (n.on ? 'each page read is checked against its checksum' : 'a page the storage changed is read as it is, unsaid'))));
      grid.appendChild(c);
    });
    host.appendChild(grid);
    if (!all) {
      var how = el('div', 'ds-how');
      how.appendChild(el('b', '', list.length > 1 ? 'Switching them on, one node at a time' : 'Switching them on'));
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
      how.appendChild(el('p', 'small muted', 'Nothing in otp changes: the same rows, the same replication. Without a battery-backed write cache, or on a disk array that may say written before it is, the checksums are what tell you a page went wrong.'));
      host.appendChild(how);
    }
  }).catch(function () { card.hidden = true; });
}
function loadDbTls() {"""), (
    """    loadDbTls();                                        /* encryption to the server (1.0.170) */""",
    """    loadDbTls();                                        /* encryption to the server (1.0.170) */
    loadDbSums();                                       /* the data checksums (1.0.370) */""")])

sub('admin/index.php', [(
    """    <div class="card full"><div id="sect-db"></div></div>
""",
    """    <div class="card full"><div id="sect-db"></div></div>

    <div class="card full" id="db-sums-card" hidden>
      <h2>Data checksums <span class="right" id="db-sums-said"></span></h2>
      <p class="note">With them PostgreSQL checks every page it reads against a checksum written
        with it, and says so when the storage changed a page under it - a lost or torn write
        after a power cut, a write cache that said written too early. Without them such a page is
        read as it is, and nothing tells.</p>
      <div id="db-sums"></div>
    </div>
""")])

CSS = r'''
/* A replication that does not go (1.0.370) */
.rp-hero .rv-lede{margin-bottom:14px}
.rp-hero .rp-words{margin-bottom:6px;font-weight:600}
.rp-flow{display:grid;grid-template-columns:minmax(0,1fr) minmax(180px,1.35fr) minmax(0,1fr);gap:14px;align-items:stretch;
  margin:2px 0 16px;max-width:920px}
.rp-node{border:1px solid var(--line);border-radius:var(--r);padding:12px 14px;background:var(--panel2);min-width:0;
  display:flex;flex-direction:column;gap:6px;justify-content:center}
.rp-node.src-bad{border-color:rgba(248,81,73,.55);box-shadow:0 0 0 1px rgba(248,81,73,.18) inset}
.rp-node-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rp-node-top b{font-size:15px}
.rp-node-ic{color:var(--accent)}
.rp-node.src-bad .rp-node-ic{color:var(--crit)}
.rp-node-words{font-size:12.5px;color:var(--tx-dim);line-height:1.4}
.rp-lanes{display:flex;flex-direction:column;justify-content:center;gap:12px;min-width:0}
.rp-lane{--c:var(--ok);display:flex;flex-direction:column;gap:5px;min-width:0}
.rp-lane.warn{--c:var(--warn)}
.rp-lane.bad{--c:var(--crit)}
.rp-lane-top{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--tx-dim);font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.rp-lane.in .rp-lane-top{justify-content:flex-end}
.rp-lane-arrow{color:var(--c)}
.rp-line{position:relative;height:4px;border-radius:4px;background:var(--c);opacity:.9;overflow:visible}
.rp-line::after{content:"";position:absolute;right:-2px;top:50%;transform:translateY(-50%);border:6px solid transparent;
  border-left:9px solid var(--c);border-right:0}
.rp-lane.in .rp-line::after{right:auto;left:-2px;border-left:0;border-right:9px solid var(--c)}
.rp-lane.bad .rp-line{background:repeating-linear-gradient(90deg,var(--c) 0 10px,transparent 10px 18px)}
.rp-lane.bad .rp-line::before{content:"\00d7";position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);
  width:20px;height:20px;border-radius:50%;background:var(--crit);color:#fff;font-weight:700;font-size:14px;line-height:20px;
  text-align:center;box-shadow:0 0 0 4px rgba(248,81,73,.18)}
.rp-lane.warn .rp-line{background:repeating-linear-gradient(90deg,var(--c) 0 6px,transparent 6px 10px)}
.rp-dot{position:absolute;top:50%;width:8px;height:8px;margin-top:-4px;border-radius:50%;background:#fff;opacity:0}
.rp-lane.ok .rp-dot{opacity:.9;animation:rp-go 2.4s linear infinite}
.rp-lane.ok.in .rp-dot{animation-name:rp-back}
@keyframes rp-go{from{left:0}to{left:calc(100% - 8px)}}
@keyframes rp-back{from{left:calc(100% - 8px)}to{left:0}}
@media (prefers-reduced-motion: reduce){.rp-lane.ok .rp-dot{animation:none;opacity:0}}
.rp-lane-words{font-size:12.5px;color:var(--c);font-weight:600;line-height:1.3}
.rp-lane.in .rp-lane-words{text-align:right}
.rv-fact.good{color:var(--ok);border-color:rgba(63,185,80,.45)}
.rp-said{margin:0 0 12px;max-width:920px}
.rp-said summary{cursor:pointer;color:var(--tx-dim);font-size:13px}
.rp-said pre{white-space:pre-wrap;word-break:break-word;margin:6px 0 0;font-size:12px}
.rp-or{margin:10px 0 4px}
.rp-cmd{max-width:620px}
.rp-cmd-lines{white-space:pre;overflow-x:auto}
.rp-prog{border:1px solid var(--line);border-radius:var(--r);padding:12px 14px;margin:0 0 14px;max-width:920px;background:var(--panel2)}
.rp-prog.done{border-color:rgba(63,185,80,.5)}
.rp-prog.failed,.rp-prog.refused{border-color:rgba(248,81,73,.5)}
.rp-prog-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}
.rp-prog-head .muted{margin-left:auto}
.rp-prog-ic{color:var(--accent)}
.rp-prog.running .rp-prog-ic,.rp-prog.asked .rp-prog-ic{animation:rp-spin 1.2s linear infinite}
.rp-prog.done .rp-prog-ic{color:var(--ok)}
.rp-prog.failed .rp-prog-ic,.rp-prog.refused .rp-prog-ic{color:var(--crit)}
@keyframes rp-spin{to{transform:rotate(360deg)}}
.rp-prog-words{font-size:13px;color:var(--tx-dim);margin-top:6px}
.upband-stuck{display:flex;align-items:center;gap:8px;flex-wrap:wrap;color:var(--warn)}
.upband-stuck .fgo{margin-left:4px}
.up-stuck{display:flex;gap:12px;align-items:flex-start;margin:12px 0 0;padding:12px 14px;border-radius:var(--r);
  border:1px solid rgba(210,153,34,.5);background:linear-gradient(135deg,rgba(210,153,34,.13),rgba(210,153,34,.03) 60%)}
.up-stuck b{display:block;margin-bottom:2px}
.up-stuck-ic{color:var(--warn);flex:none;margin-top:1px}
/* The data checksums of each node (1.0.370) */
.ds-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:4px 0 14px}
.ds-node{border:1px solid var(--line);border-radius:var(--r);padding:14px 16px;background:var(--panel2);display:flex;flex-direction:column;gap:6px}
.ds-node.on{border-color:rgba(63,185,80,.5);background:linear-gradient(135deg,rgba(63,185,80,.10),transparent 65%)}
.ds-node.off{border-color:rgba(210,153,34,.45)}
.ds-node.bad{border-color:rgba(248,81,73,.55);background:linear-gradient(135deg,rgba(248,81,73,.12),transparent 65%)}
.ds-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.ds-top b{font-size:15px}
.ds-ic{color:var(--tx-dim)}
.ds-node.on .ds-ic{color:var(--ok)}
.ds-node.off .ds-ic{color:var(--warn)}
.ds-node.bad .ds-ic{color:var(--crit)}
.ds-state{display:flex;align-items:baseline;gap:10px}
.ds-big{font-size:22px;font-weight:600}
.ds-node.on .ds-big{color:var(--ok)}
.ds-node.off .ds-big{color:var(--warn)}
.ds-node.unknown .ds-big{font-size:15px;color:var(--tx-dim);font-weight:500}
.ds-how{border-top:1px solid var(--line);padding-top:12px}
.ds-how > b{display:block;margin-bottom:10px}
@media (max-width: 760px){
  .rp-flow{grid-template-columns:1fr;gap:10px}
  .rp-lanes{padding:4px 2px}
}
'''
p = W / 'assets/otp.css'
s = p.read_text()
if '/* A replication that does not go (1.0.370) */' not in s:
    p.write_text(s.rstrip('\n') + '\n' + CSS)
print('ui 370 ok')
