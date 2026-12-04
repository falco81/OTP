
/* ==== What each role may see and do (1.0.345) ===========================================
   A token administrator and a read-only account narrowed switch by switch on Settings -
   Roles. The daemon refuses what is switched off whatever the page does; the page only
   hides a tab or greys a button out, saying why. */
function MAY(k) {
  if (ADMIN) return true;
  var m = ME && ME.may;
  return !m || m[k] !== false;
}
/* Whether a token administrator looks after this name's tokens - by what is after
   the @, subdomains with it; the daemon asks the same (rbac_scope_ok). */
function rbacScopeOk(name) {
  if (ADMIN) return true;
  var doms = (ME && ME.scope) || [];
  if (!doms.length) return true;
  var n = String(name || '').toLowerCase(), at = n.lastIndexOf('@');
  if (at < 0) return false;
  var dom = n.slice(at + 1);
  return doms.some(function (d) { return dom === d || dom.slice(-(d.length + 1)) === '.' + d; });
}
function rbacGate(btn, k, words, name) {
  if (!btn) return btn;
  if (!MAY(k)) {
    btn.disabled = true;
    btn.classList.add('rbac-no');
    btn.title = 'Your role may not ' + (words || 'do this') + ' - a full administrator sets what it may on Settings - Roles.';
  } else if (name && k.indexOf('tok.') === 0 && !rbacScopeOk(name)) {
    btn.disabled = true;
    btn.classList.add('rbac-no');
    btn.title = 'Your role looks after the tokens of ' + ME.scope.map(function (d) { return '@' + d; }).join(', ')
      + ' only - a full administrator sets it on Settings - Roles.';
  }
  /* Locked, the reason stays what it says: a button's own words put on after
     (what it would do) are not what somebody pointing at a grey button asks. */
  if (btn.classList.contains('rbac-no') && !btn._rbacKept) {
    btn._rbacKept = true;
    try {
      Object.defineProperty(btn, 'title', {configurable: true,
        get: function () { return this.getAttribute('title') || ''; }, set: function () { }});
    } catch (e) { /* as it was */ }
  }
  return btn;
}
function rbacFirstTab() {
  var b = document.querySelector('.tabs button[data-tab]:not([hidden])');
  return b ? b.getAttribute('data-tab') : 'tokens';
}

/* The words, the icon and the group of each switch. */
var RBAC_INFO = {
  'see.overview': ['Overview', 'The first page: the numbers, the charts, what happened today.', 'chart'],
  'see.requests': ['Log', 'Every sign-in and code checked - its answer, where it came from.', 'list'],
  'see.enrolment': ['Enrolment', 'Who enrolled a token on the enrolment pages, step by step.', 'people'],
  'see.events': ['Events', 'What was changed here, by whom and when.', 'history'],
  'see.settings': ['Settings', 'Every setting, to look at - only a full administrator changes them.', 'gear'],
  'see.mailq': ['Outgoing mail', 'Every mail sent and what became of it.', 'mail'],
  'see.test': ['Test', 'A sign-in tried over RADIUS, as the VPN would ask.', 'play'],
  'see.whois': ['A person in the directory', 'What the directory says of a token\'s owner - the account, its groups.', 'person'],
  'tok.create': ['Make tokens', 'A new token and its QR code; a replacement for one still waiting.', 'add'],
  'tok.switch': ['Switch off and on', 'A token that refuses every code until switched on again.', 'power'],
  'tok.unlock': ['Let try again', 'Wrong codes in a row forgotten, a pause ended.', 'undo'],
  'tok.edit': ['Edit', 'The note, the clock drift, the language, where the codes go.', 'edit'],
  'tok.delete': ['Take away', 'Into the trash - a token still waiting for its first code.', 'trash'],
  'tok.trash': ['Put back from the trash', 'A token taken away, back as it was.', 'refresh'],
  'tok.test': ['Try a code', 'Whether a code from somebody\'s phone is right - nothing used up.', 'check'],
  'tok.bulk': ['Many at once', 'Tokens chosen in the list, one thing done to all of them.', 'list'],
  'tok.dir': ['Ask the directory', 'The owners\' names and accounts looked up again.', 'search'],
  'tok.import': ['Bring tokens over', 'The tokens of a totpcgi server read in.', 'upload'],
  'tok.export': ['Export', 'The tokens as a file.', 'download'],
  'tok.mailq': ['Send mail again', 'A mail waiting or failed sent again, or thrown away.', 'mail']
};
var RBAC_ROLE = {
  tokenadmin: ['Token administrators', 'The help desk: look after people\'s tokens.', 'token', 'warn'],
  readonly: ['Read only', 'Look, change nothing.', 'eye', 'dim']
};
var RBAC_TABS = [['overview', 'Overview', 'see.overview'], ['tokens', 'Tokens', ''], ['requests', 'Log', 'see.requests'],
  ['test', 'Test', 'see.test'], ['enrolment', 'Enrolment', 'see.enrolment'], ['events', 'Events', 'see.events'],
  ['settings', 'Settings', 'see.settings']];
