"""1.0.360 (web, OUTDIR): Settings -> High availability -> Snapshots and disk backups; healthz degraded."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])
W = OUT / 'web'


def edit(path, pairs):
    p = W / path
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (path, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


# ---- healthz: a node put back to a snapshot is degraded (asked for: check=all) ----------------
edit('healthz.php', [("""echo "ok $node\\n";""", """if ($check === 'all' && !empty($got['reverted'])) {
    // Put back to an older copy of its disk (1.0.360): its database drifts from the other's.
    http_response_code(503);
    echo "degraded: put back to a snapshot on $node - rebuild it from the other node\\n";
    exit;
}
echo "ok $node\\n";""")])

# ---- two icons ---------------------------------------------------------------------------------
edit('assets/core.js', [("""var ICONS = {
""", """var ICONS = {
  /* Two links of a chain: the heartbeats' chain (1.0.360). */
  chain: '<path d="M9.5 14.5l5-5"/><path d="M11 6.5l1.6-1.6a4 4 0 0 1 5.7 5.7L16.7 12.2"/><path d="M13 17.5l-1.6 1.6a4 4 0 0 1-5.7-5.7L7.3 11.8"/>',
  /* Back in time: a node put back to a snapshot (1.0.360). */
  rewind: '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6"/><path d="M3 4v4.5h4.5"/><path d="M12 7.5V12l3 2"/>',
""")])

# ---- the card ----------------------------------------------------------------------------------
edit('admin/index.php', [("""    <div class="card full" id="ha-addr-card" hidden>""", """    <div class="card full rv-card" id="rv-card" hidden>
      <h2>Snapshots and disk backups <span class="right" id="rv-said"></span></h2>
      <p class="note">A node put back to a snapshot of its virtual machine (VMware, Hyper-V,
        Veeam) or to a disk backup comes back behind what the other node already took from it, and
        the two databases drift apart without an error anywhere. Each heartbeat carries a link of a
        chain the other node checks, so both nodes know within a minute.</p>
      <div id="rv-body"></div>
    </div>
    <div class="card full" id="ha-addr-card" hidden>""")])

edit('assets/admin.js', [
    ("""    drawHaRep(d, !!live);
""", """    drawHaRep(d, !!live);
    drawRevert(d, !!live);
"""),
    ("""function drawHaRep(d, live) {
""", r"""/* ---- A node put back to an older copy of its disk (1.0.360) --------------------------------
   The chain in the heartbeats: told for certain, never guessed. The card shows both nodes'
   chains as checked by the other, and - when one went back - what is missing and the way out
   (its Rebuild). */
function rvEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
  });
}
function rvIcon(key, size, cls) {
  var s = el('span', 'rv-ic' + (cls ? ' ' + cls : ''));
  s.innerHTML = iconMarkup(key, size || 18);
  return s;
}
function drawRevert(d, live) {
  var card = $('rv-card');
  if (!card) return;
  var rv = d.revert || {};
  card.hidden = !rv.on;
  if (!rv.on) return;
  var peer = ((d.nodes || []).filter(function (n) { return !n.me; })[0] || {}).name ||
    (d.replication && d.replication.peer) || '';
  var mine = rv.self, others = rv.others || {}, forks = rv.forks || {};
  var bad = [];
  Object.keys(forks).forEach(function (k) { if (bad.indexOf(k) < 0) bad.push(k); });
  Object.keys(others).forEach(function (k) { if (bad.indexOf(k) < 0) bad.push(k); });
  var said = $('rv-said');
  if (mine) { said.textContent = 'this node went back'; said.className = 'right bad'; }
  else if (bad.length) { said.textContent = bad.join(', ') + ' went back'; said.className = 'right bad'; }
  else if ((rv.checking || []).length) { said.textContent = 'checking…'; said.className = 'right warn'; }
  else { said.textContent = 'neither node went back'; said.className = 'right good'; }
  card.classList.toggle('rv-alarm', !!(mine || bad.length));
  liveFill($('rv-body'), function (host) {
    if (mine) host.appendChild(rvHeroSelf(d, rv, mine, peer));
    bad.forEach(function (k) { host.appendChild(rvHeroPeer(d, k, forks[k], others[k])); });
    host.appendChild(rvChains(d, rv, peer));
    host.appendChild(rvModes(rv));
  }, live);
}
function rvTimeline(seen, here, words) {
  /* What this node still has, and what the other node already took from it that is gone: a bar,
     and a legend under it - nothing written over the bar, so nothing is cut or overlaps. */
  var wrap = el('div', 'rv-tl');
  var track = el('div', 'rv-tl-track');
  var all = Math.max(seen, 1), kept = Math.max(0, Math.min(here, seen));
  var keptPc = Math.max(10, Math.min(86, Math.round(kept / all * 100)));
  var a = el('div', 'rv-tl-kept'); a.style.width = keptPc + '%';
  var b = el('div', 'rv-tl-gone'); b.style.width = (100 - keptPc) + '%';
  track.appendChild(a); track.appendChild(b);
  wrap.appendChild(track);
  var legend = el('div', 'rv-tl-legend');
  var k = el('div', 'rv-tl-key kept');
  k.appendChild(el('i', 'rv-tl-sw'));
  var kw = el('div', ''); kw.appendChild(el('b', '', 'Still here'));
  kw.appendChild(el('span', 'mono', 'up to heartbeat ' + num(here))); k.appendChild(kw);
  var g = el('div', 'rv-tl-key gone');
  g.appendChild(el('i', 'rv-tl-sw'));
  var gw = el('div', ''); gw.appendChild(el('b', '', 'Gone from this node'));
  gw.appendChild(el('span', 'mono', 'heartbeats ' + num(here + 1) + '–' + num(seen)));
  gw.appendChild(el('span', 'rv-tl-least', 'at least ' + words)); g.appendChild(gw);
  legend.appendChild(k); legend.appendChild(g);
  wrap.appendChild(legend);
  return wrap;
}
function rvHeroSelf(d, rv, me, peer) {
  var box = el('div', 'rv-hero crit');
  var side = el('div', 'rv-hero-side');
  side.appendChild(rvIcon('rewind', 28, 'rv-hero-ic'));
  box.appendChild(side);
  var main = el('div', 'rv-hero-main');
  main.appendChild(el('div', 'rv-kicker', 'Put back to an older copy of its disk'));
  main.appendChild(el('h3', 'rv-title', 'This node went back in time'));
  var by = me.by || peer || 'the other node';
  main.appendChild(el('p', 'rv-lede', by + ' had already taken heartbeat ' + num(me.seen_s) +
    ' from this node; this node remembers only ' + num(me.here_s) + '. At least ' + (me.behind_words || '?') +
    ' of what was written here is not on it, and what ' + by + ' wrote since partly never comes over - the two databases drift apart.'));
  if (me.seen_s > me.here_s) main.appendChild(rvTimeline(me.seen_s, me.here_s, me.behind_words || '?'));
  var facts = el('div', 'rv-facts');
  var f1 = el('span', 'rv-fact'); f1.appendChild(rvIcon('clock', 14)); f1.appendChild(el('span', '', 'found')); f1.appendChild(el('span', '', ago(me.at))); facts.appendChild(f1);
  var f2 = el('span', 'rv-fact'); f2.appendChild(rvIcon('chain', 14));
  f2.appendChild(el('span', '', me.how === 'told' ? 'said by ' + by : 'proved by the chain ' + by + ' holds')); facts.appendChild(f2);
  if (rv.aside) { var f3 = el('span', 'rv-fact warn'); f3.appendChild(rvIcon('power', 14)); f3.appendChild(el('span', '', 'stepped aside: ' + by + ' answers RADIUS')); facts.appendChild(f3); }
  main.appendChild(facts);
  var steps = el('ol', 'rv-steps');
  var s1 = el('li'); s1.appendChild(el('b', '', 'Rebuild this node from ' + by));
  s1.appendChild(el('span', '', 'Its tables emptied and every row copied over from ' + by + ', both directions made afresh. A copy of what is here is made first.'));
  steps.appendChild(s1);
  var s2 = el('li'); s2.appendChild(el('b', '', 'Then check'));
  s2.appendChild(el('span', '', 'This card turns green, and otp --ha-compare says the same on both nodes.'));
  steps.appendChild(s2);
  main.appendChild(steps);
  if (ADMIN) {
    var row = el('div', 'btnrow rv-acts');
    var go = el('button', 'btn cmd danger', 'Rebuild this node from ' + by + '…'); go.type = 'button';
    setButtonIcon(go, 'db');
    go.onclick = function () { if ($('ha-resync')) $('ha-resync').onclick(); };
    var no = el('button', 'btn cmd', 'It was not put back…'); no.type = 'button';
    no.onclick = function () { rvSetAside(d); };
    row.appendChild(go); row.appendChild(no);
    main.appendChild(row);
  }
  box.appendChild(main);
  return box;
}
function rvHeroPeer(d, name, fork, own) {
  var box = el('div', 'rv-hero warnish');
  var side = el('div', 'rv-hero-side');
  side.appendChild(rvIcon('rewind', 26, 'rv-hero-ic'));
  box.appendChild(side);
  var main = el('div', 'rv-hero-main');
  main.appendChild(el('div', 'rv-kicker', 'The other node'));
  main.appendChild(el('h3', 'rv-title', name + ' went back to an older copy of its disk'));
  if (fork) {
    main.appendChild(el('p', 'rv-lede', 'Its heartbeat came back as ' + num(fork.to_s) + ' after ' + num(fork.from_s) +
      ' had been seen here: what it wrote since partly does not reach this node, and what this node wrote meanwhile is not on it.'));
  } else {
    main.appendChild(el('p', 'rv-lede', name + ' found it by itself: at least ' + ((own && own.behind_words) || '?') + ' of what was written on it is missing.'));
  }
  var how = el('p', 'rv-how');
  how.appendChild(document.createTextNode('Rebuild it from this node - on ' + name + ': Settings → High availability → Rebuild this node from the other.'));
  main.appendChild(how);
  var facts = el('div', 'rv-facts');
  var f1 = el('span', 'rv-fact'); f1.appendChild(rvIcon('clock', 14)); f1.appendChild(el('span', '', 'found')); f1.appendChild(el('span', '', ago((fork || own || {}).at))); facts.appendChild(f1);
  if (own && own.aside) { var f2 = el('span', 'rv-fact warn'); f2.appendChild(rvIcon('power', 14)); f2.appendChild(el('span', '', 'stepped aside - this node answers RADIUS')); facts.appendChild(f2); }
  main.appendChild(facts);
  if (ADMIN && fork) {
    var row = el('div', 'btnrow rv-acts');
    var no = el('button', 'btn cmd', 'Set aside…'); no.type = 'button';
    no.onclick = function () {
      confirmThen('Set aside what was found about ' + name, 'Only when the other node was rebuilt by other means, or you are sure it was not put back. This node takes its chain as it is from now on.', 'Set it aside', function () {
        api('ha', {action: 'revert_forget', name: name}).then(function (r) { toast(r.message, 'good'); loadHa(); }).catch(oops);
      });
    };
    row.appendChild(no);
    main.appendChild(row);
  }
  box.appendChild(main);
  return box;
}
function rvSetAside(d) {
  confirmThen('It was not put back?', 'Only when you are sure that this node was not put back to an older copy of its disk. If it was, its database stays apart from the other node’s for good - rebuild it instead.', 'It was not', function () {
    confirmThen('Set it aside for good', 'Both nodes start new chains and check each other again from now on. What was found is written down as an event.', 'Set it aside', function () {
      api('ha', {action: 'revert_set_aside'}).then(function (r) { toast(r.message, 'good'); loadHa(); }).catch(oops);
    });
  }, false);
}
function rvChains(d, rv, peer) {
  /* Each node's chain, as the other one checks it. */
  var wrap = el('div', 'rv-chains');
  var watching = rv.watching || {}, chains = rv.chains || {}, forks = rv.forks || {}, others = rv.others || {};
  function tile(name, me, s, ok, words) {
    var t = el('div', 'rv-node' + (ok === false ? ' bad' : (ok === null ? ' wait' : '')));
    var top = el('div', 'rv-node-top');
    top.appendChild(noI18n(el('b', '', name)));
    if (me) top.appendChild(el('span', 'tag info', 'this page'));
    t.appendChild(top);
    var big = el('div', 'rv-node-n');
    big.appendChild(el('span', 'rv-node-k', 'heartbeat'));
    big.appendChild(el('span', 'mono', s != null ? num(s) : '–'));
    t.appendChild(big);
    var line = el('div', 'rv-node-line ' + (ok === false ? 'bad' : (ok === null ? 'muted' : 'good')));
    line.appendChild(rvIcon(ok === false ? 'close' : (ok === null ? 'clock' : 'check'), 15));
    line.appendChild(el('span', '', words));
    t.appendChild(line);
    return t;
  }
  var meBad = !!rv.self;
  wrap.appendChild(tile(d.node, true, rv.s, meBad ? false : (peer && chains[peer] === false ? null : true),
    meBad ? 'went back - see above' : (peer && chains[peer] === false ? 'not checked: ' + peer + ' runs a version before 1.0.360'
      : (peer ? 'its chain checked by ' + peer : 'no other node yet'))));
  var link = el('div', 'rv-link' + ((meBad || (peer && (forks[peer] || others[peer]))) ? ' broken' : ''));
  link.appendChild(rvIcon('chain', 20));
  link.appendChild(el('span', '', (meBad || (peer && (forks[peer] || others[peer]))) ? 'apart' : 'checked both ways'));
  wrap.appendChild(link);
  if (peer) {
    var pBad = !!(forks[peer] || others[peer]);
    var known = chains[peer] !== false && watching[peer];
    wrap.appendChild(tile(peer, false, watching[peer] ? watching[peer].s : null, pBad ? false : (known ? true : null),
      pBad ? 'went back - see above' : (known ? 'its chain checked here' : (chains[peer] === false ? 'a version before 1.0.360: no chain yet' : 'waiting for its next heartbeat'))));
  }
  return wrap;
}
function rvModes(rv) {
  /* What a node does once it knows it went back: warn (as until now), or also step aside. */
  var box = el('div', 'rv-modes');
  box.appendChild(el('div', 'rv-modes-h', 'When a node finds it went back'));
  var grid = el('div', 'rv-mode-grid');
  [{k: 'warn', icon: 'bell', t: 'Warn', tag: 'as until now',
    w: 'An event, the problem on top of every page, a mail of the alerts and healthz?check=all degraded. RADIUS goes on answering on both nodes.'},
   {k: 'aside', icon: 'power', t: 'Step aside until rebuilt',
    w: 'All of that, and the node that went back is out of service: RADIUS not answered there, the VIP address to the other node - only while the other node answers. Over by itself once rebuilt.'}
  ].forEach(function (m) {
    var on = rv.mode === m.k;
    var b = el('button', 'rv-mode' + (on ? ' on' : ''));
    b.type = 'button';
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    var head = el('span', 'rv-mode-top');
    head.appendChild(rvIcon(m.icon, 17));
    head.appendChild(el('b', '', m.t));
    if (m.tag) head.appendChild(el('span', 'tag', m.tag));
    var dot = el('span', 'rv-mode-dot'); head.appendChild(dot);
    b.appendChild(head);
    b.appendChild(el('span', 'rv-mode-words', m.w));
    b.disabled = !ADMIN;
    b.onclick = function () {
      if (on) return;
      var go = function () {
        api('ha', {action: 'revert_mode', mode: m.k}).then(function (r) { toast(r.message, 'good'); loadHa(); }).catch(oops);
      };
      if (m.k === 'aside') confirmThen('Step aside until rebuilt', 'A node that went back stops answering RADIUS until it is rebuilt - only while the other node answers, so never both. Both nodes follow it within seconds.', 'Step aside then', go, false);
      else go();
    };
    grid.appendChild(b);
  });
  box.appendChild(grid);
  return box;
}

