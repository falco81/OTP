"""1.0.365: Settings -> Appearance, and the account dialog's choice of look (from acme 1.0.195's
appearance.js/.css, on otp's helpers)."""
W = '/home/claude/build/out/otp-1.0.365/web/'


def edit(f, pairs):
    s = open(W + f).read()
    for a, b in pairs:
        assert s.count(a) == 1, (f, a[:70], s.count(a))
        s = s.replace(a, b)
    open(W + f, 'w').write(s)


edit('admin/index.php', [
    ("""    <button type="button" data-pane="about" data-icon="info" title="Version, what is running, the language, the debug log.">About</button>
  </nav>""",
     """    <button type="button" data-pane="look" data-icon="eye" title="How the pages look: Classic, or Spectro - dark, light or as the device - for everybody and for you alone.">Appearance</button>
    <button type="button" data-pane="about" data-icon="info" title="Version, what is running, the language, the debug log.">About</button>
  </nav>"""),
    ("""  <div class="ctl-pane" id="pane-about" hidden>""",
     """  <div class="ctl-pane" id="pane-look" hidden>
    <div class="ctl-head"><h2 class="ctl-title">Appearance</h2></div>
    <div id="look-host"></div>
  </div>

  <div class="ctl-pane" id="pane-about" hidden>"""),
    # the account's own and the server's look, for the pane and the dialog
    ("""<?php if ($look['look'] === 'classic'): ?>
<link rel="stylesheet" nonce="<?= h($nonce) ?>" href="/assets/hload.css?v=<?= h(OTP_VERSION) ?>">""",
     """<script nonce="<?= h($nonce) ?>">window.OTP_LOOK.own = <?= json_encode(otp_look_own(is_array($me) ? $me : null)) ?>;
window.OTP_LOOK.server = <?= json_encode(otp_look_pick(null, ['look' => (string) ($health['look'] ?? 'classic'), 'theme' => (string) ($health['theme'] ?? 'dark')], false)) ?>;</script>
<?php if ($look['look'] === 'classic'): ?>
<link rel="stylesheet" nonce="<?= h($nonce) ?>" href="/assets/hload.css?v=<?= h(OTP_VERSION) ?>">"""),
])

edit('otp-page.php', [
    ("""function otp_look_pick(?array $me, $server): array
{""",
     """function otp_look_pick(?array $me, $server, bool $cookie = true): array
{"""),
    ("""        if ($want === '' && !$me) {""", """        if ($want === '' && !$me && $cookie) {"""),
    ("""/** This browser's cookies kept in step""",
     """/** A person's own look and colours as kept with the account ('' each: as the server). */
function otp_look_own(?array $me): array
{
    $p = ($me && isset($me['prefs']) && is_array($me['prefs'])) ? $me['prefs'] : [];
    $look = (string) ($p['look'] ?? '');
    $theme = (string) ($p['theme'] ?? '');
    return ['look' => in_array($look, OTP_LOOKS, true) ? $look : '',
            'theme' => in_array($theme, OTP_THEMES, true) ? $theme : ''];
}

/** This browser's cookies kept in step"""),
])

edit('assets/admin.js', [
    ("""  if (name === 'about') drawAbout();""", """  if (name === 'about') drawAbout();
  if (name === 'look') drawLook();"""),
    ("""    /* The passkeys of this account (1.0.257): drawn when the daemon says they are this
       account's second step. */
    mePasskeys(body);""",
     """    /* The look (1.0.365): one's own, as Settings → Appearance has it - for everybody, who may
       not open Settings. Kept with the account; the page is drawn again in it. */
    var asec = el('div', 'me-sec');
    asec.appendChild(el('h3', '', 'Appearance'));
    body.appendChild(asec);
    var LK = window.OTP_LOOK || {};
    var meLookSave = null;
    var meLook = lookChooser(LK.own || {look: '', theme: ''}, {withServer: true, server: LK.server || {look: 'classic', theme: 'dark'},
      onChange: function () { if (meLookSave) meLookSave.disabled = false; }});
    meLook.classList.add('lk-compact');
    asec.appendChild(meLook);
    meLookSave = el('button', 'btn primary', 'Use it for me');
    meLookSave.type = 'button';
    meLookSave.disabled = true;
    meLookSave.onclick = function () {
      var g = meLook._get();
      busy(meLookSave, true);
      api('prefs', {look: g.look, theme: g.look ? g.theme : ''}).then(function () { location.reload(); })
        .catch(function (e) { busy(meLookSave, false); oops(e); });
    };
    var ab = el('div', 'lk-bar1');
    ab.appendChild(meLookSave);
    asec.appendChild(ab);

    /* The passkeys of this account (1.0.257): drawn when the daemon says they are this
       account's second step. */
    mePasskeys(body);"""),
])