var RBAC = {d: null, role: 'tokenadmin', want: null, scope: null, realms: null};

function rbacLoad() {
  var host = $('rbac-host');
  if (!host) return;
  if (!RBAC.d) { clear(host); host.appendChild(el('div', 'muted', 'Loading…')); }
  api('rbac').then(function (d) {
    RBAC.d = d;
    RBAC.want = JSON.parse(JSON.stringify(d.roles));
    RBAC.scope = (d.scope.tokenadmin || []).slice();
    rbacDraw();
  }).catch(oops);
  if (ADMIN && !RBAC.realms) {
    api('realms').then(function (r) {
      var doms = [];
      (r.realms || r.rows || []).forEach(function (x) {
        [x.name].concat(x.suffixes || x.aliases || []).forEach(function (s) {
          s = String(s || '').toLowerCase().replace(/^@/, '');
          if (s && s.indexOf('.') > 0 && doms.indexOf(s) < 0) doms.push(s);
        });
      });
      RBAC.realms = doms;
      if (RBAC.d) rbacDraw();
    }).catch(function () { RBAC.realms = []; });
  }
}

function rbacKeys(role) {
  return (RBAC.d ? RBAC.d.perms : []).filter(function (p) { return p.roles.indexOf(role) >= 0; });
}
function rbacOnCount(role, src) {
  var w = (src || RBAC.want)[role] || {};
  return Object.keys(w).filter(function (k) { return w[k]; }).length;
}
function rbacDirty() {
  if (!RBAC.d) return false;
  var a = JSON.stringify(RBAC.d.roles), b = JSON.stringify(RBAC.want);
  return a !== b || JSON.stringify(RBAC.d.scope.tokenadmin || []) !== JSON.stringify(RBAC.scope);
}
function rbacPresetOf(role) {
  var w = RBAC.want[role] || {};
  var hit = '';
  (RBAC.d.presets[role] || []).forEach(function (p) {
    var same = Object.keys(w).every(function (k) { return !!w[k] === (p.keys.indexOf(k) >= 0); });
    if (same && !hit) hit = p.id;
  });
  return hit;
}