function drawHaRep(d, live) {
"""),
])

# ---- the look ----------------------------------------------------------------------------------
css = W / 'assets/otp.css'
css.write_text(css.read_text() + r"""
/* ==========================================================================
   Snapshots and disk backups (1.0.360): Settings -> High availability
   ====================================================================== */
.rv-card.rv-alarm{border-color:rgba(248,81,73,.45);box-shadow:0 0 0 1px rgba(248,81,73,.18) inset}
.rv-ic{display:inline-flex;align-items:center;justify-content:center;flex:none;line-height:0}
.rv-hero{display:flex;gap:18px;padding:18px 20px;margin:4px 0 16px;border-radius:var(--r);
  border:1px solid var(--line);position:relative;overflow:hidden}
.rv-hero.crit{border-color:rgba(248,81,73,.5);
  background:linear-gradient(135deg,rgba(248,81,73,.16),rgba(248,81,73,.05) 55%,rgba(163,113,247,.06))}
.rv-hero.warnish{border-color:rgba(210,153,34,.5);
  background:linear-gradient(135deg,rgba(210,153,34,.15),rgba(210,153,34,.04) 60%)}
.rv-hero-side{flex:none}
.rv-hero-ic{width:52px;height:52px;border-radius:50%;color:var(--crit);
  background:rgba(248,81,73,.14);box-shadow:0 0 0 6px rgba(248,81,73,.07)}
.rv-hero.warnish .rv-hero-ic{color:var(--warn);background:rgba(210,153,34,.14);box-shadow:0 0 0 6px rgba(210,153,34,.07)}
.rv-hero-main{flex:1;min-width:0}
.rv-kicker{font-size:11.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--crit);font-weight:600}
.rv-hero.warnish .rv-kicker{color:var(--warn)}
.rv-title{margin:3px 0 6px;font-size:19px;line-height:1.3}
.rv-lede{margin:0 0 12px;color:var(--tx);max-width:880px}
.rv-how{margin:0 0 10px;color:var(--tx-dim)}
.rv-tl{margin:6px 0 14px;max-width:880px}
.rv-tl-track{display:flex;height:30px;border-radius:9px;overflow:hidden;border:1px solid var(--line);background:var(--panel2)}
.rv-tl-kept{background:linear-gradient(90deg,rgba(88,166,255,.22),rgba(88,166,255,.4))}
.rv-tl-gone{min-width:0;
  background:repeating-linear-gradient(-45deg,rgba(248,81,73,.42) 0 7px,rgba(248,81,73,.16) 7px 14px);
  border-left:2px solid var(--crit);box-shadow:inset 0 0 0 1px rgba(248,81,73,.25)}