js = r"""

/* ==========================================================================
   Settings → Appearance (1.0.365, from acme 1.0.195): the pages' look - Classic (as they always
   were) or Spectro (the Spectro design system's: flat cards, the Zalando Sans face, a light and a
   dark scheme) - for everybody (the settings ui_look and ui_theme) and for oneself (kept with the
   account). A choice takes effect on the next page drawn: the page is drawn again at once.
   ========================================================================== */
var LOOKS = [
  {id: 'classic', name: 'Classic', says: 'The look these pages have always had: dark, with the system face.'},
  {id: 'spectro', name: 'Spectro', says: 'Flat cards, the Zalando Sans face, sentence case; dark, light or as the device is set.'}];
var LOOK_SCHEMES = [['dark', 'Dark'], ['light', 'Light'], ['system', 'As the device']];
function lkTr(w) { try { return (typeof i18nText === 'function' && i18nText(w)) || w; } catch (e) { return w; } }
function lookWords(look, theme) {
  var l = LOOKS.filter(function (x) { return x.id === look; })[0] || LOOKS[0];
  if (l.id !== 'spectro') return lkTr(l.name);
  var t = LOOK_SCHEMES.filter(function (x) { return x[0] === theme; })[0] || LOOK_SCHEMES[0];
  return lkTr(l.name) + ' · ' + lkTr(t[1]).toLowerCase();
}
/* A small picture of a look: a header, the tabs, three tiles and a list - in the look's own
   colours, whatever look the page is in now. */
function lookPreview(look, theme) {
  var box = el('div', 'lk-prev lk-' + look + (look === 'spectro' ? ' lk-' + (theme === 'light' ? 'light' : 'dark') : ''));
  box.setAttribute('aria-hidden', 'true');
  if (look === 'spectro' && theme === 'system') box.classList.add('lk-split');
  var draw = function (host) {
    var bar = el('div', 'lk-bar');
    bar.appendChild(el('span', 'lk-logo'));
    bar.appendChild(el('span', 'lk-ln w40'));
    bar.appendChild(el('span', 'lk-pill'));
    host.appendChild(bar);
    var tabs = el('div', 'lk-tabs');
    for (var i = 0; i < 4; i++) tabs.appendChild(el('span', 'lk-tab' + (i === 0 ? ' on' : '')));
    host.appendChild(tabs);
    var tiles = el('div', 'lk-tiles');
    ['ok', 'warn', 'crit'].forEach(function (k) {
      var t = el('div', 'lk-tile');
      t.appendChild(el('span', 'lk-dot ' + k));
      t.appendChild(el('span', 'lk-num ' + k));
      t.appendChild(el('span', 'lk-ln w60'));
      tiles.appendChild(t);
    });
    host.appendChild(tiles);
    var list = el('div', 'lk-list');
    for (var j = 0; j < 3; j++) {
      var r = el('div', 'lk-row');
      r.appendChild(el('span', 'lk-ln w50'));
      r.appendChild(el('span', 'lk-tag ' + ['ok', 'info', 'warn'][j]));
      list.appendChild(r);
    }
    host.appendChild(list);
  };
  if (box.classList.contains('lk-split')) {
    ['dark', 'light'].forEach(function (k) { var half = el('div', 'lk-half lk-' + k); draw(half); box.appendChild(half); });
  } else {
    draw(box);
  }
  return box;
}
/* One choice of a look and its colours: the looks as cards, and under them Spectro's colours.
   withServer: a first card "As the server", for a person's own choice. onChange is called only
   once the whole chooser is built (acme: it was called before, on half a chooser). */
function lookChooser(cur, opts) {
  var wrap = el('div', 'lk-choose');
  var state = {look: cur.look || '', theme: cur.theme || ''};
  var cards = el('div', 'lk-cards');
  var schemes = el('div', 'lk-schemes');
  var schemeSeg = el('div', 'lk-seg');
  wrap.appendChild(cards);
  wrap.appendChild(schemes);
  var server = opts.server || {look: 'classic', theme: 'dark'};
  var rows = (opts.withServer ? [{id: '', name: 'As the server', says: ''}] : []).concat(LOOKS);
  var btns = [];
  rows.forEach(function (l) {
    var b = el('button', 'lk-card');
    b.type = 'button';
    b.disabled = !!opts.readOnly;
    var lk = l.id || server.look, th = l.id ? (state.theme || server.theme) : server.theme;
    b._look = l.id;
    b._prev = lookPreview(lk, lk === 'spectro' ? th : 'dark');
    b.appendChild(b._prev);
    var cap = el('div', 'lk-cap');
    var nm = el('div', 'lk-name');
    nm.appendChild(el('span', 'lk-radio'));
    nm.appendChild(el('b', '', l.name));
    cap.appendChild(nm);
    cap.appendChild(l.id ? el('div', 'lk-says', l.says)
      : noI18n(el('div', 'lk-says', lkTr('now') + ': ' + lookWords(server.look, server.theme))));
    b.appendChild(cap);
    b.onclick = function () { state.look = l.id; draw(); };
    cards.appendChild(b);
    btns.push(b);
  });
  schemes.appendChild(el('div', 'lk-sch-h', 'The colours of the Spectro look'));
  var segBtns = LOOK_SCHEMES.map(function (x) {
    var b = el('button', '', x[1]);
    b.type = 'button';
    b.disabled = !!opts.readOnly;
    b.insertBefore(el('span', 'lk-sw lk-sw-' + x[0]), b.firstChild);
    b.onclick = function () { state.theme = x[0]; draw(); };
    schemeSeg.appendChild(b);
    return [x[0], b];
  });
  schemes.appendChild(schemeSeg);
  var schNote = el('div', 'muted small lk-sch-n', '');
  schemes.appendChild(schNote);
  function draw() {
    var effLook = state.look || server.look;
    var effTheme = (opts.withServer && !state.look) ? server.theme : (state.theme || server.theme || 'dark');
    btns.forEach(function (b) {
      var on = b._look === state.look;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (b._look === 'spectro') {
        var np = lookPreview('spectro', effTheme);
        b.replaceChild(np, b._prev);
        b._prev = np;
      }
    });
    var spectroOn = effLook === 'spectro';
    schemes.classList.toggle('off', !spectroOn);
    segBtns.forEach(function (x) {
      x[1].classList.toggle('on', x[0] === effTheme);
      x[1].setAttribute('aria-pressed', x[0] === effTheme ? 'true' : 'false');
      x[1].disabled = !!opts.readOnly || !spectroOn || (opts.withServer && !state.look);
    });
    schNote.textContent = !spectroOn ? lkTr('Classic is always dark.')
      : (opts.withServer && !state.look) ? lkTr('As the server has it - choose Spectro yourself to pick other colours.')
      : effTheme === 'system' ? lkTr('Light or dark as the device is set, and it changes with it.') : '';
    if (opts.onChange && wrap._ready) opts.onChange({look: state.look, theme: state.look ? (state.theme || '') : ''});
  }
  draw();
  wrap._ready = true;
  wrap._get = function () {
    return {look: state.look, theme: state.look === 'spectro' ? (state.theme || server.theme || 'dark') : (state.look ? 'dark' : '')};
  };
  return wrap;
}
function drawLook() {
  var host = $('look-host');
  if (!host) return;
  clear(host);
  var L = window.OTP_LOOK || {};
  var server = L.server || {look: 'classic', theme: 'dark'};
  var own = L.own || {look: '', theme: ''};
  var hero = el('div', 'card full lk-hero');
  var hi = el('div', 'lk-hero-ic');
  hi.innerHTML = iconMarkup('eye', 22);
  hero.appendChild(hi);
  var ht = el('div', '');
  ht.appendChild(el('h2', '', 'How the pages look'));
  ht.appendChild(el('p', 'muted', 'Classic is the look these pages have always had. Spectro is the look of the Spectro design system: flat cards, the Zalando Sans face, a light and a dark scheme. Everything works the same in both - only the look differs.'));
  var now = el('div', 'lk-now');
  now.appendChild(el('span', 'muted', 'Shown to you now:'));
  now.appendChild(noI18n(el('span', 'tag info', lookWords(L.look || 'classic', L.theme || 'dark'))));
  ht.appendChild(now);
  hero.appendChild(ht);
  host.appendChild(hero);

  /* for everybody: the server's */
  var c1 = el('div', 'card full lk-sec');
  c1.appendChild(el('h3', '', 'For everybody'));
  c1.appendChild(el('p', 'muted small', 'The look every page opens in - the administration, the enrolment pages and the sign-in pages - until somebody chooses their own below. On the server: otp --set ui_look=spectro, otp --set ui_theme=light.'));
  var save1 = null, s1n = null;
  var allC = lookChooser(server, {readOnly: !ADMIN, server: server, onChange: function () { mark1(); }});
  c1.appendChild(allC);
  if (ADMIN) {
    var bar1 = el('div', 'lk-bar1');
    save1 = el('button', 'btn primary', 'Use it for everybody');
    save1.type = 'button';
    save1.id = 'look-save-all';
    bar1.appendChild(save1);
    s1n = el('span', 'muted small', '');
    bar1.appendChild(s1n);
    c1.appendChild(bar1);
  } else {
    c1.appendChild(el('p', 'muted small', 'Only a full administrator changes this.'));
  }
  function mark1() {
    if (!save1) return;
    var g = allC._get();
    var same = g.look === server.look && (g.look !== 'spectro' || g.theme === server.theme);
    save1.disabled = same;
    s1n.textContent = same ? lkTr('as it is now') : '';
  }
  mark1();
  if (save1) save1.onclick = function () {
    var g = allC._get();
    var want = {look: g.look, theme: g.look === 'spectro' ? g.theme : server.theme};
    busy(save1, true);
    api('settings', {settings: {ui_look: want.look, ui_theme: want.theme}, drawn_by: DRAWN_NODE}).then(function (d) {
      toast((d && d.message) || lkTr('saved'), 'good');
      if (!own.look && !own.theme) { setTimeout(function () { location.reload(); }, 400); return; }
      busy(save1, false);
      L.server = server = want;
      drawLook();
    }).catch(function (e) { busy(save1, false); oops(e); });
  };
  host.appendChild(c1);

  /* for oneself */
  var c2 = el('div', 'card full lk-sec');
  c2.appendChild(el('h3', '', 'For you alone'));
  c2.appendChild(el('p', 'muted small', 'Kept with your account, on every device you sign in on; this browser remembers it for the sign-in page and the enrolment pages too. "As the server" follows what is set for everybody.'));
  var save2 = null, s2n = null;
  var meC = lookChooser(own, {withServer: true, server: server, onChange: function () { mark2(); }});
  c2.appendChild(meC);
  var bar2 = el('div', 'lk-bar1');
  save2 = el('button', 'btn primary', 'Use it for me');
  save2.type = 'button';
  save2.id = 'look-save-me';
  bar2.appendChild(save2);
  s2n = el('span', 'muted small', '');
  bar2.appendChild(s2n);
  c2.appendChild(bar2);
  function mark2() {
    var g = meC._get();
    var same = g.look === (own.look || '') && (g.look !== 'spectro' || g.theme === (own.theme || 'dark'));
    save2.disabled = same;
    s2n.textContent = same ? lkTr('as it is now') : '';
  }
  mark2();
  save2.onclick = function () {
    var g = meC._get();
    busy(save2, true);
    api('prefs', {look: g.look, theme: g.look ? g.theme : ''}).then(function () {
      location.reload();
    }).catch(function (e) { busy(save2, false); oops(e); });
  };
  host.appendChild(c2);
}
"""
open(W + 'assets/admin.js', 'a').write(js)