function rbacDraw() {
  var host = $('rbac-host');
  if (!host || !RBAC.d) return;
  var d = RBAC.d, may = !!d.may_change;
  var keepY = window.scrollY;
  clear(host);
  var wrap = el('div', 'rbac-pane');
  host.appendChild(wrap);

  /* Who is never narrowed. */
  var full = el('div', 'rbac-full');
  full.innerHTML = iconMarkup('shield', 20);
  var fw = el('div', '');
  fw.appendChild(el('b', '', 'A full administrator may everything - always.'));
  fw.appendChild(el('span', '', 'Nobody can be locked out of these pages here. Everything else is switched off for a role only here, and the server refuses it whatever a page asks.'));
  full.appendChild(fw);
  var fn = el('span', 'rbac-full-n');
  fn.appendChild(noI18n(el('b', '', num((d.accounts || {}).fulladmin || 0))));
  fn.appendChild(el('span', '', 'full administrators'));
  full.appendChild(fn);
  wrap.appendChild(full);

  /* The two roles, side by side: chosen to be set. */
  var roles = el('div', 'rbac-roles');
  ['tokenadmin', 'readonly'].forEach(function (role) {
    var info = RBAC_ROLE[role];
    var c = el('button', 'rbac-role tone-' + info[3] + (RBAC.role === role ? ' on' : ''));
    c.type = 'button';
    c.setAttribute('aria-pressed', RBAC.role === role ? 'true' : 'false');
    var ic = el('span', 'rbac-role-ic');
    ic.innerHTML = iconMarkup(info[2], 22);
    c.appendChild(ic);
    var t = el('span', 'rbac-role-t');
    t.appendChild(el('b', '', info[0]));
    t.appendChild(el('span', 'rbac-role-s', info[1]));
    var meta = el('span', 'rbac-role-m');
    var n = (d.accounts || {})[role] || 0;
    var acc = el('span', 'rbac-pill');
    acc.innerHTML = iconMarkup('person', 13);
    acc.appendChild(noI18n(el('b', '', num(n))));
    acc.appendChild(el('span', '', n === 1 ? 'account' : 'accounts'));
    meta.appendChild(acc);
    if (d.groups && d.groups[role]) {
      var g = el('span', 'rbac-pill');
      g.innerHTML = iconMarkup('people', 13);
      g.appendChild(noI18n(el('span', 'mono', d.groups[role])));
      g.title = 'The directory group that gives this role';
      meta.appendChild(g);
    }
    t.appendChild(meta);
    c.appendChild(t);
    var on = rbacOnCount(role), all = rbacKeys(role).length;
    var ring = el('span', 'rbac-ring');
    ring.style.setProperty('--p', all ? Math.round(on * 100 / all) : 0);
    var rn = el('span', 'rbac-ring-n');
    rn.appendChild(noI18n(el('b', '', num(on))));
    rn.appendChild(noI18n(el('small', '', '/' + num(all))));
    ring.appendChild(rn);
    c.appendChild(ring);
    c.onclick = function () { RBAC.role = role; rbacDraw(); };
    roles.appendChild(c);
  });
  wrap.appendChild(roles);

  var role = RBAC.role;
  var w = RBAC.want[role];

  /* Ready-made sets. */
  var pc = el('div', 'card full rbac-card');
  var ph = el('div', 'rbac-h');
  ph.appendChild(el('h3', '', 'Ready-made'));
  ph.appendChild(el('span', 'muted small', 'One click sets every switch below - then change any of them.'));
  pc.appendChild(ph);
  var pres = el('div', 'rbac-presets');
  var cur = rbacPresetOf(role);
  (d.presets[role] || []).forEach(function (p) {
    var b = el('button', 'rbac-preset' + (cur === p.id ? ' on' : ''));
    b.type = 'button';
    b.disabled = !may;
    var top = el('span', 'rbac-pre-t');
    top.appendChild(el('b', '', p.words));
    if (cur === p.id) { var ck = el('span', 'rbac-pre-ck'); ck.innerHTML = iconMarkup('check', 14); top.appendChild(ck); }
    b.appendChild(top);
    b.appendChild(el('span', 'rbac-pre-s', p.says));
    var dots = el('span', 'rbac-pre-dots');
    rbacKeys(role).forEach(function (k) {
      var dt = el('i', p.keys.indexOf(k.key) >= 0 ? 'on' : '');
      dt.title = (RBAC_INFO[k.key] || [k.words])[0];
      dots.appendChild(dt);
    });
    b.appendChild(dots);
    b.onclick = function () {
      rbacKeys(role).forEach(function (k) { RBAC.want[role][k.key] = p.keys.indexOf(k.key) >= 0; });
      rbacDraw();
    };
    pres.appendChild(b);
  });
  if (!cur) {
    var cu = el('div', 'rbac-preset custom on');
    var ct = el('span', 'rbac-pre-t');
    ct.appendChild(el('b', '', 'Your own'));
    cu.appendChild(ct);
    cu.appendChild(el('span', 'rbac-pre-s', 'Switched one by one - none of the ready-made.'));
    pres.appendChild(cu);
  }
  pc.appendChild(pres);
  wrap.appendChild(pc);

  /* The switches: what they see, what they do. */
  var cols = el('div', 'rbac-cols');
  [['see', 'What they see', 'The tabs and the lists. A tab switched off is not shown, and the server does not answer what is on it.', 'eye'],
   ['do', 'What they do with tokens', 'Switched off, the button is greyed out and says why; the server refuses it too.', 'token']].forEach(function (grp) {
    var keys = rbacKeys(role).filter(function (k) { return k.kind === grp[0]; });
    if (!keys.length) return;
    var card = el('div', 'card rbac-card rbac-grp');
    var h = el('div', 'rbac-h');
    var hi = el('span', 'rbac-h-ic');
    hi.innerHTML = iconMarkup(grp[3], 18);
    h.appendChild(hi);
    var ht = el('div', 'rbac-h-t');
    ht.appendChild(el('h3', '', grp[1]));
    ht.appendChild(el('span', 'muted small', grp[2]));
    h.appendChild(ht);
    var on = keys.filter(function (k) { return w[k.key]; }).length;
    var cnt = el('span', 'rbac-cnt');
    cnt.appendChild(noI18n(el('b', '', num(on))));
    cnt.appendChild(noI18n(el('span', '', '/' + num(keys.length))));
    h.appendChild(cnt);
    card.appendChild(h);
    if (may) {
      var qa = el('div', 'rbac-qa');
      var allB = el('button', 'rbac-link', 'All on');
      allB.type = 'button';
      allB.onclick = function () { keys.forEach(function (k) { w[k.key] = true; }); rbacDraw(); };
      var noneB = el('button', 'rbac-link', 'All off');
      noneB.type = 'button';
      noneB.onclick = function () { keys.forEach(function (k) { w[k.key] = false; }); rbacDraw(); };
      qa.appendChild(allB);
      qa.appendChild(noneB);
      card.appendChild(qa);
    }
    var list = el('div', 'rbac-list');
    keys.forEach(function (k) {
      var info = RBAC_INFO[k.key] || [k.words, '', 'info'];
      var was = (RBAC.d.roles[role] || {})[k.key];
      var row = el('label', 'rbac-row' + (w[k.key] ? ' on' : '') + (was !== w[k.key] ? ' changed' : ''));
      var ic = el('span', 'rbac-ic');
      ic.innerHTML = iconMarkup(info[2], 17);
      row.appendChild(ic);
      var tx = el('span', 'rbac-tx');
      var tt = el('b', '', info[0]);
      tt.id = 'rbac-w-' + k.key.replace('.', '-');
      tx.appendChild(tt);
      tx.appendChild(el('span', '', info[1]));
      row.appendChild(tx);
      if (was !== w[k.key]) row.appendChild(el('span', 'rbac-chg', w[k.key] ? 'on now' : 'off now'));
      var sw = switchBox(w[k.key]);
      sw._input.disabled = !may;
      swNamedBy(sw, tt);
      sw._input.onchange = function () { w[k.key] = sw._input.checked; rbacDraw(); };
      row.appendChild(sw);
      list.appendChild(row);
    });
    card.appendChild(list);
    cols.appendChild(card);
  });
  wrap.appendChild(cols);

  /* The domains a token administrator looks after. */
  if (role === 'tokenadmin') {
    var sc = el('div', 'card full rbac-card rbac-scope');
    var sh = el('div', 'rbac-h');
    var si = el('span', 'rbac-h-ic');
    si.innerHTML = iconMarkup('globe', 18);
    sh.appendChild(si);
    var st = el('div', 'rbac-h-t');
    st.appendChild(el('h3', '', 'Whose tokens'));
    st.appendChild(el('span', 'muted small', 'The tokens a token administrator may change - by what is after the @. They still see the others in the list.'));
    sh.appendChild(st);
    sc.appendChild(sh);
    var seg = el('div', 'rbac-seg');
    [['all', 'Everybody\'s'], ['some', 'Only these domains']].forEach(function (o) {
      var b = el('button', 'rbac-seg-b' + ((o[0] === 'all') === !RBAC.scope.length ? ' on' : ''), o[1]);
      b.type = 'button';
      b.disabled = !may;
      b.onclick = function () {
        if (o[0] === 'all') RBAC.scope = [];
        else if (!RBAC.scope.length) {
          var first = (RBAC.realms || [])[0];
          if (first) RBAC.scope = [first];
          else { RBAC.scopeOpen = true; }
        }
        rbacDraw();
      };
      seg.appendChild(b);
    });
    sc.appendChild(seg);
    if (RBAC.scope.length || RBAC.scopeOpen) {
      var chips = el('div', 'rbac-chips');
      RBAC.scope.forEach(function (dm) {
        var ch = el('span', 'rbac-chip on');
        ch.appendChild(noI18n(el('span', 'mono', '@' + dm)));
        if (may) {
          var x = el('button', 'rbac-chip-x');
          x.type = 'button';
          x.innerHTML = iconMarkup('close', 12);
          x.setAttribute('aria-label', 'Take away');
          x.onclick = function () { RBAC.scope = RBAC.scope.filter(function (z) { return z !== dm; }); rbacDraw(); };
          ch.appendChild(x);
        }
        chips.appendChild(ch);
      });
      (RBAC.realms || []).forEach(function (dm) {
        if (RBAC.scope.indexOf(dm) >= 0 || !may) return;
        var ch = el('button', 'rbac-chip');
        ch.type = 'button';
        ch.innerHTML = iconMarkup('add', 12);
        ch.appendChild(noI18n(el('span', 'mono', '@' + dm)));
        ch.title = 'A realm here';
        ch.onclick = function () { RBAC.scope.push(dm); rbacDraw(); };
        chips.appendChild(ch);
      });
      if (may) {
        var inp = el('input', 'rbac-chip-in');
        inp.type = 'text';
        inp.placeholder = 'another domain…';
        inp.setAttribute('aria-label', 'another domain');
        inp.onkeydown = function (e) {
          if (e.key !== 'Enter' && e.key !== ',') return;
          e.preventDefault();
          var v = inp.value.trim().toLowerCase().replace(/^@/, '');
          if (!/^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$/.test(v)) { toast('not a domain: ' + v, 'bad'); return; }
          if (RBAC.scope.indexOf(v) < 0) RBAC.scope.push(v);
          RBAC.scopeOpen = false;
          rbacDraw();
          var again = document.querySelector('.rbac-chip-in');
          if (again) again.focus();
        };
        chips.appendChild(inp);
      }
      sc.appendChild(chips);
      sc.appendChild(el('p', 'note small', 'A domain counts with its subdomains (ad.firm.cz falls under firm.cz). A name with no @ is nobody\'s here - a full administrator\'s to change.'));
    }
    wrap.appendChild(sc);
  }

  /* As they will see the pages. */
  var pv = el('div', 'card full rbac-card rbac-preview');
  var pvh = el('div', 'rbac-h');
  var pvi = el('span', 'rbac-h-ic');
  pvi.innerHTML = iconMarkup('eye', 18);
  pvh.appendChild(pvi);
  var pvt = el('div', 'rbac-h-t');
  pvt.appendChild(el('h3', '', 'As they will see the pages'));
  pvt.appendChild(el('span', 'muted small', 'The tabs, and the buttons on a token.'));
  pvh.appendChild(pvt);
  pv.appendChild(pvh);
  var bar = el('div', 'rbac-tabs');
  RBAC_TABS.forEach(function (t) {
    var applies = !t[2] || rbacKeys(role).some(function (k) { return k.key === t[2]; });
    var show = !t[2] || (applies && w[t[2]]);
    if (t[0] === 'test' && role === 'readonly') show = false;
    var b = el('span', 'rbac-tab' + (show ? '' : ' off'), t[1]);
    bar.appendChild(b);
  });
  pv.appendChild(bar);
  var btns = el('div', 'rbac-btns');
  [['Make a token', 'add', 'tok.create'], ['Switch off', 'power', 'tok.switch'], ['Let try again', 'undo', 'tok.unlock'],
   ['Edit…', 'edit', 'tok.edit'], ['Try', 'check', 'tok.test'], ['Many at once', 'list', 'tok.bulk'], ['Take away…', 'trash', 'tok.delete']].forEach(function (x) {
    var ok = role === 'tokenadmin' && w[x[2]];
    var b = el('span', 'rbac-fake' + (ok ? '' : ' off'));
    b.innerHTML = iconMarkup(ok ? x[1] : 'lock', 14);
    b.appendChild(el('span', '', x[0]));
    btns.appendChild(b);
  });
  pv.appendChild(btns);
  wrap.appendChild(pv);

  /* Saved by, and the buttons. */
  var foot = el('div', 'rbac-foot');
  var said = el('div', 'rbac-said muted small');
  if (d.at) {
    said.appendChild(el('span', '', 'Last changed'));
    said.appendChild(noI18n(el('b', '', ' ' + dayWords(new Date(d.at * 1000)) + ' ' + clockWords(new Date(d.at * 1000)) + ' · ' + (d.by || '?'))));
  } else said.appendChild(el('span', '', 'Never changed - everything as before.'));
  foot.appendChild(said);
  if (may) {
    var dirty = rbacDirty();
    var undo = cmdButton('Undo', 'undo', '');
    undo.disabled = !dirty;
    undo.onclick = function () { RBAC.want = JSON.parse(JSON.stringify(RBAC.d.roles)); RBAC.scope = (RBAC.d.scope.tokenadmin || []).slice(); rbacDraw(); };
    var reset = cmdButton('Everything as before', 'refresh', 'rbac-reset');
    reset.setAttribute('aria-label', 'Everything as before');
    reset.onclick = function () {
      confirmThen('Everything as before', 'Every switch of both roles on again and every domain - as an installation that never set these.', 'Set as before', function () {
        api('rbac', {action: 'reset'}).then(function (r) { rbacDone(r); }).catch(oops);
      });
    };
    var save = cmdButton('Save', 'save', 'primary');
    save.disabled = !dirty;
    save.onclick = rbacSave;
    foot.appendChild(reset);
    foot.appendChild(undo);
    foot.appendChild(save);
  } else {
    foot.appendChild(el('span', 'tag dim', 'only a full administrator changes these'));
  }
  wrap.appendChild(foot);
  if (Math.abs(window.scrollY - keepY) > 2) window.scrollTo(0, keepY);
}

