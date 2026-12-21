/* helpdesk.js - Settings → Helpdesk (Jira) (1.0.366, docs/helpdesk-jira.md).

   What otp sees wrong raised as tickets in Jira Service Management (Cloud or Data Center): a
   hero with the state (off, the trial, live) and the numbers, and tabs - Overview (what each
   problem gets now, the tickets open), Connection (Jira, signing in, where tickets go - read
   from Jira), What is sent (each category of problem), Routing (rules by category, team, level
   and words), Floods (limits, storms, quiet hours, comments, closing, coming back), Texts (the
   words of a ticket, with its preview) and Log. Everything is drawn from /api/helpdesk; the
   settings are kept only by Save. A full administrator's. */
(function () {
  'use strict';

  var HD = {d: null, cfg: null, saved: '', tab: 'overview', host: null, busy: false};
  var TABS = [['overview', 'Overview', 'pulse'], ['connection', 'Connection', 'plug'],
              ['sent', 'What is sent', 'bell'], ['routing', 'Routing', 'next'],
              ['floods', 'Floods', 'shield'], ['texts', 'Texts', 'edit'], ['log', 'Log', 'log']];
  var VERDICT = {
    ticket: ['ok', 'Ticket'], make: ['info', 'Due now'], wait: ['warn', 'Waits'],
    held: ['warn', 'Held - the limit'], quiet: ['dim', 'Held - quiet'], off: ['dim', 'Not sent'],
    muted: ['dim', 'Muted'], skip: ['dim', 'Left out']
  };
  var ACTION = {
    make: ['ok', 'Raised'], comment: ['info', 'Commented'], close: ['ok', 'Closed'],
    reopen: ['warn', 'Back'], trial: ['violet', 'Trial'], error: ['bad', 'Error'],
    found: ['info', 'Found'], left: ['dim', 'Left closed'], over: ['dim', 'Over'],
    test: ['violet', 'Test'], forget: ['dim', 'Forgotten'], attach: ['info', 'Attached']
  };

  function hdApi(act, b) { return api('helpdesk', Object.assign({action: act}, b || {})); }
  /* An answer that says no as its result (1.0.376): {ok: false, steps...} with 200 is the test's
     finding - api() threw it as "HTTP 200", and the steps were never drawn. */
  function hdAsk(act, b) {
    return hdApi(act, b).catch(function (e) {
      if (e && e.status >= 200 && e.status < 300 && e.data && e.data.ok === false && !e.data.error) return e.data;
      throw e;
    });
  }
  function tr(s) {
    try { var got = typeof i18nText === 'function' ? i18nText(s) : null; return got || s; } catch (e) { return s; }
  }
  function data(kind, cls, text) { return noI18n(el(kind, cls, text)); }
  function ic(key, size, cls) {
    var s = el('span', 'hd-ic' + (cls ? ' ' + cls : ''));
    s.innerHTML = iconMarkup(key, size || 16);
    s.setAttribute('aria-hidden', 'true');
    return s;
  }
  function pill(words, tone, icon, isData) {
    var c = el('span', 'hd-pill t-' + (tone || 'dim'));
    if (icon) c.appendChild(ic(icon, 12));
    c.appendChild((isData ? data : el)('span', '', words));
    return c;
  }
  function when(ts) { return ts ? stamp(ts).slice(0, 16) : '–'; }
  function mins(s) {
    s = Math.max(0, Math.round((s || 0) / 60));
    if (s < 60) return tr('{0} min').replace('{0}', s);
    var h = Math.floor(s / 60), m = s % 60;
    return tr('{0} h {1} min').replace('{0}', h).replace('{1}', m);
  }
  function clone(x) { return JSON.parse(JSON.stringify(x)); }
  function full() { return !!(typeof ME === 'object' && ME && ME.role === 'fulladmin'); }
  function catOf(id) {
    var got = ((HD.d && HD.d.categories) || []).filter(function (c) { return c.id === id; })[0];
    return got || {id: id, title: id, says: '', icon: 'bell'};
  }
  function dirty() { return HD.cfg && JSON.stringify(HD.cfg) !== HD.saved; }
  /* The changes wait for the one save bar of the settings at the bottom (admin.js PENDING),
     as on every other pane: Save the changes keeps them, Put them back drops them. */
  function touch() {
    if (typeof PENDING !== 'object' || typeof pendingSet !== 'function') return;
    if (dirty()) {
      if (!PENDING.helpdesk) pendingSet('helpdesk', {pane: 'helpdesk', save: saveNow, reset: function () {
        if (HD.saved) HD.cfg = JSON.parse(HD.saved);
        HD.extraBad = false;
        if (HD.host) draw();
      }});
    } else if (PENDING.helpdesk) {
      delete PENDING.helpdesk;
      if (typeof markDirtyCount === 'function') markDirtyCount();
    }
  }
  function numBox(v, min, max, set) {
    var i = el('input', 'hd-num');
    i.type = 'number';
    i.min = String(min);
    i.max = String(max);
    i.value = String(v === undefined || v === null ? '' : v);
    i.oninput = function () {
      var n = Number(i.value);
      if (i.value !== '' && !isNaN(n)) { set(Math.max(min, Math.min(max, Math.round(n)))); touch(); }
    };
    /* What is saved shown (1.0.376): 1 typed where 3 is the least was saved as 3, the box said 1;
       an empty box kept the value before. */
    i.onchange = function () {
      var n = Number(i.value);
      if (i.value === '' || isNaN(n)) { i.value = String(v === undefined || v === null ? '' : v); return; }
      i.value = String(Math.max(min, Math.min(max, Math.round(n))));
      v = Number(i.value);
    };
    return i;
  }
  function textIn(v, ph, set, cls) {
    var i = textBox(v || '', ph || '', cls || 'hd-in');
    i.oninput = function () { set(i.value); touch(); };
    return i;
  }
  function listIn(v, ph, set) {
    return textIn((v || []).join(', '), ph, function (x) {
      set(x.split(/[\n,;]+/).map(function (y) { return y.trim(); }).filter(Boolean));
    });
  }
  function sw(on, set) {
    var s = switchBox(on);
    s._input.onchange = function () { set(!!s._get()); touch(); };
    return s;
  }
  function seg(pairs, value, set, cls) {
    var s = el('div', 'hd-seg' + (cls ? ' ' + cls : ''));
    s.setAttribute('role', 'radiogroup');
    pairs.forEach(function (p) {
      var b = el('button', 'hd-segb' + (String(p[0]) === String(value) ? ' on' : ''));
      b.type = 'button';
      b.dataset.v = p[0];
      b.setAttribute('role', 'radio');
      b.setAttribute('aria-checked', String(p[0]) === String(value) ? 'true' : 'false');
      if (p[2]) b.appendChild(ic(p[2], 14));
      var w = el('span', 'hd-segw');
      w.appendChild(el('b', '', p[1]));
      if (p[3]) w.appendChild(el('small', '', p[3]));
      b.appendChild(w);
      b.onclick = function () {
        s.querySelectorAll('.hd-segb').forEach(function (x) {
          x.classList.toggle('on', x === b);
          x.setAttribute('aria-checked', x === b ? 'true' : 'false');
        });
        set(p[0]);
        touch();
      };
      s.appendChild(b);
    });
    return s;
  }
  function field(label, input, says, cls) {
    var f = formField(label, input, says);
    f.classList.add('hd-f');
    if (cls) f.classList.add(cls);
    return f;
  }
  function card(icon, title, says, tone) {
    var c = el('section', 'hd-card' + (tone ? ' k-' + tone : ''));
    var h = el('div', 'hd-card-h');
    h.appendChild(ic(icon, 18, 'hd-card-ic'));
    var w = el('div', 'hd-card-hw');
    w.appendChild(el('h3', '', title));
    if (says) w.appendChild(el('p', 'muted small', says));
    h.appendChild(w);
    c.appendChild(h);
    var b = el('div', 'hd-card-b');
    c.appendChild(b);
    c._b = b;
    c._h = h;
    return c;
  }
  function grid(cls) { return el('div', 'hd-grid' + (cls ? ' ' + cls : '')); }
  function btn(words, icon, cls, go) {
    var b = el('button', 'btn' + (cls ? ' ' + cls : ''));
    b.type = 'button';
    if (icon) b.appendChild(ic(icon, 15));
    b.appendChild(el('span', '', words));
    b.onclick = function () { go(b); };
    return b;
  }

  /* ---- the pane ---------------------------------------------------------------------------- */
  function drawPane() {
    var host = $('hd-host');
    if (!host) return;
    HD.host = host;
    if (!full()) {
      clear(host);
      host.appendChild(el('p', 'muted', 'Only a full administrator sets the helpdesk.'));
      return;
    }
    if (!host.firstChild) host.appendChild(el('div', 'hd-loading', 'Asking…'));
    api('helpdesk').then(function (d) {
      HD.d = d;
      if (!HD.cfg || !dirty()) {
        HD.cfg = clone(d.config);
        HD.extraBad = false;
        HD.saved = JSON.stringify(HD.cfg);
      }
      draw();
    }).catch(function (e) {
      clear(host);
      host.appendChild(el('p', 'bad', (e && e.message) || String(e)));
    });
  }

  function draw() {
    var host = HD.host;
    var keepY = window.scrollY;
    clear(host);
    var root = el('div', 'hd');
    root.appendChild(hero());
    var tabs = el('div', 'hd-tabs');
    tabs.setAttribute('role', 'tablist');
    TABS.forEach(function (t) {
      var b = el('button', 'hd-tab' + (HD.tab === t[0] ? ' on' : ''));
      b.type = 'button';
      b.dataset.tab = t[0];
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', HD.tab === t[0] ? 'true' : 'false');
      b.appendChild(ic(t[2], 15));
      b.appendChild(el('span', '', t[1]));
      if (t[0] === 'overview') {
        var n = ((HD.d && HD.d.problems) || []).length;
        if (n) b.appendChild(data('em', 'hd-tab-n', String(n)));
      }
      b.onclick = function () { HD.tab = t[0]; draw(); };
      tabs.appendChild(b);
    });
    root.appendChild(tabs);
    var body = el('div', 'hd-body');
    body.dataset.tab = HD.tab;
    ({overview: tabOverview, connection: tabConnection, sent: tabSent, routing: tabRouting,
      floods: tabFloods, texts: tabTexts, log: tabLog})[HD.tab](body);
    root.appendChild(body);
    host.appendChild(root);
    touch();
    window.scrollTo(0, keepY);
  }

  /* ---- the hero ---------------------------------------------------------------------------- */
  function hero() {
    var d = HD.d, c = HD.cfg;
    var mode = !c.on ? 'off' : (c.trial ? 'trial' : 'live');
    var h = el('section', 'hd-hero m-' + mode);
    var top = el('div', 'hd-hero-top');
    var logo = el('div', 'hd-logo');
    logo.innerHTML = '<svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true"><defs><linearGradient id="hdg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4c9aff"/><stop offset="1" stop-color="#0052cc"/></linearGradient></defs><path d="M16 3l5.6 5.6L16 14.2l-5.6-5.6z" fill="url(#hdg)"/><path d="M16 17.8l5.6 5.6L16 29l-5.6-5.6z" fill="url(#hdg)" opacity=".75"/><path d="M8.6 10.4l5.6 5.6-5.6 5.6L3 16z" fill="url(#hdg)" opacity=".9"/><path d="M23.4 10.4L29 16l-5.6 5.6-5.6-5.6z" fill="#2684ff"/></svg>';
    top.appendChild(logo);
    var tw = el('div', 'hd-hero-tw');
    var t = el('h2', 'hd-hero-t', 'Jira Service Management');
    tw.appendChild(t);
    var sub = el('p', 'hd-hero-s');
    sub.textContent = tr(mode === 'off' ? 'Switched off - no ticket is raised.' :
      mode === 'trial' ? 'The trial: it says in the log what it would raise - nothing is sent to Jira.' :
        'Live: what lasts long enough becomes a ticket in Jira.');
    tw.appendChild(sub);
    var chips = el('div', 'hd-hero-chips');
    chips.appendChild(pill(c.variant === 'dc' ? 'Data Center' : 'Cloud', 'info', 'globe'));
    if (c.url) chips.appendChild(pill(c.url.replace(/^https?:\/\//, ''), 'dim', 'net', true));
    chips.appendChild(pill(c.how === 'issue' ? (tr('Issue in {0}').replace('{0}', c.project_key || '?')) :
      tr('Request in service desk {0}').replace('{0}', c.servicedesk_id || '?'), 'dim', 'list', true));
    if (d.quiet_now) chips.appendChild(pill('Quiet hours now', 'warn', 'clock'));
    if (d.maintenance) chips.appendChild(pill('Maintenance - held', 'warn', 'gear'));
    if (!d.lead) chips.appendChild(pill('The other node sends', 'dim', 'ethernet'));
    tw.appendChild(chips);
    top.appendChild(tw);
    /* the master switch */
    var ms = seg([['off', 'Off', 'power', 'nothing'], ['trial', 'Trial', 'eye', 'only said'],
                  ['live', 'Live', 'play', 'tickets raised']], mode, function (v) {
      HD.cfg.on = v !== 'off';
      HD.cfg.trial = v === 'trial';
      draw();
    }, 'hd-master');
    ms.id = 'hd-mode';
    top.appendChild(ms);
    h.appendChild(top);
    /* the numbers */
    var tiles = el('div', 'hd-tiles');
    var waits = (d.problems || []).filter(function (p) { return p.verdict === 'wait' || p.verdict === 'held' || p.verdict === 'quiet'; }).length;
    var stats = [
      ['ticket', (d.tickets || []).length, 'tickets open', 'info'],
      ['bell', (d.problems || []).length, 'problems now', (d.problems || []).length ? 'warn' : 'ok'],
      ['clock', waits, 'waiting', waits ? 'warn' : 'ok'],
      ['up', d.made_hour + (c.per_hour ? ' / ' + c.per_hour : ''), 'raised this hour', 'violet'],
      ['chart', d.made_day + (c.per_day ? ' / ' + c.per_day : ''), 'raised in 24 h', 'violet']
    ];
    stats.forEach(function (s) {
      var x = el('div', 'hd-tile t-' + s[3]);
      x.appendChild(ic(s[0] === 'ticket' ? 'list' : s[0], 16, 'hd-tile-ic'));
      x.appendChild(data('b', 'hd-tile-v', String(s[1])));
      x.appendChild(el('span', 'hd-tile-l', s[2]));
      tiles.appendChild(x);
    });
    var last = el('div', 'hd-tile hd-tile-last t-' + (d.last_error ? 'bad' : d.last_ok ? 'ok' : 'dim'));
    last.appendChild(ic(d.last_error ? 'flag' : 'check', 16, 'hd-tile-ic'));
    last.appendChild(data('b', 'hd-tile-v', d.checked ? ago(d.checked) : '–'));
    last.appendChild(el('span', 'hd-tile-l', d.last_error ? 'last turn - an error' : 'last turn'));
    tiles.appendChild(last);
    h.appendChild(tiles);
    if (d.last_error) {
      var e = el('div', 'hd-alert bad');
      e.appendChild(ic('flag', 16));
      var ew = el('div', '');
      ew.appendChild(el('b', '', 'Jira refused or could not be reached'));
      ew.appendChild(data('span', 'hd-alert-s', d.last_error));
      if (d.back_until && d.back_until * 1000 > Date.now()) ew.appendChild(el('span', 'muted small', tr('Tried again at {0}.').replace('{0}', when(d.back_until))));
      e.appendChild(ew);
      h.appendChild(e);
    } else if (d.ready && c.on) {
      var r = el('div', 'hd-alert warn');
      r.appendChild(ic('info', 16));
      r.appendChild(el('span', '', d.ready === 'the connection is not set' ? 'The connection is not set yet - see Connection.' : d.ready));
      h.appendChild(r);
    }
    return h;
  }

  /* ---- Overview ------------------------------------------------------------------------------- */
  function tabOverview(b) {
    var d = HD.d;
    var probs = d.problems || [];
    var c1 = card('bell', 'What each problem gets now', 'Everything otp sees wrong now, and what the helpdesk does with it - as set and saved.', 'info');
    if (!probs.length) {
      var e = el('div', 'hd-empty');
      e.appendChild(ic('check', 28, 'hd-empty-ic'));
      e.appendChild(el('b', '', 'Nothing is wrong now'));
      e.appendChild(el('span', 'muted', 'When something is, it is listed here with what happens to it.'));
      c1._b.appendChild(e);
    }
    var list = el('div', 'hd-probs');
    probs.sort(function (a, b) { return (a.level === 'bad' ? 0 : 1) - (b.level === 'bad' ? 0 : 1) || a.since - b.since; });
    probs.forEach(function (p) {
      var row = el('div', 'hd-prob lv-' + p.level);
      row.dataset.key = p.key;
      var cat = catOf(p.category);
      row.appendChild(ic(cat.icon, 17, 'hd-prob-ic'));
      var w = el('div', 'hd-prob-w');
      w.appendChild(data('b', 'hd-prob-t', p.title));
      var meta = el('div', 'hd-prob-m');
      meta.appendChild(pill(cat.title, 'dim'));
      meta.appendChild(pill(p.level === 'bad' ? 'fault' : 'warning', p.level === 'bad' ? 'bad' : 'warn'));
      if (p.node) meta.appendChild(pill(p.node, 'dim', 'ethernet', true));
      if (p.team) meta.appendChild(pill(p.team, 'dim', 'people', true));
      if (p.route) meta.appendChild(pill(tr('rule: {0}').replace('{0}', p.route), 'violet', 'next', true));
      meta.appendChild(data('span', 'muted small', tr('seen since {0}').replace('{0}', when(p.since))));
      w.appendChild(meta);
      row.appendChild(w);
      var v = VERDICT[p.verdict] || ['dim', p.verdict];
      var vw = el('div', 'hd-prob-v');
      var vp;
      if (p.verdict === 'ticket' && p.ticket) {
        vp = el(p.url ? 'a' : 'span', 'hd-pill t-ok hd-tk');
        if (p.url) { vp.href = p.url; vp.target = '_blank'; vp.rel = 'noopener'; }
        vp.appendChild(ic('list', 12));
        vp.appendChild(data('span', '', p.ticket === 'TRIAL' ? tr('in the trial') : p.ticket));
      } else if (p.verdict === 'wait') {
        vp = pill(tr('Waits {0}').replace('{0}', mins(p.wait_s)), 'warn', 'clock', true);
      } else {
        vp = pill(v[1], v[0]);
      }
      vw.appendChild(vp);
      vw.appendChild(el('span', 'muted small hd-why', p.why));
      row.appendChild(vw);
      var acts = el('div', 'hd-prob-a');
      var muted = HD.cfg.muted && (p.key in HD.cfg.muted);
      if (p.verdict === 'muted' || muted) {
        acts.appendChild(btn('Unmute', 'undo', 'small', function (bt) { mute(p.key, null, bt); }));
      } else {
        acts.appendChild(btn('Mute a day', 'clock', 'small', function (bt) { mute(p.key, Date.now() / 1000 + 86400, bt); }));
        acts.appendChild(btn('For good', 'ban', 'small ghost', function (bt) { mute(p.key, 0, bt); }));
      }
      if (p.verdict === 'ticket') acts.appendChild(btn('Forget', 'forget', 'small ghost', function (bt) { forget(p.key, bt); }));
      row.appendChild(acts);
      list.appendChild(row);
    });
    c1._b.appendChild(list);
    b.appendChild(c1);
    /* the tickets */
    var tks = d.tickets || [];
    var c2 = card('list', 'Tickets open', 'One ticket a problem while it lasts; closed when it has been over long enough.', 'ok');
    if (!tks.length) c2._b.appendChild(el('p', 'muted', 'No ticket is open.'));
    var tl = el('div', 'hd-tks');
    tks.forEach(function (t) {
      var r = el('div', 'hd-tkr' + (t.gone ? ' gone' : ''));
      var k = el(t.url ? 'a' : 'span', 'hd-tkk');
      if (t.url) { k.href = t.url; k.target = '_blank'; k.rel = 'noopener'; }
      k.appendChild(data('span', '', t.ticket === 'TRIAL' ? tr('trial') : t.ticket));
      r.appendChild(k);
      var w = el('div', 'hd-tkw');
      w.appendChild(data('b', '', t.title || t.key));
      var m = el('div', 'hd-prob-m');
      m.appendChild(pill(catOf(t.category).title, 'dim'));
      if (t.storm) m.appendChild(pill('storm', 'warn', 'flag'));
      m.appendChild(data('span', 'muted small', tr('raised {0}').replace('{0}', when(t.made_at))));
      if (t.gone) m.appendChild(pill('over - closing soon', 'ok', 'check'));
      if (t.human_closed) m.appendChild(pill('closed in Jira', 'dim'));
      w.appendChild(m);
      r.appendChild(w);
      tl.appendChild(r);
    });
    c2._b.appendChild(tl);
    b.appendChild(c2);
    /* the actions */
    var c3 = card('play', 'Now', 'A turn runs by itself every minute on the node that leads.', 'violet');
    var row = el('div', 'hd-acts');
    row.appendChild(btn('Run a turn now', 'refresh', '', function (bt) {
      if (dirty()) { toast('Save the settings first', 'warn'); return; }
      busy(bt, true);
      hdAsk('run', {}).then(function (x) {
        var r = x.result || {};
        toast(r.error ? r.error : tr('done: {0} raised, {1} commented, {2} closed, {3} held').replace('{0}', r.made || 0).replace('{1}', r.commented || 0).replace('{2}', r.closed || 0).replace('{3}', r.held || 0), r.error ? 'bad' : 'good');
        drawPane();
      }).catch(oops).then(function () { busy(bt, false); });
    }));
    if (!(HD.d && HD.d.config && HD.d.config.on)) {
      row.lastChild.disabled = true;
      row.lastChild.title = tr('Switched off: a turn sends nothing. Switch on the trial or live and save first.');
    }
    else if (HD.d && HD.d.lead === false) {
      row.lastChild.disabled = true;
      row.lastChild.title = tr('The turns run on the node that leads (the one sending the alerts) - run it there.');
    }
    row.appendChild(btn('Raise a test ticket', 'flag', 'ghost', function () {
      if (dirty()) { toast('Save the settings first', 'warn'); return; }
      confirmThen(tr('Raise a test ticket'), htmlText(tr('A real ticket is raised in Jira now, saying it is a test from otp - whatever the trial and the limits. It can be closed at once.')), 'Raise it', function () {
        hdApi('test', {}).then(function (x) {
          toast(x.message || 'raised', 'good');
          drawPane();
        }).catch(oops);
      }, false);
    }));
    c3._b.appendChild(row);
    b.appendChild(c3);
  }
  function mute(key, until, bt) {
    busy(bt, true);
    hdApi('mute', {key: key, until: until}).then(function (x) {
      HD.cfg.muted = x.muted || {};
      var was = JSON.parse(HD.saved);
      was.muted = x.muted || {};
      HD.saved = JSON.stringify(was);
      toast(until === null ? 'unmuted' : 'muted', 'good');
      drawPane();
    }).catch(oops).then(function () { busy(bt, false); });
  }
  function forget(key, bt) {
    confirmThen(tr('Forget the ticket'), htmlText(tr('otp forgets which ticket this problem has - Jira is not touched. The next turn may raise a new one.')), 'Forget it', function () {
      hdApi('forget', {key: key}).then(function () { toast('forgotten', 'good'); drawPane(); }).catch(oops);
    });
  }

  /* ---- Connection ------------------------------------------------------------------------------ */
  function tabConnection(b) {
    var c = HD.cfg;
    var g = grid('two');
    var c1 = card('globe', 'Jira', 'Where it is and how otp signs in. The token is kept sealed and never shown again.', 'info');
    c1._b.appendChild(field('Which Jira', seg([['cloud', 'Cloud', 'globe', 'site.atlassian.net'], ['dc', 'Data Center', 'db', 'Server / on premises']], c.variant, function (v) {
      c.variant = v;
      if (v === 'cloud' && c.auth === 'bearer' && !c.user) c.auth = 'basic';
      draw();
    })));
    var url = textIn(c.url, c.variant === 'dc' ? 'https://jira.firm.cz/jira' : 'https://firm.atlassian.net', function (v) { c.url = v.trim(); });
    url.id = 'hd-url';
    c1._b.appendChild(field('Address', url, c.variant === 'dc' ? 'With its context path, if it has one.' : 'The site, without /jira or /servicedesk.'));
    c1._b.appendChild(field('Signing in', seg([['basic', 'User and token', 'person', c.variant === 'dc' ? 'user and password' : 'e-mail and API token'], ['bearer', 'Personal access token', 'key', c.variant === 'dc' ? 'Jira 8.14 and newer' : 'an OAuth / service account token']], c.auth, function (v) { c.auth = v; draw(); })));
    if (c.auth === 'basic') {
      var u = textIn(c.user, c.variant === 'dc' ? 'otp-robot' : 'robot@firm.cz', function (v) { c.user = v.trim(); });
      u.id = 'hd-user';
      c1._b.appendChild(field(c.variant === 'dc' ? 'User' : 'E-mail of the account', u));
    }
    var tok = secretBox(c.token || '', c.token_set ? '' : (c.auth === 'bearer' ? 'the personal access token' : (c.variant === 'dc' ? 'the password' : 'the API token')));
    tok.id = 'hd-token';
    var tokIn = tok._input || tok;
    tokIn.addEventListener('input', function () { c.token = tokIn.value; touch(); });
    c1._b.appendChild(field(c.auth === 'bearer' ? 'Token' : (c.variant === 'dc' ? 'Password or token' : 'API token'), tok,
      c.variant === 'cloud' ? 'Made at id.atlassian.com → Security → API tokens, for an account that may raise requests in the service desk.' :
        'Profile → Personal Access Tokens on Jira 8.14 and newer; a password where basic sign-in is allowed.'));
    var adv = el('details', 'hd-adv');
    adv.appendChild(el('summary', '', 'TLS, a CA of your own, the proxy'));
    var ag = el('div', 'hd-adv-b');
    ag.appendChild(field('Check its certificate', sw(c.verify_tls, function (v) { c.verify_tls = v; }), 'Off only for a test - anyone between could read the token.'));
    var ca = el('textarea', 'hd-ta mono');
    ca.rows = 4;
    ca.placeholder = '-----BEGIN CERTIFICATE-----';
    ca.value = c.ca_pem || '';
    ca.oninput = function () { c.ca_pem = ca.value; touch(); };
    ag.appendChild(field('A CA of your own (PEM)', ca, 'For Data Center behind the firm\'s own CA: its root (and intermediates).'));
    ag.appendChild(field('Through the proxy', sw(c.proxy, function (v) { c.proxy = v; }), 'The one of Settings → Proxy.'));
    ag.appendChild(field('Timeout (s)', numBox(c.timeout_s, 3, 120, function (v) { c.timeout_s = v; })));
    adv.appendChild(ag);
    c1._b.appendChild(adv);
    var tryRow = el('div', 'hd-acts');
    var steps = el('div', 'hd-steps');
    tryRow.appendChild(btn('Try the connection', 'plug', 'primary', function (bt) {
      busy(bt, true);
      clear(steps);
      steps.appendChild(el('div', 'muted small', 'Asking Jira…'));
      hdAsk('try', {config: c}).then(function (x) {
        clear(steps);
        (x.steps || []).forEach(function (s) {
          var r = el('div', 'hd-step ' + (s.ok ? 'ok' : 'bad'));
          r.appendChild(ic(s.ok ? 'check' : 'close', 14, 'hd-step-ic'));
          var w = el('div', '');
          w.appendChild(el('b', '', s.step));
          w.appendChild(data('span', '', s.words + (s.ms !== undefined ? '  ·  ' + s.ms + ' ms' : '')));
          r.appendChild(w);
          steps.appendChild(r);
        });
        if (x.info) HD.info = x.info;
        if (x.info && x.info.servicedesks) HD.lists.servicedesks = x.info.servicedesks;
        if (x.info && x.info.request_types) HD.lists.request_types = x.info.request_types;
        if (x.info && x.info.projects) HD.lists.projects = x.info.projects;
      }).catch(function (e) {
        clear(steps);
        steps.appendChild(data('div', 'hd-step bad', (e && e.message) || String(e)));
      }).then(function () { busy(bt, false); });
    }));
    c1._b.appendChild(tryRow);
    c1._b.appendChild(steps);
    g.appendChild(c1);
    /* where tickets go */
    var c2 = card('list', 'Where tickets go', 'A request of a service desk (customers see it on the portal) or a plain issue of a project.', 'violet');
    c2._b.appendChild(field('A ticket is', seg([['request', 'Service desk request', 'people', 'servicedeskapi'], ['issue', 'Jira issue', 'list', 'a project\'s issue']], c.how, function (v) { c.how = v; draw(); })));
    if (c.how === 'request') {
      c2._b.appendChild(picker('Service desk', 'servicedesks', c.servicedesk_id, function (v) { c.servicedesk_id = v; c.request_type_id = ''; draw(); }, {}, function (x) { return x.name + ' (' + x.key + ')'; }, 'hd-sd'));
      c2._b.appendChild(picker('Request type', 'request_types', c.request_type_id, function (v) { c.request_type_id = v; }, {servicedesk_id: c.servicedesk_id}, function (x) { return x.name; }, 'hd-rt', !c.servicedesk_id));
      c2._b.appendChild(field('Raised on behalf of', textIn(c.on_behalf, c.variant === 'cloud' ? 'accountId (empty: the account itself)' : 'username (empty: the account itself)', function (v) { c.on_behalf = v.trim(); }), 'A customer the request is raised for; empty - the account otp signs in as.'));
      c2._b.appendChild(field('Participants', listIn(c.participants, c.variant === 'cloud' ? 'accountIds, comma between' : 'usernames, comma between', function (v) { c.participants = v; }), 'They see the request and get its mails.'));
    } else {
      c2._b.appendChild(picker('Project', 'projects', c.project_key, function (v) { c.project_key = v; draw(); }, {}, function (x) { return x.name + ' (' + x.key + ')'; }, 'hd-pk', false, 'key'));
      c2._b.appendChild(picker('Issue type', 'issue_types', c.issue_type, function (v) { c.issue_type = v; }, {project_key: c.project_key}, function (x) { return x.name; }, 'hd-it', !c.project_key, 'name'));
    }
    c2._b.appendChild(field('Assignee', textIn(c.assignee, c.variant === 'cloud' ? 'accountId (empty: as Jira assigns)' : 'username (empty: as Jira assigns)', function (v) { c.assignee = v.trim(); })));
    c2._b.appendChild(field('Labels', listIn(c.labels, 'otp, mfa', function (v) { c.labels = v; }), 'On every ticket - without spaces.'));
    c2._b.appendChild(field('Components', listIn(c.components, 'MFA', function (v) { c.components = v; })));
    var row = el('div', 'hd-row2');
    row.appendChild(field('A label of the problem', sw(c.key_label, function (v) { c.key_label = v; }), 'otp-… on each ticket: the same problem is never raised twice, even after the state was lost.'));
    row.appendChild(field('Set the priority', sw(c.priority_field, function (v) { c.priority_field = v; }), 'Off where the screen has no priority.'));
    c2._b.appendChild(row);
    var ef = el('textarea', 'hd-ta mono hd-extra');
    ef.rows = 3;
    ef.placeholder = '{"customfield_10010": {"id": "10200"}}';
    ef.value = c.extra_fields && Object.keys(c.extra_fields).length ? JSON.stringify(c.extra_fields, null, 1) : '';
    /* What was typed and is not JSON kept across tabs (1.0.376): drawn again, the last good value
       stood in its place and was saved as it, the text lost. */
    if (HD.extraBad && typeof HD.extraText === 'string') { ef.value = HD.extraText; ef.classList.add('bad'); }
    ef.oninput = function () {
      HD.extraText = ef.value;
      try { c.extra_fields = ef.value.trim() ? JSON.parse(ef.value) : {}; ef.classList.remove('bad'); HD.extraBad = false; } catch (e) { ef.classList.add('bad'); HD.extraBad = true; }
      touch();
    };
    c2._b.appendChild(field('Other fields (JSON)', ef, 'Merged into each ticket\'s fields - the ids of custom fields differ on every Jira (Load the fields of the request type).'));
    if (c.how === 'request' && c.servicedesk_id && c.request_type_id) {
      var fl = el('div', 'hd-fields');
      c2._b.appendChild(btn('Show the fields of the request type', 'list', 'small ghost', function (bt) {
        busy(bt, true);
        hdApi('lookup', {what: 'fields', config: c, servicedesk_id: c.servicedesk_id, request_type_id: c.request_type_id}).then(function (x) {
          clear(fl);
          (x.items || []).forEach(function (f) {
            var r = el('div', 'hd-fld');
            r.appendChild(data('code', '', f.id));
            r.appendChild(data('span', '', f.name));
            if (f.required) r.appendChild(pill('required', 'warn'));
            if (f.values && f.values.length) r.appendChild(data('span', 'muted small', f.values.slice(0, 6).map(function (v) { return v.name + '=' + v.id; }).join(', ')));
            fl.appendChild(r);
          });
        }).catch(oops).then(function () { busy(bt, false); });
      }));
      c2._b.appendChild(fl);
    }
    g.appendChild(c2);
    b.appendChild(g);
  }
  HD.lists = {};
  function picker(label, what, value, set, more, words, id, disabled, valKey) {
    valKey = valKey || 'id';
    var wrap = el('div', 'hd-pick');
    var items = HD.lists[what + JSON.stringify(more)] || HD.lists[what] || [];
    var s;
    var draw1 = function () {
      clear(wrap);
      if (items.length) {
        var pairs = [['', '- ' + tr('choose') + ' -']].concat(items.map(function (x) { return [x[valKey], words(x)]; }));
        if (value && !items.some(function (x) { return String(x[valKey]) === String(value); })) pairs.push([value, value]);
        s = selectBox(pairs, value || '');
        noI18n(s);
        s.onchange = function () { value = s.value; set(s.value); touch(); };
      } else {
        s = textIn(value, valKey === 'id' ? tr('its number') : tr('its name'), function (v) { value = v.trim(); set(value); });
      }
      s.id = id;
      s.disabled = !!disabled;
      wrap.appendChild(s);
      var lb = btn('Load from Jira', 'download', 'small ghost', function (bt) {
        busy(bt, true);
        hdApi('lookup', Object.assign({what: what, config: HD.cfg}, more)).then(function (x) {
          items = x.items || [];
          HD.lists[what + JSON.stringify(more)] = items;
          if (!items.length) toast('Jira offers none', 'warn');
          draw1();
        }).catch(oops).then(function () { busy(bt, false); });
      });
      lb.disabled = !!disabled;
      wrap.appendChild(lb);
    };
    draw1();
    return field(label, wrap);
  }

  /* ---- What is sent ---------------------------------------------------------------------------- */
  function tabSent(b) {
    var c = HD.cfg;
    var lead = el('p', 'hd-lede', 'Each kind of problem on or off. A ticket only for what lasts long enough - a node restarting or a directory server rebooting is gone again in a moment.');
    b.appendChild(lead);
    var g = grid('cats');
    (HD.d.categories || []).forEach(function (cat) {
      var cc = c.categories[cat.id] || {};
      var n = (HD.d.counts || {})[cat.id] || 0;
      var k = el('section', 'hd-cat' + (cc.on ? ' on' : ''));
      k.dataset.cat = cat.id;
      var h = el('div', 'hd-cat-h');
      h.appendChild(ic(cat.icon, 18, 'hd-cat-ic'));
      var w = el('div', 'hd-cat-hw');
      w.appendChild(el('b', '', cat.title));
      if (n) w.appendChild(pill(tr('{0} now').replace('{0}', n), 'warn', null, true));
      h.appendChild(w);
      var s = sw(cc.on, function (v) { cc.on = v; k.classList.toggle('on', v); });
      s.classList.add('hd-cat-sw');
      h.appendChild(s);
      k.appendChild(h);
      k.appendChild(el('p', 'muted small hd-cat-s', cat.says));
      var f = el('div', 'hd-cat-f');
      f.appendChild(field('Level', seg([['bad', 'Faults'], ['warn', 'Warnings too']], cc.level, function (v) { cc.level = v; }, 'mini')));
      var two = el('div', 'hd-row2');
      two.appendChild(field('Lasts at least (min)', numBox(cc.delay_min, 0, 43200, function (v) { cc.delay_min = v; })));
      var pr = selectBox([['', '- ' + tr('none') + ' -']].concat((HD.d.priorities || []).map(function (p) { return [p, p]; })), cc.priority || '');
      pr.onchange = function () { cc.priority = pr.value; touch(); };
      two.appendChild(field('Priority', pr));
      f.appendChild(two);
      var three = el('div', 'hd-row2');
      three.appendChild(field('Comment every (h)', numBox(cc.repeat_h, 0, 8760, function (v) { cc.repeat_h = v; }), '0: as in Floods.'));
      three.appendChild(field('Close when over', sw(cc.resolve !== false, function (v) { cc.resolve = v; })));
      f.appendChild(three);
      f.appendChild(field('Its own labels', listIn(cc.labels, 'certificates', function (v) { cc.labels = v; })));
      k.appendChild(f);
      g.appendChild(k);
    });
    b.appendChild(g);
    var c2 = card('ban', 'Never sent', 'A problem whose key, title or words hold one of these is never raised. Muted problems are listed below.', 'warn');
    var ex = el('textarea', 'hd-ta');
    ex.rows = 3;
    ex.placeholder = tr('one a line, e.g. staging or lab-');
    ex.value = (c.exclude || []).join('\n');
    ex.oninput = function () { c.exclude = ex.value.split(/\n+/).map(function (x) { return x.trim(); }).filter(Boolean); touch(); };
    c2._b.appendChild(field('Words left out', ex));
    var mt = el('div', 'hd-muted');
    var keys = Object.keys(c.muted || {});
    if (!keys.length) mt.appendChild(el('span', 'muted small', 'Nothing is muted. Mute a problem on the Overview.'));
    keys.forEach(function (k) {
      var u = c.muted[k];
      var r = el('div', 'hd-mutedr');
      r.appendChild(data('code', '', k));
      r.appendChild(data('span', 'muted small', Number(u) ? tr('until {0}').replace('{0}', when(u)) : tr('for good')));
      r.appendChild(btn('Unmute', 'undo', 'small ghost', function (bt) { mute(k, null, bt); }));
      mt.appendChild(r);
    });
    c2._b.appendChild(field('Muted', mt));
    b.appendChild(c2);
  }

  /* ---- Routing --------------------------------------------------------------------------------- */
  function tabRouting(b) {
    var c = HD.cfg;
    c.routes = c.routes || [];
    b.appendChild(el('p', 'hd-lede', 'Rules looked at in order - the first that matches decides: another service desk or request type, project, priority, assignee, labels - or leave the problem out. A problem no rule matches goes as set in Connection.'));
    var list = el('div', 'hd-routes');
    if (!c.routes.length) {
      var e = el('div', 'hd-empty');
      e.appendChild(ic('next', 26, 'hd-empty-ic'));
      e.appendChild(el('b', '', 'No rule yet'));
      e.appendChild(el('span', 'muted', 'Every ticket goes where Connection says. Add a rule to send a team\'s certificates elsewhere, or to leave a lab out.'));
      list.appendChild(e);
    }
    c.routes.forEach(function (r, i) {
      var k = el('section', 'hd-route' + (r.on === false ? ' off' : '') + (r.skip ? ' skip' : ''));
      var h = el('div', 'hd-route-h');
      h.appendChild(data('span', 'hd-route-n', String(i + 1)));
      var nm = textIn(r.name, tr('Rule {0}').replace('{0}', i + 1), function (v) { r.name = v; }, 'hd-in hd-route-name');
      h.appendChild(nm);
      h.appendChild(sw(r.on !== false, function (v) { r.on = v; k.classList.toggle('off', !v); }));
      var up = btn('', 'up', 'small ghost icon', function () { if (i) { c.routes.splice(i - 1, 0, c.routes.splice(i, 1)[0]); draw(); } });
      up.title = tr('Earlier');
      up.disabled = i === 0;
      var dn = btn('', 'down', 'small ghost icon', function () { if (i < c.routes.length - 1) { c.routes.splice(i + 1, 0, c.routes.splice(i, 1)[0]); draw(); } });
      dn.title = tr('Later');
      dn.disabled = i === c.routes.length - 1;
      var del = btn('', 'trash', 'small ghost icon danger', function () { c.routes.splice(i, 1); draw(); });
      del.title = tr('Delete the rule');
      h.appendChild(up);
      h.appendChild(dn);
      h.appendChild(del);
      k.appendChild(h);
      var cols = el('div', 'hd-route-c');
      var m = el('div', 'hd-route-m');
      m.appendChild(el('h4', '', 'When'));
      var cats = el('div', 'hd-chips');
      (HD.d.categories || []).forEach(function (cat) {
        var on = (r.categories || []).indexOf(cat.id) >= 0;
        var ch = el('button', 'hd-chip' + (on ? ' on' : ''));
        ch.type = 'button';
        ch.appendChild(ic(cat.icon, 12));
        ch.appendChild(el('span', '', cat.title));
        ch.onclick = function () {
          r.categories = r.categories || [];
          var at = r.categories.indexOf(cat.id);
          if (at >= 0) r.categories.splice(at, 1); else r.categories.push(cat.id);
          ch.classList.toggle('on', at < 0);
          touch();
        };
        cats.appendChild(ch);
      });
      m.appendChild(field('Categories', cats, 'None chosen: every one.'));
      var two = el('div', 'hd-row2');
      var lv = selectBox([['', tr('any')], ['bad', tr('faults')], ['warn', tr('warnings')]], r.level || '');
      lv.onchange = function () { r.level = lv.value; touch(); };
      two.appendChild(field('Level', lv));
      two.appendChild(field('Words in it', textIn(r.words, 'lb-web', function (v) { r.words = v; })));
      m.appendChild(two);
      cols.appendChild(m);
      var a = el('div', 'hd-route-m');
      a.appendChild(el('h4', '', 'Then'));
      a.appendChild(field('Leave it out', sw(r.skip, function (v) { r.skip = v; draw(); }), 'No ticket at all for what this rule matches.'));
      if (!r.skip) {
        var g2 = el('div', 'hd-row2');
        if (c.how === 'request') {
          g2.appendChild(field('Service desk', textIn(r.servicedesk_id, c.servicedesk_id || tr('as set'), function (v) { r.servicedesk_id = v.trim(); })));
          g2.appendChild(field('Request type', textIn(r.request_type_id, c.request_type_id || tr('as set'), function (v) { r.request_type_id = v.trim(); })));
        } else {
          g2.appendChild(field('Project', textIn(r.project_key, c.project_key || tr('as set'), function (v) { r.project_key = v.trim().toUpperCase(); })));
          g2.appendChild(field('Issue type', textIn(r.issue_type, c.issue_type || tr('as set'), function (v) { r.issue_type = v.trim(); })));
        }
        a.appendChild(g2);
        var g3 = el('div', 'hd-row2');
        var pr = selectBox([['', tr('as the category')]].concat((HD.d.priorities || []).map(function (p) { return [p, p]; })), r.priority || '');
        pr.onchange = function () { r.priority = pr.value; touch(); };
        g3.appendChild(field('Priority', pr));
        g3.appendChild(field('Assignee', textIn(r.assignee, tr('as set'), function (v) { r.assignee = v.trim(); })));
        a.appendChild(g3);
        var g4 = el('div', 'hd-row2');
        g4.appendChild(field('Labels', listIn(r.labels, 'europe', function (v) { r.labels = v; })));
        g4.appendChild(field('Components', listIn(r.components, tr('as set'), function (v) { r.components = v; })));
        a.appendChild(g4);
      }
      cols.appendChild(a);
      k.appendChild(cols);
      list.appendChild(k);
    });
    b.appendChild(list);
    var add = el('div', 'hd-acts');
    add.appendChild(btn('Add a rule', 'add', 'primary', function () {
      c.routes.push({name: '', on: true, categories: [], teams: [], level: '', words: '', skip: false, labels: [], components: []});
      draw();
    }));
    b.appendChild(add);
  }

  /* ---- Floods ---------------------------------------------------------------------------------- */
  function tabFloods(b) {
    var c = HD.cfg;
    c.quiet = c.quiet || {};
    b.appendChild(el('p', 'hd-lede', 'What keeps the helpdesk from being flooded - and from false alarms.'));
    var g = grid('two');
    var c1 = card('chart', 'Limits', 'New tickets at most - the rest wait, the faults first, the oldest first. Comments and closing are not counted.', 'violet');
    var r1 = el('div', 'hd-row2');
    r1.appendChild(field('An hour', numBox(c.per_hour, 0, 1000, function (v) { c.per_hour = v; }), '0: no limit.'));
    r1.appendChild(field('A day', numBox(c.per_day, 0, 10000, function (v) { c.per_day = v; })));
    c1._b.appendChild(r1);
    c1._b.appendChild(meter(HD.d.made_hour, c.per_hour, 'this hour'));
    c1._b.appendChild(meter(HD.d.made_day, c.per_day, 'in 24 h'));
    g.appendChild(c1);
    var c2 = card('flag', 'A storm', 'More problems beginning together than this - one cause, most often: one ticket that lists them all, closed when every one is over.', 'warn');
    var r2 = el('div', 'hd-row2');
    r2.appendChild(field('More than', numBox(c.storm, 0, 1000, function (v) { c.storm = v; }), '0: never one ticket for many.'));
    r2.appendChild(field('Within (min)', numBox(c.storm_window_min, 1, 240, function (v) { c.storm_window_min = v; })));
    c2._b.appendChild(r2);
    g.appendChild(c2);
    var c3 = card('clock', 'Quiet hours', 'No new ticket then - it waits for the morning. Faults may still go.', 'info');
    c3._b.appendChild(field('Quiet hours', sw(c.quiet.on, function (v) { c.quiet.on = v; })));
    var r3 = el('div', 'hd-row2');
    r3.appendChild(field('From', hourBox(c.quiet.from, function (v) { c.quiet.from = v; })));
    r3.appendChild(field('To', hourBox(c.quiet.to, function (v) { c.quiet.to = v; })));
    c3._b.appendChild(r3);
    var r3b = el('div', 'hd-row2');
    r3b.appendChild(field('The whole weekend', sw(c.quiet.weekend, function (v) { c.quiet.weekend = v; })));
    r3b.appendChild(field('Faults go through', sw(c.quiet.bad_through !== false, function (v) { c.quiet.bad_through = v; })));
    c3._b.appendChild(r3b);
    c3._b.appendChild(field('Held in maintenance', sw(c.respect_maintenance !== false, function (v) { c.respect_maintenance = v; }), 'While a node is in maintenance or upgraded, nothing new is raised.'));
    g.appendChild(c3);
    var c4 = card('refresh', 'While it lasts', 'One ticket a problem. A comment now and then that it is still there.', 'ok');
    c4._b.appendChild(field('Comment every (h)', numBox(c.repeat_h, 0, 8760, function (v) { c.repeat_h = v; }), '0: never - the ticket says it once.'));
    c4._b.appendChild(field('Comments are', seg([['internal', 'Internal', 'lock'], ['public', 'Public', 'people']], c.comment_public, function (v) { c.comment_public = v; }, 'mini')));
    c4._b.appendChild(field('A ticket closed in Jira', sw(c.leave_human_closed !== false, function (v) { c.leave_human_closed = v; }), 'Closed by a person while the problem lasts: left closed - no comments, not raised again until it is over and back.'));
    c4._b.appendChild(field('Look for it first', sw(c.dedupe !== false, function (v) { c.dedupe = v; }), 'Before a new ticket, Jira is asked for an open one with the problem\'s label.'));
    g.appendChild(c4);
    var c5 = card('check', 'When it is over', 'Not at once: a problem that comes and goes would close and open tickets all day.', 'ok');
    c5._b.appendChild(field('Over for at least (min)', numBox(c.resolve_after_min, 0, 10080, function (v) { c.resolve_after_min = v; })));
    c5._b.appendChild(field('Then', seg([['comment_transition', 'Comment and move', 'check'], ['comment', 'Comment', 'edit'], ['nothing', 'Nothing', 'close']], c.on_resolve, function (v) { c.on_resolve = v; draw(); }, 'mini')));
    if (c.on_resolve === 'comment_transition') {
      var r5 = el('div', 'hd-row2');
      r5.appendChild(field('Transition', textIn(c.resolve_transition, 'Resolve', function (v) { c.resolve_transition = v; }), 'Its name, the status it goes to, or its number.'));
      r5.appendChild(field('Resolution', textIn(c.resolution, 'Done', function (v) { c.resolution = v; }), 'Empty: as the screen says.'));
      c5._b.appendChild(r5);
    }
    g.appendChild(c5);
    var c6 = card('undo', 'Back again', 'The same problem back soon is the same ticket - commented, and moved back as set.', 'warn');
    c6._b.appendChild(field('Within (h)', numBox(c.reopen_h, 0, 8760, function (v) { c.reopen_h = v; }), '0: always a new ticket.'));
    c6._b.appendChild(field('Transition back', textIn(c.reopen_transition, 'Reopen', function (v) { c.reopen_transition = v; }), 'Empty: only commented.'));
    g.appendChild(c6);
    b.appendChild(g);
  }
  function meter(n, of, words) {
    var m = el('div', 'hd-meter');
    var bar = el('div', 'hd-meter-b');
    var fill = el('span', '');
    var pct = of ? Math.min(100, Math.round(100 * n / of)) : 0;
    fill.style.width = pct + '%';
    fill.className = pct >= 100 ? 'bad' : pct >= 70 ? 'warn' : 'ok';
    bar.appendChild(fill);
    m.appendChild(bar);
    m.appendChild(data('span', 'muted small', (of ? n + ' / ' + of : n) + ' ' + tr(words)));
    return m;
  }
  function hourBox(v, set) {
    var pairs = [];
    for (var i = 0; i < 24; i++) pairs.push([i, (i < 10 ? '0' : '') + i + ':00']);
    var s = selectBox(pairs, v === undefined ? 0 : v);
    noI18n(s);
    s.onchange = function () { set(Number(s.value)); touch(); };
    return s;
  }

  /* ---- Texts ----------------------------------------------------------------------------------- */
  var PH = [
    ['title', 'The problem in one line'], ['said', 'What otp says of it'],
    ['howto', 'What to do - a hint for its kind'],
    ['facts', 'The problem: category, level, node, since, how long, site, version, key'],
    ['details', 'What otp knows of it: what to do first for its kind'],
    ['steps', 'Nothing in otp (empty)'],
    ['link', 'Open in otp: and the address'], ['url', 'The address only'],
    ['category', 'Its category'], ['level', 'Fault or warning'], ['node', 'The node'],
    ['since', 'Since when'], ['duration', 'How long it lasts'],
    ['site', 'This installation'], ['version', 'otp\'s version'], ['key', 'The problem\'s key'],
    ['route', 'The rule that sent it']];
  var PRESETS = [
    ['detailed', 'Detailed', 'everything that helps to put it right', '[otp] {title}',
     '{said}\n\n{howto}\n\n{facts}\n\n{details}\n\n{steps}\n\n{link}'],
    ['short', 'Short', 'the problem and the link', '[otp] {title}', '{said}\n\n{link}'],
    ['agent', 'For the helpdesk', 'what to do first, the facts after', '[otp] {category}: {title}',
     '{howto}\n\n{said}\n\n{details}\n\n{facts}\n\n{steps}\n\n{link}']];
  function tabTexts(b) {
    var c = HD.cfg;
    HD.tpl = HD.tpl || (c.lang === 'en' ? 'en' : (c.lang === 'cs' ? 'cs' : 'cs'));
    var g = grid('texts');
    var left = el('div', 'hd-col');
    /* the language and the form */
    var c0 = card('globe', 'Language and form', 'In which language the tickets are written - or in both, Czech first - and whether Jira shows them formatted.', 'info');
    c0._b.appendChild(field('Language', seg([['', 'The alerts\'', 'bell'], ['cs', 'Čeština', null], ['en', 'English', null], ['both', 'Both', 'globe', 'cs + en']], c.lang || '', function (v) {
      c.lang = v;
      if (v === 'en' || v === 'cs') HD.tpl = v;
      draw();
    }, 'mini')));
    c0._b.querySelectorAll('.hd-segb[data-v="cs"] b, .hd-segb[data-v="en"] b').forEach(function (x) {
      noI18n(x);
      x.textContent = x.parentNode.parentNode.dataset.v === 'cs' ? 'Čeština' : 'English';
    });
    if (c.lang === 'both') {
      c0._b.appendChild(field('The summary of both', seg([['first', 'Czech only'], ['both', 'Czech / English']], c.summary_both || 'first', function (v) { c.summary_both = v; refresh(); }, 'mini'), 'The description has both, Czech first, a line between.'));
    }
    c0._b.appendChild(field('Form', seg([['plain', 'Plain text', 'edit', 'as written'], ['wiki', 'Jira wiki markup', 'list', 'headings, tables, the log as code']], c.format || 'plain', function (v) { c.format = v; refresh(); }, 'mini')));
    left.appendChild(c0);
    /* the templates */
    var c1 = card('edit', 'The words of a ticket', 'Each language has its own words; what is between braces is put in, in the ticket\'s language.', 'violet');
    var lt = el('div', 'hd-ltabs');
    [['cs', 'Čeština'], ['en', 'English']].forEach(function (x) {
      var used = c.lang === 'both' || c.lang === x[0] || (!c.lang);
      var t = el('button', 'hd-ltab' + (HD.tpl === x[0] ? ' on' : '') + (used ? '' : ' unused'));
      t.type = 'button';
      noI18n(t);
      t.textContent = x[1];
      if (!used) t.title = tr('Not used with the language chosen');
      t.onclick = function () { HD.tpl = x[0]; draw(); };
      lt.appendChild(t);
    });
    c1._b.appendChild(lt);
    var sk = HD.tpl === 'cs' ? 'summary_cs' : 'summary', dk = HD.tpl === 'cs' ? 'description_cs' : 'description';
    var cnt = function (box, most, out) { out.textContent = box.value.length + ' / ' + most; out.classList.toggle('over', box.value.length > most); };
    var sum = textIn(c[sk], '[otp] {title}', function (v) { c[sk] = v; cnt(sum, 250, sc); refresh(); });
    sum.id = 'hd-summary';
    var sc = data('span', 'hd-count', '');
    var sw1 = el('div', 'hd-withcount');
    sw1.appendChild(sum);
    sw1.appendChild(sc);
    cnt(sum, 250, sc);
    c1._b.appendChild(field('Summary', sw1));
    var desc = el('textarea', 'hd-ta mono hd-desc');
    desc.id = 'hd-desc';
    desc.rows = 10;
    desc.value = c[dk] || '';
    var dc = data('span', 'hd-count', '');
    desc.oninput = function () { c[dk] = desc.value; cnt(desc, 8000, dc); touch(); refresh(); };
    var sw2 = el('div', 'hd-withcount');
    sw2.appendChild(desc);
    sw2.appendChild(dc);
    cnt(desc, 8000, dc);
    c1._b.appendChild(field('Description', sw2));
    var last = desc;
    sum.addEventListener('focus', function () { last = sum; });
    desc.addEventListener('focus', function () { last = desc; });
    var pre = el('div', 'hd-presets');
    PRESETS.forEach(function (x) {
      var pb = el('button', 'hd-preset');
      pb.type = 'button';
      pb.dataset.preset = x[0];
      pb.appendChild(el('b', '', x[1]));
      pb.appendChild(el('span', '', x[2]));
      pb.onclick = function () { c[sk] = x[3]; c[dk] = x[4]; draw(); };
      pre.appendChild(pb);
    });
    c1._b.appendChild(field('Start from', pre));
    var ph = el('div', 'hd-phs');
    PH.forEach(function (x) {
      var ch = el('button', 'hd-ph');
      ch.type = 'button';
      ch.title = tr(x[1]);
      var code = data('code', '', '{' + x[0] + '}');
      ch.appendChild(code);
      ch.appendChild(el('span', '', x[1]));
      ch.onclick = function () {
        var at = last.selectionStart === undefined ? last.value.length : last.selectionStart;
        last.value = last.value.slice(0, at) + '{' + x[0] + '}' + last.value.slice(last.selectionEnd || at);
        last.dispatchEvent(new Event('input'));
        last.focus();
      };
      ph.appendChild(ch);
    });
    c1._b.appendChild(field('Put in - click one', ph));
    c1._b.appendChild(field('Site tag', textIn(c.site_tag, 'prague', function (v) { c.site_tag = v.trim(); }), 'In the problem\'s label - two installations raising into one Jira never take each other\'s tickets.'));
    left.appendChild(c1);
    /* what goes in */
    var c2 = card('archive', 'What goes with it', 'As much as helps to put it right - never a password, a token or a private key.', 'ok');
    var r1 = el('div', 'hd-row2');
    r1.appendChild(field('What otp knows of it', sw(c.details !== false, function (v) { c.details = v; refresh(); }), '{details}: what to do first for its kind of problem.'));
    r1.appendChild(field('Lines of the last job', numBox(c.steps_lines === undefined ? 40 : c.steps_lines, 0, 500, function (v) { c.steps_lines = v; refresh(); }), 'In the description; the whole job is in the log attached.'));
    c2._b.appendChild(r1);
    var r2 = el('div', 'hd-row2');
    r2.appendChild(field('Attach the whole log', sw(c.attach_log !== false, function (v) { c.attach_log = v; refresh(); }), 'A text file on each new ticket: what it says, what is known, every step of its last jobs - or, for a problem of the nodes, the warnings of the last day.'));
    r2.appendChild(field('With the comments too', sw(c.attach_comments, function (v) { c.attach_comments = v; }), 'A fresh log with each "still there".'));
    c2._b.appendChild(r2);
    var r3 = el('div', 'hd-row2');
    r3.appendChild(field('The debug lines too', sw(c.attach_debug, function (v) { c.attach_debug = v; refresh(); }), 'What was sent and answered, in full - for the one who digs.'));
    r3.appendChild(field('The log at most (kB)', numBox(c.attach_max_kb || 512, 16, 10240, function (v) { c.attach_max_kb = v; })));
    c2._b.appendChild(r3);
    left.appendChild(c2);
    g.appendChild(left);
    /* the preview */
    var c3 = card('eye', 'A ticket as it would be', 'Of a problem there is now, or an example of each kind - as set here, saved or not.', 'violet');
    c3.classList.add('hd-sticky');
    var pick = el('select', 'hd-pickp');
    pick.id = 'hd-sample-key';
    noI18n(pick);
    var pv = el('div', 'hd-ticket');
    var att = el('div', 'hd-att');
    var mode = HD.pvMode || 'shown';
    var ms = seg([['shown', 'As Jira shows it', 'eye'], ['raw', 'As sent', 'edit']], mode, function (v) { HD.pvMode = v; paint(); }, 'mini');
    var head = el('div', 'hd-pvbar');
    head.appendChild(pick);
    head.appendChild(ms);
    c3._b.appendChild(head);
    c3._b.appendChild(pv);
    c3._b.appendChild(att);
    var got = null;
    var paint = function () {
      if (!got) return;
      var t = got.ticket || {};
      clear(pv);
      var hd = el('div', 'hd-ticket-h');
      hd.appendChild(ic('list', 16));
      hd.appendChild(data('span', 'hd-ticket-k', t.how === 'issue' ? (t.project || '?') + '-123' : 'HD-123'));
      if (t.priority) hd.appendChild(pill(t.priority, /High/.test(t.priority) ? 'bad' : 'warn', 'up', true));
      pv.appendChild(hd);
      pv.appendChild(data('h4', 'hd-ticket-t', t.summary || ''));
      var lbs = el('div', 'hd-chips');
      (t.labels || []).forEach(function (l) { lbs.appendChild(pill(l, 'dim', null, true)); });
      pv.appendChild(lbs);
      if ((HD.pvMode || 'shown') === 'shown') pv.appendChild(rendered(t.description || '', HD.cfg.format === 'wiki'));
      else pv.appendChild(data('pre', 'hd-ticket-d', t.description || ''));
      var where = el('div', 'muted small');
      where.textContent = (t.how === 'issue' ? tr('Issue of project {0}, type {1}').replace('{0}', t.project || '?').replace('{1}', t.issue_type || '?') :
        tr('Request in service desk {0}, request type {1}').replace('{0}', t.sd || '?').replace('{1}', t.rt || '?')) + (t.route ? ' · ' + tr('rule: {0}').replace('{0}', t.route) : '');
      pv.appendChild(where);
      clear(att);
      var a = got.attachment || {};
      if (a.on) {
        var box = el('details', 'hd-attbox');
        var sm = el('summary', '');
        sm.appendChild(ic('archive', 15));
        sm.appendChild(data('b', '', a.name));
        sm.appendChild(data('span', 'muted small', Math.max(1, Math.round(a.size / 1024)) + ' kB'));
        sm.appendChild(el('span', 'hd-att-l', 'attached'));
        box.appendChild(sm);
        box.appendChild(data('pre', 'hd-att-t', a.text));
        att.appendChild(box);
      }
    };
    var go = function () {
      hdApi('sample', {settings: c, key: HD.sampleKey || ''}).then(function (x) {
        got = x;
        HD.sampleKey = x.key;
        clear(pick);
        (x.choices || []).forEach(function (ch) {
          var o = el('option', '');
          o.value = ch.key;
          o.textContent = (ch.real ? '● ' : '○ ') + ch.title;
          pick.appendChild(o);
        });
        pick.value = x.key;
        paint();
      }).catch(function (e) { clear(pv); pv.appendChild(data('p', 'bad', (e && e.message) || String(e))); });
    };
    pick.onchange = function () { HD.sampleKey = pick.value; go(); };
    var timer = null;
    refresh = function () { touch(); clearTimeout(timer); timer = setTimeout(go, 600); };
    c3._b.appendChild(el('p', 'muted small', '● a problem there is now · ○ an example'));
    go();
    g.appendChild(c3);
    b.appendChild(g);
  }
  var refresh = function () {};
  /* Jira wiki markup as Jira shows it, the parts otp writes: h4. headings, ||tables||,
     {noformat}, ----, links. */
  function rendered(text, wiki) {
    var box = el('div', 'hd-ticket-r');
    var lines = String(text || '').split('\n');
    var i = 0, para = [];
    var flush = function () {
      if (!para.length) return;
      var p = el('p', '');
      para.forEach(function (l, k) {
        if (k) p.appendChild(document.createElement('br'));
        linkify(p, l);
      });
      box.appendChild(p);
      para = [];
    };
    while (i < lines.length) {
      var l = lines[i];
      if (wiki && /^\{noformat\}\s*$/.test(l)) {
        flush();
        var code = [];
        i++;
        while (i < lines.length && !/^\{noformat\}\s*$/.test(lines[i])) { code.push(lines[i]); i++; }
        box.appendChild(data('pre', 'hd-r-code', code.join('\n')));
        i++;
        continue;
      }
      if (wiki && /^h[1-6]\.\s/.test(l)) { flush(); box.appendChild(data('h5', 'hd-r-h', l.replace(/^h[1-6]\.\s*/, ''))); i++; continue; }
      if (/^----\s*$/.test(l)) { flush(); box.appendChild(el('hr', 'hd-r-hr')); i++; continue; }
      if (wiki && /^\|\|/.test(l)) {
        flush();
        var tb = el('table', 'hd-r-t');
        while (i < lines.length && /^\|\|/.test(lines[i])) {
          var m = lines[i].replace(/^\|\|/, '').replace(/\|\s*$/, '');
          var at = m.indexOf('|');
          var tr_ = el('tr', '');
          tr_.appendChild(data('th', '', at >= 0 ? m.slice(0, at) : m));
          var td = el('td', '');
          noI18n(td);
          linkify(td, at >= 0 ? m.slice(at + 1) : '');
          tr_.appendChild(td);
          tb.appendChild(tr_);
          i++;
        }
        box.appendChild(tb);
        continue;
      }
      if (!wiki && /^[^\s].{0,30}:$/.test(l) && i + 1 < lines.length && lines[i + 1].trim()) { flush(); box.appendChild(data('h5', 'hd-r-h', l.replace(/:$/, ''))); i++; continue; }
      if (!l.trim()) { flush(); i++; continue; }
      para.push(l);
      i++;
    }
    flush();
    noI18n(box);
    return box;
  }
  function linkify(node, text) {
    String(text).split(/(https?:\/\/\S+)/).forEach(function (bit) {
      if (/^https?:\/\//.test(bit)) {
        var a = el('a', '');
        a.href = bit;
        a.target = '_blank';
        a.rel = 'noopener';
        a.textContent = bit;
        node.appendChild(a);
      } else if (bit) node.appendChild(document.createTextNode(bit));
    });
  }

  /* ---- Log ------------------------------------------------------------------------------------- */
  function tabLog(b) {
    var c1 = card('log', 'What it did', 'The last actions - raised, commented, closed, found, errors and, in the trial, what it would do.', 'info');
    var rows = (HD.d.log || []);
    if (!rows.length) c1._b.appendChild(el('p', 'muted', 'Nothing yet.'));
    var t = el('div', 'hd-log');
    rows.forEach(function (r) {
      var a = ACTION[r.action] || ['dim', r.action];
      var row = el('div', 'hd-logr');
      row.appendChild(data('span', 'hd-log-t mono', when(r.ts)));
      row.appendChild(pill(a[1], a[0]));
      var k = el(r.url ? 'a' : 'span', 'hd-log-k mono');
      if (r.url) { k.href = r.url; k.target = '_blank'; k.rel = 'noopener'; }
      noI18n(k);
      k.textContent = r.ticket || '';
      row.appendChild(k);
      var w = el('div', 'hd-log-w');
      w.appendChild(data('span', '', r.words));
      if (r.key) w.appendChild(data('code', 'muted small', r.key));
      row.appendChild(w);
      t.appendChild(row);
    });
    c1._b.appendChild(t);
    b.appendChild(c1);
  }

  /* ---- Save (from the save bar) --------------------------------------------------------------- */
  function saveNow() {
    var bad = document.querySelector('.hd-extra.bad');
    if (bad || HD.extraBad) { toast('Other fields (JSON): not valid JSON - put it right first', 'bad'); if (bad) bad.focus(); return Promise.resolve(false); }
    var out = clone(HD.cfg);
    delete out.token_set;
    delete out.ca_set;
    return hdApi('save', {settings: out}).then(function (x) {
      HD.cfg = clone(x.config);
      HD.extraBad = false;
      HD.saved = JSON.stringify(HD.cfg);
      toast('saved', 'good');
      setTimeout(drawPane, 0);
      return true;
    }).catch(function (e) { oops(e); return false; });
  }

  window.OTP_HELPDESK = {draw: drawPane};
  if (typeof PANE === 'string' && PANE === 'helpdesk' && typeof TAB === 'string' && TAB === 'settings') drawPane();
})();