css = r"""

/* ==========================================================================
   Settings → Appearance (1.0.365, from acme 1.0.195): the looks, each as a small picture of a
   page in its own colours.
   ========================================================================== */
/* ui-lint: off - the pictures show each look's own colours, whatever look the page is in */
.lk-hero{display:flex;gap:16px;align-items:flex-start}
.lk-hero h2{margin:0 0 4px}
.lk-hero p{margin:0 0 10px;max-width:760px}
.lk-hero-ic{flex:none;width:46px;height:46px;border-radius:12px;display:grid;place-items:center;
  background:var(--info-bg);color:var(--info)}
.lk-now{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.lk-sec h3{margin:0 0 4px}
.lk-sec > p{margin:0 0 14px;max-width:820px}
.lk-choose{display:flex;flex-direction:column;gap:16px}
.lk-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px}
.lk-card{all:unset;box-sizing:border-box;display:flex;flex-direction:column;cursor:pointer;border-radius:12px;
  border:1.5px solid var(--line);background:var(--panel2);overflow:hidden;transition:border-color .15s,box-shadow .15s,transform .15s}
.lk-card:hover:not(:disabled){border-color:color-mix(in oklch, var(--info) 55%, var(--line));transform:translateY(-1px)}
.lk-card:focus-visible{outline:2px solid var(--info);outline-offset:2px}
.lk-card.on{border-color:var(--info);box-shadow:0 0 0 3px color-mix(in oklch, var(--info) 22%, transparent)}
.lk-card:disabled{cursor:default}
.lk-cap{padding:11px 13px 13px;display:flex;flex-direction:column;gap:3px}
.lk-name{display:flex;align-items:center;gap:8px;font-size:15px}
.lk-radio{flex:none;width:16px;height:16px;border-radius:50%;border:2px solid var(--tx-mut);box-sizing:border-box}
.lk-card.on .lk-radio{border-color:var(--info);background:radial-gradient(circle,var(--info) 0 4px,transparent 4.5px)}
.lk-says{color:var(--tx-dim);font-size:13px;line-height:1.4}
.lk-schemes{display:flex;flex-direction:column;gap:7px;transition:opacity .15s}
.lk-schemes.off{opacity:.55}
.lk-sch-h{font-weight:600;font-size:13px;color:var(--tx-dim)}
.lk-seg{align-self:flex-start;display:inline-flex;flex-wrap:wrap;gap:4px;padding:4px;border-radius:12px;
  background:var(--panel2);border:1px solid var(--line)}
.lk-seg button{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;gap:8px;height:34px;padding:0 13px;
  border-radius:9px;cursor:pointer;color:var(--tx-dim);font-size:13.5px;font-weight:600}
.lk-seg button.on{background:var(--panel);color:var(--tx);box-shadow:0 1px 3px rgba(0,0,0,.35)}
.lk-seg button:disabled{cursor:default}
.lk-seg button:focus-visible{outline:2px solid var(--info);outline-offset:1px}
.lk-sw{width:16px;height:16px;border-radius:50%;border:1px solid rgba(128,128,128,.5);flex:none}
.lk-sw-dark{background:#22272e}
.lk-sw-light{background:#f4f6f8}
.lk-sw-system{background:linear-gradient(135deg,#22272e 0 50%,#f4f6f8 50% 100%)}
.lk-sch-n:empty{display:none}
.lk-bar1{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:16px;padding-top:14px;border-top:1px solid var(--line)}

/* the pictures */
.lk-prev{--p-bg:#0d1117;--p-pan:#161b22;--p-pan2:#1c222b;--p-ln:#262c37;--p-tx:#e6e9ef;--p-dim:#5b6472;
  --p-ok:#3fb950;--p-warn:#d29922;--p-crit:#f85149;--p-info:#58a6ff;--p-r:7px;--p-r2:4px;
  height:150px;padding:10px;background:var(--p-bg);display:flex;flex-direction:column;gap:7px;border-bottom:1px solid var(--line)}
.lk-prev.lk-spectro.lk-dark{--p-bg:#0e1216;--p-pan:#1b1f23;--p-pan2:#22272c;--p-ln:#2d3339;--p-tx:#f0f3f6;--p-dim:#9aa4ae;
  --p-ok:#5cd08a;--p-warn:#ecb85b;--p-crit:#f2836f;--p-info:#6db6f5;--p-r:5px;--p-r2:3px}
.lk-prev.lk-spectro.lk-light,.lk-half.lk-light{--p-bg:#e7ecf1;--p-pan:#fbfcfd;--p-pan2:#f1f4f7;--p-ln:#d5dce3;--p-tx:#1d2329;--p-dim:#5e6770;
  --p-ok:#2e8a4b;--p-warn:#9c6a12;--p-crit:#c43c2f;--p-info:#2a6fcb;--p-r:5px;--p-r2:3px}
.lk-half.lk-dark{--p-bg:#0e1216;--p-pan:#1b1f23;--p-pan2:#22272c;--p-ln:#2d3339;--p-tx:#f0f3f6;--p-dim:#9aa4ae;
  --p-ok:#5cd08a;--p-warn:#ecb85b;--p-crit:#f2836f;--p-info:#6db6f5;--p-r:5px;--p-r2:3px}
.lk-prev.lk-split{flex-direction:row;padding:0;gap:0}
.lk-half{flex:1 1 0;min-width:0;padding:10px;background:var(--p-bg);display:flex;flex-direction:column;gap:7px}
.lk-bar{display:flex;align-items:center;gap:6px;height:16px}
.lk-logo{width:14px;height:14px;border-radius:4px;background:var(--p-info)}
.lk-pill{margin-left:auto;width:26px;height:9px;border-radius:9px;background:var(--p-pan2);border:1px solid var(--p-ln)}
.lk-ln{display:block;height:6px;border-radius:3px;background:var(--p-dim);opacity:.6}
.lk-ln.w40{width:40%}.lk-ln.w50{width:50%}.lk-ln.w60{width:60%}
.lk-tabs{display:flex;gap:5px}
.lk-tab{width:28px;height:7px;border-radius:7px;background:var(--p-pan2)}
.lk-tab.on{background:var(--p-info)}
.lk-spectro .lk-tab.on,.lk-half .lk-tab.on{border-radius:2px;height:3px;margin-top:4px}
.lk-tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.lk-tile{background:var(--p-pan);border:1px solid var(--p-ln);border-radius:var(--p-r);padding:6px;display:flex;flex-direction:column;gap:4px}
.lk-dot{width:6px;height:6px;border-radius:50%}
.lk-num{display:block;width:55%;height:9px;border-radius:3px}
.lk-classic .lk-tile{background:linear-gradient(180deg,var(--p-pan2),var(--p-pan))}
.lk-dot.ok,.lk-num.ok{background:var(--p-ok)}.lk-dot.warn,.lk-num.warn{background:var(--p-warn)}.lk-dot.crit,.lk-num.crit{background:var(--p-crit)}
.lk-spectro .lk-num.ok,.lk-half .lk-num.ok{background:var(--p-tx)}
.lk-list{flex:1;background:var(--p-pan);border:1px solid var(--p-ln);border-radius:var(--p-r);padding:5px 7px;display:flex;flex-direction:column;justify-content:space-around}
.lk-row{display:flex;align-items:center;justify-content:space-between;gap:6px}
.lk-tag{width:22px;height:7px;border-radius:7px;opacity:.85}
.lk-tag.ok{background:var(--p-ok)}.lk-tag.info{background:var(--p-info)}.lk-tag.warn{background:var(--p-warn)}
@media (max-width:640px){.lk-hero{flex-direction:column}.lk-cards{grid-template-columns:1fr}}
/* ui-lint: on */
/* the account's dialog: the same choice, smaller */
.lk-compact .lk-cards{grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.lk-compact .lk-prev{height:96px;padding:7px;gap:5px}
.lk-compact .lk-half{padding:7px;gap:5px}
.lk-compact .lk-list{display:none}
.lk-compact .lk-says{font-size:12px}
@media (max-width:640px){.lk-compact .lk-cards{grid-template-columns:1fr}}
"""
open(W + 'assets/otp.css', 'a').write(css)
print('js look 365 ok')