function rbacSave() {
  var lines = [];
  ['tokenadmin', 'readonly'].forEach(function (role) {
    var a = RBAC.d.roles[role] || {}, b = RBAC.want[role] || {};
    Object.keys(b).forEach(function (k) {
      if (!!a[k] === !!b[k]) return;
      lines.push([role, k, b[k]]);
    });
  });
  var scopeChanged = JSON.stringify(RBAC.d.scope.tokenadmin || []) !== JSON.stringify(RBAC.scope);
  modal('Save what the roles may', function (body) {
    body.appendChild(el('p', 'note', 'In force at once - on both nodes within a few seconds - for every account of the role, signed in or not. Written down as an event.'));
    var list = el('div', 'rbac-diff');
    lines.forEach(function (x) {
      var r = el('div', 'rbac-d ' + (x[2] ? 'plus' : 'minus'));
      var m = el('span', 'rbac-d-m');
      m.innerHTML = iconMarkup(x[2] ? 'check' : 'ban', 14);
      r.appendChild(m);
      r.appendChild(el('span', 'rbac-d-role', RBAC_ROLE[x[0]][0]));
      r.appendChild(el('b', '', (RBAC_INFO[x[1]] || [x[1]])[0]));
      r.appendChild(el('span', 'rbac-d-w', x[2] ? 'allowed' : 'not allowed'));
      list.appendChild(r);
    });
    if (scopeChanged) {
      var r = el('div', 'rbac-d scope');
      var m = el('span', 'rbac-d-m');
      m.innerHTML = iconMarkup('globe', 14);
      r.appendChild(m);
      r.appendChild(el('span', 'rbac-d-role', RBAC_ROLE.tokenadmin[0]));
      r.appendChild(el('b', '', 'Whose tokens'));
      r.appendChild(noI18n(el('span', 'rbac-d-w mono', RBAC.scope.length ? RBAC.scope.map(function (z) { return '@' + z; }).join(', ') : '*')));
      list.appendChild(r);
    }
    body.appendChild(list);
  }, [{words: 'Cancel', close: true},
      {words: 'Save', cls: 'primary', icon: 'save', once: true, go: function () {
        api('rbac', {action: 'save', roles: RBAC.want, scope: {tokenadmin: RBAC.scope}}).then(function (r) { closeModal(); rbacDone(r); }).catch(oops);
      }}], true);
}

function rbacDone(r) {
  RBAC.d = r;
  RBAC.want = JSON.parse(JSON.stringify(r.roles));
  RBAC.scope = (r.scope.tokenadmin || []).slice();
  RBAC.scopeOpen = false;
  toast(r.message || 'saved', 'good');
  rbacDraw();
}
