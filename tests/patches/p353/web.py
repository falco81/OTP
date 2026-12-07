"""1.0.353 (web): Settings - Roles - "Open as this role": the pages as an account of the role sees them,
in a window over the page - the real pages, sandboxed, reaching nothing but the practice copy."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])
W = OUT / 'web'


def edit(rel, pairs):
    p = W / rel
    s = p.read_text()
    for a, b, *n in pairs:
        want = n[0] if n else 1
        got = s.count(a)
        assert got == want, (rel, got, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


# ---- 1. the page: made for a window of the practice copy -------------------------------------------
edit('admin/index.php', [
("""        'db-agent' => '/api/db-agent',
    ];
    if ($post) {""",
 """        'db-agent' => '/api/db-agent',
        'preview' => '/api/preview',
    ];
    if ($post) {"""),
("""/* ---- the page ------------------------------------------------------------ */
$me      = otp_whoami();
""",
 """/* ---- the page ------------------------------------------------------------ */
/* A window of the practice copy (1.0.353, Settings - Roles - Open as this role): the same pages, made
   for an account of the role in a made-up firm. Who it is and the first status come from the copy, for
   a window otp opened (signed, three hours) - never from this sign-in. The window's page reaches
   nothing over the network (connect-src 'none'); what it asks goes through the page around it. */
$pv_boot = null;
$pv_ask  = (isset($_GET['preview']) && is_string($_GET['preview'])) ? substr($_GET['preview'], 0, 6000) : '';
if ($pv_ask !== '') {
    $pv_boot = otp_get('/api/preview/boot?' . http_build_query(['pv' => $pv_ask]), 75.0);
    header("Content-Security-Policy: default-src 'self'; "
         . "script-src 'self' 'nonce-$nonce'; "
         . "style-src 'self' 'unsafe-inline'; style-src-elem 'self' 'nonce-$nonce'; "
         . "img-src 'self' data: blob:; connect-src 'none'; font-src 'self'; object-src 'none'; "
         . "base-uri 'none'; form-action 'none'; frame-ancestors 'self'", true);
    header('Cache-Control: no-store');
    if (!is_array($pv_boot) || !is_array($pv_boot['me'] ?? null)) {
        http_response_code(403);
        echo '<!doctype html><meta charset="utf-8"><body style="margin:0;background:#0d1117;color:#e6e9ef;'
           . 'font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;display:flex;align-items:center;'
           . 'justify-content:center;height:100vh"><p>The practice window has run out - close it and open it again.</p>';
        exit;
    }
    $pv_boot['me']['prefs'] = (is_array($pv_boot['me']['prefs'] ?? null) && $pv_boot['me']['prefs'])
        ? $pv_boot['me']['prefs'] : new stdClass();
    $pv_boot['me']['cols'] = (is_array($pv_boot['me']['cols'] ?? null) && $pv_boot['me']['cols'])
        ? $pv_boot['me']['cols'] : new stdClass();
}
$me      = $pv_boot ? $pv_boot['me'] : otp_whoami();
"""),
("""$initial = $me ? (otp_get('/api/status', 8.0) ?: null) : null;""",
 """$initial = $pv_boot ? (is_array($pv_boot['status'] ?? null) ? $pv_boot['status'] : null)
         : ($me ? (otp_get('/api/status', 8.0) ?: null) : null);"""),
("""$lang    = otp_lang_pick($me, (string) ($health['lang'] ?? 'cs'));""",
 """$lang    = $pv_boot ? otp_lang_pick(['prefs' => ['lang' => substr((string) ($_GET['lang'] ?? ''), 0, 12)]], 'en')
         : otp_lang_pick($me, (string) ($health['lang'] ?? 'cs'));"""),
("""if ($me && ($_COOKIE['otp_lang'] ?? '') !== $lang) {""",
 """if ($me && !$pv_boot && ($_COOKIE['otp_lang'] ?? '') !== $lang) {"""),
("""var PHP_SAFETY = <?= ($me['role'] ?? '') === 'fulladmin' ? json_encode(otp_php_safety(), JSON_HEX_TAG | JSON_HEX_AMP) : 'null' ?>;
</script>""",
 """var PHP_SAFETY = <?= (!$pv_boot && ($me['role'] ?? '') === 'fulladmin') ? json_encode(otp_php_safety(), JSON_HEX_TAG | JSON_HEX_AMP) : 'null' ?>;
<?php if ($pv_boot): ?>var OTP_PREVIEW = <?= json_encode(['role' => (string) ($pv_boot['role'] ?? '')], JSON_HEX_TAG | JSON_HEX_AMP) ?>;
<?php endif; ?></script>"""),
])

# ---- 2. the window's pages: every question to the page around them -------------------------------
edit('assets/core.js', [
("""function api(what, body, wait, ctl) {
  var opts = {credentials: 'same-origin'};""",
 """/* ---- the practice copy's window (1.0.353) -------------------------------------------------------
   These pages inside the window of Settings - Roles: nothing of theirs goes over the network (their
   policy lets nothing out); each question goes to the page around them, which hands it to the
   practice copy and its answer back. What would change anything outside the copy is answered "not
   done", and said so here. */
var PV_SEQ = 0, PV_WAIT = {};
var PV_NOT_DONE = 'Not done in the practice copy - nothing was changed.';
function pvSaid(words) { toast(words || PV_NOT_DONE, 'practice'); }
function pvGo(url) {
  if (window.OTP_PREVIEW) { pvSaid(); return; }
  window.location.href = url;
}
if (window.OTP_PREVIEW) {
  window.addEventListener('message', function (e) {
    if (e.source !== window.parent) return;
    var m = e.data;
    if (!m || typeof m !== 'object' || m.otpPv !== 'answer' || !PV_WAIT[m.id]) return;
    var w = PV_WAIT[m.id];
    delete PV_WAIT[m.id];
    w(m);
  });
  /* A link out of the copy is not followed - the copy's own places (#...) are. */
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a[href]') : null;
    if (!a) return;
    var h = a.getAttribute('href') || '';
    if (h.charAt(0) === '#' || /^(blob|data):/i.test(h)) return;
    e.preventDefault();
    e.stopPropagation();
    pvSaid('Links out of the practice copy are not followed.');
  }, true);
}
function pvApi(what, body, ctl) {
  var post = body !== undefined && body !== null;
  var stoppedErr = function () { var e = new Error('superseded'); e.stopped = true; return e; };
  if (ctl && ctl.stopped) return Promise.reject(stoppedErr());
  return new Promise(function (ok, bad) {
    var id = ++PV_SEQ;
    var timer = setTimeout(function () {
      delete PV_WAIT[id];
      var e = new Error('the practice copy did not answer - close the window and open it again');
      e.unreachable = true;
      e.post = post;
      bad(e);
    }, 45000);
    if (ctl) ctl.stop = function () { ctl.stopped = true; clearTimeout(timer); delete PV_WAIT[id]; bad(stoppedErr()); };
    PV_WAIT[id] = function (m) {
      clearTimeout(timer);
      if (ctl && ctl.stopped) { bad(stoppedErr()); return; }
      var data = (m.body && typeof m.body === 'object') ? m.body : {};
      var err = null;
      if (m.error) {
        err = new Error(m.error);
      } else if (data.practice === 'not_done') {
        err = new Error(data.error || PV_NOT_DONE);
        err.practice = true;
      } else if (m.code !== 200 || data.ok === false) {
        err = new Error(data.error || ('HTTP ' + m.code));
        err.status = m.code;
        err.detail = data.detail || '';
        err.data = data;
      }
      if (err) { err.post = post; bad(err); return; }
      ok(data);
    };
    try {
      window.parent.postMessage({otpPv: 'ask', id: id, what: String(what),
                                 body: post ? JSON.parse(JSON.stringify(body)) : null}, '*');
    } catch (e) {
      clearTimeout(timer);
      delete PV_WAIT[id];
      bad(e);
    }
  });
}

function api(what, body, wait, ctl) {
  if (window.OTP_PREVIEW) return pvApi(what, body, ctl);
  var opts = {credentials: 'same-origin'};"""),
("""function oops(e) {
  if (e && e.stopped) return;           /* somebody stopped it: not a fault */""",
 """function oops(e) {
  if (e && e.stopped) return;           /* somebody stopped it: not a fault */
  if (e && e.practice === true) { pvSaid(e.message); return; }      /* the practice copy (1.0.353) */"""),
])

# ---- 3. the window over the Roles pane --------------------------------------------------------------
edit('assets/admin.js', [
("""function bigFetch(query, file) {
  var opts = {method: 'POST', body: file, credentials: 'same-origin',""",
 """function bigFetch(query, file) {
  if (window.OTP_PREVIEW) { var pe = new Error(PV_NOT_DONE); pe.practice = true; return Promise.reject(pe); }
  var opts = {method: 'POST', body: file, credentials: 'same-origin',"""),
("window.location.href = '?api=", "pvGo('?api=", 5),
("""        pvGo('?api=db-download' + (o.name ? '&name=' + encodeURIComponent(o.name) : '') + (o.kind === 'dump' ? '&kind=dump' : '');""",
 """        pvGo('?api=db-download' + (o.name ? '&name=' + encodeURIComponent(o.name) : '') + (o.kind === 'dump' ? '&kind=dump' : ''));"""),
("""        pvGo('?api=db-download&ticket=' + encodeURIComponent(t.ticket);""",
 """        pvGo('?api=db-download&ticket=' + encodeURIComponent(t.ticket));"""),
("""    pvGo('?api=rbackup-download';\n""", """    pvGo('?api=rbackup-download');\n"""),
("""function () { pvGo('?api=rbackup-download'; }, false);""", """function () { pvGo('?api=rbackup-download'); }, false);"""),
("""dl.onclick = function () { pvGo('?api=rbackup-download&id=' + encodeURIComponent(t.id) + '&name=' + encodeURIComponent(fl.name); };""",
 """dl.onclick = function () { pvGo('?api=rbackup-download&id=' + encodeURIComponent(t.id) + '&name=' + encodeURIComponent(fl.name)); };"""),
# the button, on the card that sums it up
("""  pvt.appendChild(el('span', 'muted small', 'The tabs, and the buttons on a token.'));
  pvh.appendChild(pvt);
  pv.appendChild(pvh);""",
 """  pvt.appendChild(el('span', 'muted small', 'The tabs, and the buttons on a token.'));
  pvh.appendChild(pvt);
  if (ADMIN && !window.OTP_PREVIEW) {
    var pvgo = cmdButton('Open as this role', 'eye', 'primary rbac-pv-open');
    pvgo.onclick = function () { pvwOpen(role, pvgo); };
    pvh.appendChild(pvgo);
  }
  pv.appendChild(pvh);
  if (ADMIN && !window.OTP_PREVIEW) {
    var pvn = el('p', 'note small rbac-pv-note');
    pvn.appendChild(el('span', '', 'The real pages, clicked through as this role sees them - in a practice copy with a made-up firm, with the switches as they are here, saved or not. Nothing done there reaches this server.'));
    pv.appendChild(pvn);
  }"""),
("""function rbacDone(r) {""",
 """/* ---- the practice window (1.0.353) -----------------------------------------------------------------
   The pages as an account of the role sees them, over the whole page: the real pages, in a sandboxed
   frame whose policy lets nothing out. Each question of theirs comes here as a message and goes on to
   /api/preview - to the practice copy, a process of its own with a made-up firm in a database of its
   own - never to anything of this server's. */
var PVW = null;
function pvwOpen(role, from) {
  if (PVW) pvwClose();
  var back = el('div', 'pvw-back');
  back.setAttribute('role', 'dialog');
  back.setAttribute('aria-modal', 'true');
  back.setAttribute('aria-label', 'The pages as this role sees them');
  var box = el('section', 'pvw');
  var head = el('header', 'pvw-h');
  var who = el('div', 'pvw-who');
  var ic = el('span', 'pvw-ic');
  who.appendChild(ic);
  var wt = el('div', 'pvw-wt');
  wt.appendChild(el('div', 'pvw-title', 'The pages as this role sees them'));
  var sub = el('div', 'pvw-sub muted small');
  wt.appendChild(sub);
  who.appendChild(wt);
  head.appendChild(who);
  var seg = el('div', 'pvw-seg');
  seg.setAttribute('role', 'tablist');
  seg.setAttribute('aria-label', 'Which role');
  ['tokenadmin', 'readonly'].forEach(function (r) {
    var b = el('button', 'pvw-seg-b');
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.dataset.role = r;
    var bi = el('span', 'pvw-seg-i');
    bi.innerHTML = iconMarkup(RBAC_ROLE[r][2], 14);
    b.appendChild(bi);
    b.appendChild(el('span', '', RBAC_ROLE[r][0]));
    b.onclick = function () { if (PVW && PVW.role !== r) pvwLoad(r); };
    seg.appendChild(b);
  });
  head.appendChild(seg);
  var pill = el('span', 'pvw-pill');
  var pd = el('span', 'pvw-pill-dot');
  pill.appendChild(pd);
  pill.appendChild(el('span', '', 'Practice copy · nothing is saved'));
  head.appendChild(pill);
  var draft = el('span', 'pvw-draft');
  draft.appendChild(el('span', '', 'with the switches not saved yet'));
  draft.hidden = true;
  head.appendChild(draft);
  var tools = el('div', 'pvw-tools');
  var again = iconButton('refresh', 'Start again');
  again.classList.add('pvw-again');
  again.setAttribute('aria-label', 'Start again - the made-up firm as it was');
  again.onclick = function () {
    if (!PVW || !PVW.pv) return;
    busy(again, true);
    api('preview', {action: 'again', pv: PVW.pv}).then(function () {
      busy(again, false);
      pvwLoad(PVW.role);
    }).catch(function (e) { busy(again, false); oops(e); });
  };
  tools.appendChild(again);
  var x = el('button', 'pvw-x');
  x.type = 'button';
  x.setAttribute('aria-label', 'Close');
  x.innerHTML = iconMarkup('close', 18);
  x.onclick = pvwClose;
  tools.appendChild(x);
  head.appendChild(tools);
  box.appendChild(head);
  var stage = el('div', 'pvw-stage');
  var wait = el('div', 'pvw-wait');
  wait.appendChild(el('span', 'pvw-spin'));
  wait.appendChild(el('span', '', 'Starting the practice copy…'));
  stage.appendChild(wait);
  box.appendChild(stage);
  var foot = el('footer', 'pvw-f');
  var fi = el('span', 'pvw-f-i');
  fi.innerHTML = iconMarkup('info', 14);
  foot.appendChild(fi);
  foot.appendChild(el('span', '', 'A made-up firm in a copy of its own: what is done in it stays there. Mail, the directory and the server itself are not part of it.'));
  box.appendChild(foot);
  back.appendChild(box);
  back.addEventListener('mousedown', function (e) { if (e.target === back) pvwClose(); });
  document.body.appendChild(back);
  document.documentElement.classList.add('pvw-on');
  PVW = {back: back, stage: stage, wait: wait, sub: sub, ic: ic, seg: seg, draft: draft, frame: null,
         pv: '', role: role, gen: 0, from: from || null};
  document.addEventListener('keydown', pvwKey, true);
  requestAnimationFrame(function () { back.classList.add('in'); });
  pvwLoad(role);
  x.focus();
}
function pvwLoad(role) {
  if (!PVW) return;
  var gen = ++PVW.gen;
  PVW.role = role;
  PVW.pv = '';
  PVW.ic.innerHTML = iconMarkup(RBAC_ROLE[role][2], 18);
  PVW.ic.className = 'pvw-ic ' + RBAC_ROLE[role][3];
  Array.prototype.forEach.call(PVW.seg.children, function (b) {
    var on = b.dataset.role === role;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  var w = RBAC.want && RBAC.d ? RBAC.want[role] : null;
  var saved = RBAC.d ? RBAC.d.roles[role] : null;
  PVW.draft.hidden = !(w && saved && (JSON.stringify(w) !== JSON.stringify(saved) ||
    (role === 'tokenadmin' && JSON.stringify(RBAC.d.scope.tokenadmin || []) !== JSON.stringify(RBAC.scope || []))));
  if (PVW.frame) { PVW.frame.remove(); PVW.frame = null; }
  PVW.wait.hidden = false;
  clear(PVW.sub);
  api('preview', {action: 'open', role: role, may: w || {}, scope: role === 'tokenadmin' ? (RBAC.scope || []) : []}).then(function (r) {
    if (!PVW || PVW.gen !== gen) return;
    PVW.pv = r.pv;
    PVW.sub.appendChild(el('span', '', 'Signed in as'));
    PVW.sub.appendChild(noI18n(el('b', 'mono', ' ' + r.account)));
    PVW.sub.appendChild(el('span', '', ' · ' + RBAC_ROLE[role][0]));
    var f = document.createElement('iframe');
    f.className = 'pvw-frame';
    f.title = 'The pages as this role sees them';
    f.setAttribute('sandbox', 'allow-scripts');
    f.setAttribute('referrerpolicy', 'no-referrer');
    f.onload = function () { if (PVW && PVW.gen === gen) PVW.wait.hidden = true; };
    f.src = '/admin/?preview=' + encodeURIComponent(r.pv) + '&lang=' + encodeURIComponent(document.documentElement.lang || 'en');
    PVW.frame = f;
    PVW.stage.appendChild(f);
  }).catch(function (e) {
    if (!PVW || PVW.gen !== gen) return;
    PVW.wait.hidden = true;
    oops(e);
  });
}
/* A question of the window's pages: only from that frame, only as a look or a change of the copy. */
function pvwMessage(e) {
  if (!PVW || !PVW.frame || e.source !== PVW.frame.contentWindow || !PVW.pv) return;
  var m = e.data;
  if (!m || typeof m !== 'object' || m.otpPv !== 'ask' || typeof m.what !== 'string') return;
  var id = m.id, src = e.source, gen = PVW.gen;
  var post = m.body !== null && m.body !== undefined;
  var ask = {action: post ? 'post' : 'get', pv: PVW.pv, what: m.what.slice(0, 4000)};
  if (post) ask.body = m.body;
  api('preview', ask).then(function (r) {
    if (!PVW || PVW.gen !== gen) return;
    var a = r.answer || {};
    src.postMessage({otpPv: 'answer', id: id, code: a.code, body: a.body}, '*');
  }).catch(function (err) {
    if (!PVW || PVW.gen !== gen) return;
    src.postMessage({otpPv: 'answer', id: id, error: String(err && err.message || err)}, '*');
  });
}
window.addEventListener('message', pvwMessage);
function pvwKey(e) {
  if (e.key === 'Escape' && PVW && !document.querySelector('.modal:not([hidden])')) { e.preventDefault(); pvwClose(); }
}
function pvwClose() {
  if (!PVW) return;
  var p = PVW;
  PVW = null;
  document.removeEventListener('keydown', pvwKey, true);
  document.documentElement.classList.remove('pvw-on');
  p.back.classList.remove('in');
  setTimeout(function () { p.back.remove(); }, 180);
  if (p.from && p.from.focus) p.from.focus();
}

function rbacDone(r) {"""),
])

css = (W / 'assets/otp.css').read_text()
css += """
/* ---- the practice window of Settings - Roles (1.0.353) --------------------------------------- */
html.pvw-on, html.pvw-on body{overflow:hidden}
.pvw-back{position:fixed;inset:0;z-index:290;background:rgba(1,4,9,.78);backdrop-filter:blur(3px);
  display:flex;align-items:stretch;justify-content:center;padding:2.2vh 1.8vw;opacity:0;transition:opacity .18s ease}
.pvw-back.in{opacity:1}
.pvw{flex:1;display:flex;flex-direction:column;min-width:0;max-width:1680px;background:#0f141a;
  border:1px solid #30363d;border-radius:18px;overflow:hidden;box-shadow:0 30px 90px rgba(0,0,0,.65),0 0 0 1px rgba(88,166,255,.06);
  transform:translateY(10px) scale(.985);transition:transform .2s ease}
.pvw-back.in .pvw{transform:none}
.pvw-h{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:12px 14px 12px 18px;border-bottom:1px solid #21262d;
  background:linear-gradient(180deg,#131a22,#10161d)}
.pvw-who{display:flex;align-items:center;gap:12px;min-width:0;margin-right:auto}
.pvw-ic{width:38px;height:38px;border-radius:11px;display:flex;align-items:center;justify-content:center;flex:none;
  background:var(--info-bg);color:var(--info);border:1px solid rgba(88,166,255,.25)}
.pvw-ic.warn{background:var(--warn-bg);color:var(--warn);border-color:rgba(210,153,34,.3)}
.pvw-ic.dim{background:rgba(139,148,163,.12);color:var(--tx-dim);border-color:rgba(139,148,163,.25)}
.pvw-wt{min-width:0}
.pvw-title{font-weight:700;font-size:15.5px;letter-spacing:.1px}
.pvw-sub{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pvw-sub b{color:var(--tx);font-weight:600}
.pvw-seg{display:inline-flex;gap:2px;padding:3px;border-radius:11px;background:#0b1016;border:1px solid #262c37}
.pvw-seg-b{display:inline-flex;align-items:center;gap:7px;height:32px;padding:0 13px;border:0;border-radius:8px;
  background:transparent;color:var(--tx-dim);font:inherit;font-size:13px;font-weight:600;cursor:pointer}
.pvw-seg-b:hover{color:var(--tx)}
.pvw-seg-b.on{background:#1f2a37;color:var(--tx);box-shadow:inset 0 0 0 1px rgba(88,166,255,.35)}
.pvw-seg-i{display:inline-flex;opacity:.85}
.pvw-pill{display:inline-flex;align-items:center;gap:8px;height:30px;padding:0 12px;border-radius:999px;
  background:#2d2209;border:1px solid #5a4410;color:#e3b341;font-size:12.5px;font-weight:650;white-space:nowrap}
.pvw-pill-dot{width:7px;height:7px;border-radius:50%;background:#e3b341;box-shadow:0 0 0 3px rgba(227,179,65,.18)}
.pvw-draft{display:inline-flex;align-items:center;height:26px;padding:0 10px;border-radius:999px;font-size:12px;
  color:var(--violet);background:var(--violet-bg);border:1px solid rgba(163,113,247,.3);white-space:nowrap}
.pvw-draft[hidden]{display:none}
.pvw-tools{display:flex;align-items:center;gap:6px}
.pvw-x{width:36px;height:36px;border-radius:10px;border:1px solid #30363d;background:#161b22;color:#c9d1d9;
  display:inline-flex;align-items:center;justify-content:center;cursor:pointer}
.pvw-x:hover{background:#1f262f;color:#fff}
.pvw-stage{flex:1;position:relative;min-height:0;background:var(--bg)}
.pvw-frame{position:absolute;inset:0;width:100%;height:100%;border:0;display:block;background:var(--bg)}
.pvw-wait{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;gap:12px;
  color:var(--tx-dim);font-size:14px;z-index:1;background:var(--bg)}
.pvw-wait[hidden]{display:none}
.pvw-spin{width:20px;height:20px;border-radius:50%;border:2.5px solid rgba(88,166,255,.25);border-top-color:var(--info);
  animation:turn .8s linear infinite}
.pvw-f{display:flex;align-items:center;gap:8px;padding:8px 18px;border-top:1px solid #21262d;background:#10161d;
  color:var(--tx-dim);font-size:12.5px}
.pvw-f-i{display:inline-flex;color:var(--info)}
.rbac-pv-open{margin-left:auto}
.rbac-pv-note{margin:2px 0 12px}
.toast.practice{border-color:rgba(227,179,65,.5);color:#e3b341}
@media (max-width:900px){.pvw-back{padding:0}.pvw{border-radius:0}.pvw-pill{display:none}}
"""
(W / 'assets/otp.css').write_text(css)
print('web 353 ok')