.rv-tl-legend{display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px 24px;margin-top:10px;font-size:12.5px}
.rv-tl-key{display:flex;align-items:flex-start;gap:9px;color:var(--tx-dim)}
.rv-tl-key.gone{text-align:right;flex-direction:row-reverse}
.rv-tl-key > div{display:flex;flex-direction:column;gap:1px}
.rv-tl-key b{color:var(--tx);font-weight:600}
.rv-tl-key.gone b{color:#ffb4ae}
.rv-tl-least{color:#ffb4ae;font-weight:600}
.rv-tl-sw{flex:none;width:14px;height:14px;border-radius:4px;margin-top:2px}
.rv-tl-key.kept .rv-tl-sw{background:rgba(88,166,255,.45);border:1px solid rgba(88,166,255,.6)}
.rv-tl-key.gone .rv-tl-sw{background:repeating-linear-gradient(-45deg,rgba(248,81,73,.6) 0 3px,rgba(248,81,73,.2) 3px 6px);border:1px solid var(--crit)}
.rv-facts{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
.rv-fact{display:inline-flex;align-items:center;gap:6px;font-size:12.5px;padding:3px 10px;border-radius:999px;
  background:rgba(255,255,255,.04);border:1px solid var(--line);color:var(--tx-dim)}
.rv-fact.warn{color:var(--warn);border-color:rgba(210,153,34,.45)}
.rv-steps{margin:0 0 14px;padding:0;list-style:none;counter-reset:rv;display:grid;gap:8px;max-width:880px}
.rv-steps li{counter-increment:rv;display:grid;grid-template-columns:28px 1fr;column-gap:10px;align-items:start}
.rv-steps li::before{content:counter(rv);grid-row:span 2;width:24px;height:24px;border-radius:50%;
  display:flex;align-items:center;justify-content:center;font-size:12.5px;font-weight:700;
  background:var(--panel2);border:1px solid var(--line);color:var(--tx)}
.rv-steps li b{display:block}
.rv-steps li span{color:var(--tx-dim);font-size:13.5px}
.rv-acts{margin-top:4px}
.rv-chains{display:grid;grid-template-columns:1fr auto 1fr;gap:12px;align-items:stretch;margin:4px 0 16px}
.rv-node{border:1px solid var(--line);border-radius:var(--r);padding:14px 16px;background:var(--panel2);min-width:0}
.rv-node.bad{border-color:rgba(248,81,73,.55);box-shadow:0 0 0 1px rgba(248,81,73,.2) inset}
.rv-node.wait{opacity:.85}
.rv-node-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rv-node-top b{font-size:15px}
.rv-node-n{display:flex;align-items:baseline;gap:8px;margin:8px 0 6px}
.rv-node-n .mono{font-size:22px;font-weight:600;letter-spacing:.01em}
.rv-node-k{font-size:12px;color:var(--tx-dim);text-transform:uppercase;letter-spacing:.06em}
.rv-node-line{display:flex;align-items:center;gap:6px;font-size:13px;min-width:0;overflow-wrap:anywhere}
.rv-node-line.good{color:var(--ok)}
.rv-node-line.bad{color:var(--crit)}
.rv-node-line.muted{color:var(--tx-dim)}
.rv-link{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;
  color:var(--ok);font-size:12px;min-width:110px;text-align:center}
.rv-link::before,.rv-link::after{content:"";flex:1;width:2px;min-height:8px;background:currentColor;opacity:.35}
.rv-link.broken{color:var(--crit)}
.rv-link.broken::before,.rv-link.broken::after{background:repeating-linear-gradient(currentColor 0 4px,transparent 4px 8px);opacity:.7}
.rv-modes-h{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--tx-dim);margin:0 0 8px}
.rv-mode-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.rv-mode{all:unset;box-sizing:border-box;cursor:pointer;display:flex;flex-direction:column;gap:6px;padding:14px 16px;
  border-radius:var(--r);border:1px solid var(--line);background:var(--panel2);transition:border-color .15s,background .15s}
.rv-mode:hover:not(:disabled){border-color:rgba(88,166,255,.5)}
.rv-mode:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.rv-mode.on{border-color:var(--accent);background:linear-gradient(135deg,rgba(88,166,255,.12),rgba(88,166,255,.03));
  box-shadow:0 0 0 1px var(--accent) inset}
.rv-mode:disabled{cursor:default}
.rv-mode-top{display:flex;align-items:center;gap:8px;color:var(--tx)}
.rv-mode-top .rv-ic{color:var(--accent)}
.rv-mode-dot{margin-left:auto;width:16px;height:16px;border-radius:50%;border:2px solid var(--tx-mut);flex:none}
.rv-mode.on .rv-mode-dot{border-color:var(--accent);background:radial-gradient(circle,var(--accent) 0 4px,transparent 5px)}
.rv-mode-words{font-size:13px;color:var(--tx-dim);line-height:1.45}
@media (max-width: 760px){
  .rv-hero{flex-direction:column;gap:10px;padding:16px}
  .rv-chains{grid-template-columns:1fr}
  .rv-link{flex-direction:row;min-height:0;padding:2px 0}
  .rv-link::before,.rv-link::after{width:auto;height:2px;min-height:0;min-width:10px}
  .rv-link.broken::before,.rv-link.broken::after{background:repeating-linear-gradient(90deg,currentColor 0 4px,transparent 4px 8px)}
  .rv-mode-grid{grid-template-columns:1fr}
  .rv-tl-key.gone{text-align:left;flex-direction:row}
}
""")
print('web 360 ok')
