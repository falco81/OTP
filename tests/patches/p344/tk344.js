
/* ==========================================================================
   Tokens, many at once (1.0.344): chosen with a box on each row (Shift: all
   between), every one a filter finds, the right button on a row, ready-made
   filters, the state of each owner's account in the directory, and the
   trash a token taken away waits in. Everything done to many is asked
   twice; taking away asks for the number to be typed.
   ========================================================================== */
/* TK_PICK, TK_SEL, TK_ROWS, TK_TOTAL, TK_LAST, TK_INFO: at the top, beside PAGE - the list is drawn before this. */
var TK_PICKS = [
  {k: '', words: 'All', icon: 'list'},
  {k: 'never', words: 'Never used', icon: 'clock', sev: 'dim'},
  {k: 'idle90', words: 'Not used in 90 days', icon: 'history', sev: 'dim'},
  {k: 'wrong', words: 'Wrong codes', icon: 'ban', sev: 'warn'},
  {k: 'locked', words: 'Paused now', icon: 'lock', sev: 'crit'},
  {k: 'staged', words: 'A new key waits', icon: 'refresh', sev: 'info'},
  {k: 'fewcodes', words: 'Few recovery codes', icon: 'key', sev: 'warn'},
  {k: 'noname', words: 'No owner\'s name', icon: 'person', sev: 'dim'}
];
var TK_DIRPICKS = [
  {k: 'dir_any', words: 'Anything wrong', icon: 'flag', sev: 'crit'},
  {k: 'dir_missing', words: 'Gone from the directory', icon: 'forget', sev: 'crit'},
  {k: 'dir_disabled', words: 'Account switched off', icon: 'power', sev: 'crit'},
  {k: 'dir_locked', words: 'Locked out', icon: 'lock', sev: 'warn'},
  {k: 'dir_pw_expired', words: 'Password expired', icon: 'key', sev: 'warn'},
  {k: 'dir_expired', words: 'Account expired', icon: 'clock', sev: 'crit'},
  {k: 'dir_ok', words: 'All well', icon: 'check', sev: 'ok'},
  {k: 'dir_none', words: 'Not looked at', icon: 'search', sev: 'dim'}
];
var TK_FLAG = {
  missing: ['gone from the directory', 'crit', 'forget'],
  disabled: ['account switched off', 'crit', 'power'],
  locked: ['locked out in the directory', 'warn', 'lock'],
  pw_expired: ['password expired', 'warn', 'key'],
  expired: ['account expired', 'crit', 'clock']
};

/** The flags of an owner's account, as tags. */
function tkDirTags(host, dir, big) {
  if (!dir || !dir.f || !dir.f.length) return;
  dir.f.forEach(function (f) {
    var w = TK_FLAG[f];
    if (!w) return;
    var t = el('span', 'tag tk-flag ' + w[1] + (big ? ' big' : ''));
    t.innerHTML = iconMarkup(w[2], 12);
    t.appendChild(el('span', '', w[0]));
    t.title = 'As the directory said ' + ago(dir.at) + (dir.since ? ' - so since ' + stamp(dir.since) : '');
    host.appendChild(t);
  });
}

function tkQuery() {
  return 'q=' + encodeURIComponent($('tk-q').value) + '&state=' + $('tk-state').value
    + '&kind=' + (($('tk-kind') || {}).value || '') + '&pick=' + encodeURIComponent(TK_PICK);
}

/* ---- the box on each row ------------------------------------------------ */
function tkCheck(r) {
  var cb = el('input', 'tk-cb');
  cb.type = 'checkbox';
  cb.checked = !!TK_SEL[r.name];
  cb.title = 'Choose it - to do one thing to many at once (Shift: every row between)';
  cb.setAttribute('aria-label', 'Choose ' + r.name);
  cb.addEventListener('click', function (ev) {
    ev.stopPropagation();
    tkToggle(r, cb.checked, ev.shiftKey);
  });
  return cb;
}

function tkToggle(r, on, range) {
  var names = TK_ROWS.map(function (x) { return x.name; });
  var a = names.indexOf(TK_LAST), b = names.indexOf(r.name);
  if (range && a >= 0 && b >= 0) {
    var lo = Math.min(a, b), hi = Math.max(a, b);
    for (var i = lo; i <= hi; i++) tkMark(TK_ROWS[i], on);
  } else {
    tkMark(r, on);
  }
  TK_LAST = r.name;
  tkRefreshMarks();
}

function tkMark(r, on) {
  if (on) TK_SEL[r.name] = {state: r.state, kind: r.kind || 'totp', display: r.display || ''};
  else delete TK_SEL[r.name];
}

function tkRefreshMarks() {
  var host = $('tk-table');
  if (host) {
    Array.prototype.forEach.call(host.querySelectorAll('tbody tr'), function (tr) {
      if (!tr._tk) return;
      var on = !!TK_SEL[tr._tk.name];
      tr.classList.toggle('tk-on', on);
      var cb = tr.querySelector('input.tk-cb');
      if (cb) cb.checked = on;
    });
    var all = host.querySelector('input.tk-cb-all');
    if (all) {
      var n = TK_ROWS.filter(function (x) { return TK_SEL[x.name]; }).length;
      all.checked = TK_ROWS.length > 0 && n === TK_ROWS.length;
      all.indeterminate = n > 0 && n < TK_ROWS.length;
    }
  }
  tkSelBar();
}

/** After the list is drawn: each row knows its token and its menu, the
    heading a box for the whole page, the bar of what is chosen. */
function tkRowWire(tr, r) {
  tr._tk = r;
  tr.classList.toggle('tk-on', !!TK_SEL[r.name]);
  tr.addEventListener('contextmenu', function (e) {
    if (typeof COLS_EDIT !== 'undefined' && COLS_EDIT) return;   /* the columns' own menu then */
    if (e.target && e.target.closest && e.target.closest('input, textarea, a')) return;
    e.preventDefault();
    tkMenu(e.clientX, e.clientY, r);
  });
}

function tkAfterDraw(host, d) {
  TK_ROWS = d.rows || [];
  TK_TOTAL = d.total || 0;
  var th = host.querySelector('thead th');
  if (th && !th.querySelector('.tk-cb-all')) {
    var all = el('input', 'tk-cb tk-cb-all');
    all.type = 'checkbox';
    all.title = 'Choose every row on this page';
    all.setAttribute('aria-label', 'Choose every row on this page');
    all.addEventListener('click', function (ev) {
      ev.stopPropagation();
      var on = all.checked;
      TK_ROWS.forEach(function (x) { tkMark(x, on); });
      tkRefreshMarks();
    });
    th.insertBefore(all, th.firstChild);
  }
  tkRefreshMarks();
  tkDrawPicks(false);
}

/* ---- the bar of what is chosen ------------------------------------------ */
function tkSelBar() {
  var bar = $('tk-selbar');
  if (!bar) return;
  var names = Object.keys(TK_SEL);
  clear(bar);
  bar.hidden = !names.length;
  if (!names.length) return;
  var left = el('div', 'tk-sb-left');
  var count = el('div', 'tk-sb-count');
  count.innerHTML = iconMarkup('check', 16);
  count.appendChild(noI18n(el('b', '', num(names.length))));
  count.appendChild(el('span', '', names.length === 1 ? 'token chosen' : 'tokens chosen'));
  left.appendChild(count);
  var by = {active: 0, pending: 0, disabled: 0};
  names.forEach(function (n) { var s = TK_SEL[n].state || 'active'; by[s] = (by[s] || 0) + 1; });
  var mix = el('div', 'tk-sb-mix');
  [['active', 'in use', 'ok'], ['pending', 'waiting', 'warn'], ['disabled', 'switched off', 'crit']].forEach(function (s) {
    if (!by[s[0]]) return;
    var m = el('span', 'tk-sb-dot ' + s[2]);
    m.appendChild(noI18n(el('b', '', num(by[s[0]]))));
    m.appendChild(el('span', '', s[1]));
    mix.appendChild(m);
  });
  left.appendChild(mix);
  var pageAll = TK_ROWS.length && TK_ROWS.every(function (x) { return TK_SEL[x.name]; });
  if (pageAll && TK_TOTAL > names.length) {
    var more = el('button', 'tk-sb-more', 'Choose all ' + num(TK_TOTAL) + ' the filter finds');
    more.type = 'button';
    more.onclick = tkSelectAll;
    left.appendChild(more);
  }
  bar.appendChild(left);
  var acts = el('div', 'tk-sb-acts');
  var add = function (words, icon, go, cls, says) {
    var b = cmdButton(words, icon, 'small' + (cls ? ' ' + cls : ''));
    if (says) b.title = says;
    b.onclick = go;
    acts.appendChild(b);
    return b;
  };
  if (TOKADMIN) {
    add('Switch off', 'ban', function () { tkBulk('disable'); }, '', 'Every code refused until switched on again');
    add('Switch on', 'power', function () { tkBulk('enable'); });
    add('Let try again', 'undo', function () { tkBulk('unlock'); }, '', 'The wrong codes forgotten, a pause ended');
    add('Edit…', 'edit', function () { tkBulk('edit'); }, '', 'The note, the clock drift, the language, the mail form');
  }
  if (ADMIN && STATUS && STATUS.admin_show_key !== false) {
    add('Export…', 'download', function () { tkExportMany(Object.keys(TK_SEL)); }, '', 'As .totp files in a ZIP locked with a passphrase');
  }
  add('Copy the names', 'copy', function () { copyText(Object.keys(TK_SEL).join('\n'), null, num(Object.keys(TK_SEL).length) + ' name(s) copied'); });
  if (TOKADMIN) add('Take away…', 'trash', function () { tkBulk('delete'); }, 'danger');
  var x = iconButton('close', 'Choose none (Esc)');
  x.classList.add('tk-sb-x');
  x.onclick = function () { tkSelNone(); };
  acts.appendChild(x);
  bar.appendChild(acts);
}

function tkSelNone() {
  TK_SEL = {};
  TK_LAST = null;
  tkRefreshMarks();
}

function tkSelectAll() {
  apiLatest('tokens-names', 'tokens&names_only=1&' + tkQuery()).then(function (d) {
    (d.names || []).forEach(function (r) { tkMark(r, true); });
    tkRefreshMarks();
    toast(num((d.names || []).length) + ' token(s) chosen', 'good');
  }).catch(oops);
}

/* ---- ready-made filters, and the accounts in the directory ------------- */
var TK_PICKS_AT = 0;
function tkDrawPicks(now) {
  var host = $('tk-picks');
  if (!host) return;
  if (!now && Date.now() - TK_PICKS_AT < 15000 && host.firstChild) { tkPicksMark(); return; }
  TK_PICKS_AT = Date.now();
  api('tokens-picks').then(function (d) {
    TK_INFO = {trash: d.trash || 0, trash_days: d.trash_days, counts: d.counts || {},
               dir_every: d.dir_every, at: (d.counts || {}).dir_at || 0, busy: d.dir_busy,
               all: (d.all || {}).all};
    clear(host);
    var group = function (title, list, extra) {
      var g = el('div', 'tk-pg');
      var h = el('div', 'tk-pg-h');
      h.appendChild(el('span', '', title));
      if (extra) h.appendChild(extra);
      g.appendChild(h);
      var row = el('div', 'tk-chips');
      list.forEach(function (p) {
        var c = TK_INFO.counts[p.k];
        if (p.k === '') c = TK_INFO.all;
        var b = el('button', 'tk-chip ' + (p.sev || '') + (c === 0 && p.k ? ' zero' : ''));
        b.type = 'button';
        b.dataset.pick = p.k;
        b.innerHTML = iconMarkup(p.icon, 14);
        b.appendChild(el('span', '', p.words));
        if (c !== null && c !== undefined) b.appendChild(noI18n(el('span', 'tk-chip-n', num(c))));
        b.onclick = function () {
          TK_PICK = TK_PICK === p.k ? '' : p.k;
          PAGE.tokens = 0;
          tkPicksMark();
          loadTokens();
        };
        row.appendChild(b);
      });
      g.appendChild(row);
      host.appendChild(g);
    };
    group('Ready-made filters', TK_PICKS);
    var said = el('span', 'tk-pg-said');
    said.appendChild(el('span', '', TK_INFO.busy ? 'being looked at now…'
      : (TK_INFO.at ? 'looked at ' + ago(TK_INFO.at) : 'not looked at yet')));
    said.appendChild(document.createTextNode(' · '));
    said.appendChild(el('span', '', TK_INFO.dir_every ? 'every ' + TK_INFO.dir_every + ' h' : 'switched off in Settings'));
    var wrap = el('span', 'tk-pg-x');
    wrap.appendChild(said);
    if (TOKADMIN) {
      var look = el('button', 'tk-pg-btn');
      look.type = 'button';
      look.innerHTML = iconMarkup('refresh', 13);
      look.appendChild(el('span', '', 'Look now'));
      look.title = 'Every owner looked up in the directory of their realm now - in the background, at most 10 a second';
      look.disabled = !!TK_INFO.busy;
      look.onclick = function () {
        look.disabled = true;
        api('token', {action: 'dir_check'}).then(function (x) {
          toast(x.message, 'good');
          if (said.firstChild) said.firstChild.textContent = 'being looked at now…';
          [8000, 25000, 60000, 150000].forEach(function (ms) { setTimeout(function () { tkDrawPicks(true); }, ms); });
        }).catch(function (e) { look.disabled = false; oops(e); });
      };
      wrap.appendChild(look);
    }
    group('The owner\'s account in the directory', TK_DIRPICKS, wrap);
    tkPicksMark();
    var tb = $('tk-trash');
    if (tb) {
      var n = tb.querySelector('.tk-trash-n');
      if (!n) { n = noI18n(el('span', 'tk-trash-n')); tb.appendChild(n); }
      n.textContent = TK_INFO.trash ? num(TK_INFO.trash) : '';
      n.hidden = !TK_INFO.trash;
    }
  }).catch(function () { /* the filters stay as they were */ });
}

function tkPicksMark() {
  var host = $('tk-picks');
  if (!host) return;
  Array.prototype.forEach.call(host.querySelectorAll('.tk-chip'), function (b) {
    b.classList.toggle('on', b.dataset.pick === TK_PICK && (TK_PICK !== '' || b.dataset.pick === ''));
  });
}

/* ---- the menu on a row's right button ----------------------------------- */
var TK_MENU = null, TK_MENU_AT = 0;
function tkMenuClose() {
  if (TK_MENU) { TK_MENU.remove(); TK_MENU = null; }
}
document.addEventListener('mousedown', function (e) {
  if (TK_MENU && !TK_MENU.contains(e.target)) tkMenuClose();
}, true);
document.addEventListener('scroll', function (e) {
  /* Not the scroll the opening itself brings (a long press on a phone, the browser bringing the row
     into view): only one after it. */
  if (TK_MENU && Date.now() - TK_MENU_AT > 400 && !(e.target && e.target.nodeType === 1 && TK_MENU.contains(e.target))) tkMenuClose();
}, true);
window.addEventListener('resize', tkMenuClose);
window.addEventListener('blur', tkMenuClose);
document.addEventListener('keydown', function (e) {
  if (TK_MENU) {
    var items = Array.prototype.slice.call(TK_MENU.querySelectorAll('.tk-mi:not(:disabled)'));
    var at = items.indexOf(document.activeElement);
    if (e.key === 'Escape') { e.preventDefault(); tkMenuClose(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      var to = e.key === 'ArrowDown' ? (at + 1) % items.length : (at <= 0 ? items.length - 1 : at - 1);
      if (items[to]) items[to].focus();
    }
    return;
  }
  /* Esc on the tokens with nothing open: choose none. */
  if (e.key === 'Escape' && Object.keys(TK_SEL).length && $('modal').hidden
      && $('tab-tokens') && !$('tab-tokens').hidden && !(e.target && e.target.closest && e.target.closest('input, textarea, select'))) {
    tkSelNone();
  }
});

function tkMenu(x, y, r) {
  tkMenuClose();
  var name = r.name, kind = r.kind || 'totp', sent = kind !== 'totp';
  var showKeys = ADMIN && STATUS && STATUS.admin_show_key !== false;
  var m = el('div', 'tk-menu');
  m.setAttribute('role', 'menu');
  var head = el('div', 'tk-mh');
  head.appendChild(noI18n(el('div', 'me-ava tk-mh-ava', meInitials(name, r.display))));
  var hw = el('div', 'tk-mh-w');
  hw.appendChild(noI18n(el('div', 'tk-mh-n', r.display || name)));
  hw.appendChild(noI18n(el('div', 'tk-mh-s mono', r.display ? name : 'token')));
  var tags = el('div', 'tk-mh-tags');
  tags.appendChild(stateTag(r.state));
  tkDirTags(tags, r.dir);
  hw.appendChild(tags);
  head.appendChild(hw);
  m.appendChild(head);
  var sep = function () { m.appendChild(el('div', 'tk-msep')); };
  var item = function (words, icon, go, o) {
    o = o || {};
    if (o.hide) return null;
    var b = el('button', 'tk-mi' + (o.cls ? ' ' + o.cls : ''));
    b.type = 'button';
    b.setAttribute('role', 'menuitem');
    b.innerHTML = iconMarkup(icon, 15);
    var t = el('span', 'tk-mi-t');
    t.appendChild(el('span', 'tk-mi-w', words));
    if (o.sub) t.appendChild(el('span', 'tk-mi-s', o.sub));
    b.appendChild(t);
    if (o.kbd) b.appendChild(noI18n(el('kbd', '', o.kbd)));
    b.disabled = !!o.off;
    b.onclick = function (ev) { ev.stopPropagation(); tkMenuClose(); go(); };
    m.appendChild(b);
    return b;
  };
  item('Open', 'eye', function () { tokenPeek(name); }, {kbd: 'Enter', sub: 'the QR code, the recovery codes, a code tried, its history'});
  item('In the directory', 'person', function () { whoisPeek(name, 'token'); },
       {hide: !TOKADMIN, sub: 'who it is, whether the account is switched off, its groups'});
  sep();
  item('Show the QR code and key…', 'key', function () { tokenShowKey(name, ''); },
       {hide: !showKeys || sent, off: r.key_lost, sub: 'written down that you looked'});
  item('Show the recovery codes…', 'list', function () {
    confirmThen('Show the recovery codes of ' + name, 'Each of them signs in once in place of a code '
      + 'from the phone. Show them only to their owner; that you looked is written down as an event.', 'Show them', function () {
        api('token', {action: 'codes', name: name}).then(function (x) { modalOver(function () { showCodes(name, x.scratch, true); }); }).catch(oops);
      }, false);
  }, {hide: !showKeys || sent, off: !r.scratch_kept || !r.scratch_left, sub: num(r.scratch_left || 0) + ' left · written down that you looked'});
  item('Export .totp…', 'download', function () { tokenExport(name); }, {hide: !showKeys || sent, off: r.key_lost});
  sep();
  if (TOKADMIN) {
    if (r.state === 'disabled') item('Switch on', 'power', function () { tokenDo(name, 'enable', {}); });
    else item('Switch off', 'ban', function () { tokenDo(name, 'disable', {}); }, {sub: 'every code refused until switched on'});
    item('Let try again', 'undo', function () { tokenDo(name, 'unlock', {}); },
         {off: !(r.failures || r.locked_until), sub: r.failures ? num(r.failures) + ' wrong in a row' : 'nothing wrong to forget'});
    item('Edit…', 'edit', function () { tkBulk('edit', {names: [name], single: true}); }, {sub: 'the note, the clock drift, the language'});
    sep();
  }
  item('Copy the name', 'copy', function () { copyText(name, null, 'the name was copied'); });
  item('Copy the owner\'s name', 'copy', function () { copyText(r.display, null, 'the owner\'s name was copied'); }, {hide: !r.display});
  var dom = name.indexOf('@') > 0 ? name.slice(name.indexOf('@') + 1) : '';
  if (dom) {
    item('Only @' + dom, 'search', function () { $('tk-q').value = 'realm:' + dom; PAGE.tokens = 0; loadTokens(); });
    item('Leave out @' + dom, 'ban', function () { $('tk-q').value = '!realm:' + dom; PAGE.tokens = 0; loadTokens(); });
  }
  sep();
  item('Show in the Events', 'history', function () {
    $('ev-q').value = name;
    showTab('events');
    PAGE.events = 0;
    loadEvents();
  }, {sub: 'who made it, switched it, looked at it'});
  item('Show in the Log', 'log', function () { openRequests({name: name}); }, {sub: 'its sign-ins and codes'});
  sep();
  if (TK_SEL[name]) item('Not chosen', 'close', function () { tkToggle(r, false, false); });
  else item('Choose', 'check', function () { tkToggle(r, true, false); });
  item('Choose every row on this page', 'list', function () { TK_ROWS.forEach(function (z) { tkMark(z, true); }); tkRefreshMarks(); });
  if (TOKADMIN) {
    sep();
    item('Take away…', 'trash', function () { tkBulk('delete', {names: [name], single: true}); },
         {cls: 'danger', off: !tokenMayReplace(r.state),
          sub: tokenMayReplace(r.state) ? (TK_INFO.trash_days ? 'into the trash for ' + TK_INFO.trash_days + ' days' : 'for good')
            : 'a token in use: a full administrator\'s to take away'});
  }
  document.body.appendChild(m);
  TK_MENU = m;
  TK_MENU_AT = Date.now();
  /* Its size as laid out - not as drawn, which the opening's slight zoom makes smaller. */
  var box = {width: m.offsetWidth, height: m.offsetHeight};
  /* The window as it shows: on a phone innerWidth can be the wider page behind it. */
  var de = document.documentElement;
  var vw = Math.min(window.innerWidth, de.clientWidth || window.innerWidth);
  var vh = Math.min(window.innerHeight, de.clientHeight || window.innerHeight);
  m.style.left = Math.max(8, Math.min(x, vw - box.width - 8)) + 'px';
  m.style.top = Math.max(8, Math.min(y, vh - box.height - 8)) + 'px';

  var first = m.querySelector('.tk-mi:not(:disabled)');
  if (first) setTimeout(function () { try { first.focus({preventScroll: true}); } catch (e) { } }, 0);
}

/* ---- asked twice --------------------------------------------------------- */
function tkSteps(n) {
  var s = el('div', 'tk-steps');
  [['1', 'What and to which'], ['2', 'Confirmed']].forEach(function (x, i) {
    var st = el('div', 'tk-step' + (i + 1 === n ? ' on' : (i + 1 < n ? ' done' : '')));
    st.appendChild(noI18n(el('span', 'tk-step-n', x[0])));
    st.appendChild(el('span', '', x[1]));
    s.appendChild(st);
    if (!i) s.appendChild(el('span', 'tk-step-line'));
  });
  return s;
}

/** Two popups: the first says what and to which, the second asks once more
    - with the number typed, where `typed` is given. */
function tkTwice(o) {
  var open1 = function () {
    modal(o.title, function (body) {
      body.appendChild(tkSteps(1));
      if (o.lede) body.appendChild(el('p', 'note tk-lede', o.lede));
      if (o.body) o.body(body);
    }, [{words: 'No, leave it', close: true},
        {words: 'Continue', icon: 'next', cls: 'primary', go: function () {
          if (o.check && !o.check()) return;
          open2();
        }}], o.size || 'tk-wide');
  };
  var open2 = function () {
    var got = modal(o.title, function (body) {
      body.appendChild(tkSteps(2));
      var card = el('div', 'tk-sure ' + (o.danger ? 'crit' : 'info'));
      var ic = el('div', 'tk-sure-i');
      ic.innerHTML = iconMarkup(o.icon || 'info', 26);
      card.appendChild(ic);
      var tx = el('div', 'tk-sure-t');
      tx.appendChild(el('div', 'tk-sure-q', o.ask));
      if (o.ask2) tx.appendChild(el('div', 'tk-sure-s', o.ask2));
      card.appendChild(tx);
      body.appendChild(card);
      if (o.typed) {
        var f = el('div', 'tk-typed');
        f.appendChild(el('label', '', 'To be sure, type the number of tokens:'));
        var box = textBox('', String(o.typed), 'mono');
        box.inputMode = 'numeric';
        box.addEventListener('input', function () {
          if (got) got.yes.disabled = box.value.trim() !== String(o.typed);
        });
        box.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' && got && !got.yes.disabled) got.yes.click();
        });
        f.appendChild(box);
        body.appendChild(f);
      }
    }, [{words: 'Back', icon: 'prev', go: open1},
        {words: o.button, icon: o.icon, cls: o.danger ? 'danger' : 'primary', once: true,
         go: function (b) { if (b.disabled) return; o.go(); }}], o.size || 'tk-wide');
    got.yes = got.foot.querySelector('.btn:last-child');
    if (o.typed) got.yes.disabled = true;
  };
  open1();
}

/** The names, as a list of chips that does not run on for ever. */
function tkNameList(names, most) {
  most = most || 120;
  var box = el('div', 'tk-names');
  names.slice(0, most).forEach(function (n) {
    var c = noI18n(el('span', 'tk-name', n));
    var s = TK_SEL[n];
    if (s && s.state) c.classList.add(s.state);
    box.appendChild(c);
  });
  if (names.length > most) box.appendChild(el('span', 'tk-name more', '+ ' + num(names.length - most) + ' more'));
  return box;
}

function tkTiles(list) {
  var row = el('div', 'tk-tiles');
  list.forEach(function (t) {
    if (t === null) return;
    var c = el('div', 'tk-tile ' + (t[2] || ''));
    c.appendChild(noI18n(el('div', 'tk-tile-n', num(t[0]))));
    c.appendChild(el('div', 'tk-tile-w', t[1]));
    row.appendChild(c);
  });
  return row;
}

/* ---- one thing to many --------------------------------------------------- */
var TK_ACT = {
  disable: {title: 'Switch off', verb: 'switched off', icon: 'ban', danger: true,
            says: 'Every code of theirs is refused until they are switched on again. Nothing else changes: switched on, they sign in as before.'},
  enable: {title: 'Switch on', verb: 'switched on', icon: 'power',
           says: 'They sign in with their codes again. One that was waiting for its first code waits again.'},
  unlock: {title: 'Let try again', verb: 'let try again', icon: 'undo',
           says: 'The wrong codes in a row are forgotten and a pause they are in ends.'},
  edit: {title: 'Edit', verb: 'changed', icon: 'edit', says: 'Only what is switched on below changes; the rest stays as each token has it.'},
  delete: {title: 'Take away', verb: 'taken away', icon: 'trash', danger: true}
};

function tkBulk(act, o) {
  o = o || {};
  var names = o.names || Object.keys(TK_SEL);
  if (!names.length) return;
  var a = TK_ACT[act];
  var info = function (n) { return TK_SEL[n] || (TK_ROWS.filter(function (x) { return x.name === n; })[0]) || {}; };
  var by = {active: 0, pending: 0, disabled: 0};
  names.forEach(function (n) { var s = info(n).state || 'active'; by[s] = (by[s] || 0) + 1; });
  var count = names.length;
  var who = count === 1 ? names[0] : num(count) + ' tokens';
  var edit = act === 'edit' ? tkEditForm(names, info) : null;
  var lede = a.says || '';
  var notMine = 0;
  if (act === 'delete') {
    notMine = ADMIN ? 0 : count - by.pending;
    lede = TK_INFO.trash_days
      ? 'They go to the trash and wait there ' + TK_INFO.trash_days + ' days: put back with a click, as they were - the same QR code, nobody enrols again. Until then they cannot sign in.'
      : 'The trash is switched off (Settings - Tokens): they are gone for good, and each has to enrol again.';
  }
  var body = function (b) {
    b.appendChild(tkTiles([[count, count === 1 ? 'token' : 'tokens', 'info'],
      by.active ? [by.active, 'in use', 'ok'] : null, by.pending ? [by.pending, 'waiting for a code', 'warn'] : null,
      by.disabled ? [by.disabled, 'switched off', 'crit'] : null]));
    if (notMine) b.appendChild(el('p', 'tk-warn', num(notMine) + ' of them are in use or switched off: only a full administrator takes those away - they are left as they are.'));
    if (act === 'delete' && !TK_INFO.trash_days) b.appendChild(el('p', 'tk-warn crit', 'Gone for good: this cannot be taken back.'));
    if (edit) b.appendChild(edit.node);
    b.appendChild(el('div', 'tk-sub-h', count === 1 ? 'The token' : 'The tokens'));
    b.appendChild(tkNameList(names));
  };
  var run = function () {
    var jobs = edit ? edit.jobs() : [{action: act}];
    tkRun(a.title + ': ' + who, names, jobs, act);
  };
  /* One token, a harmless change: asked once, in the form itself. */
  if (o.single && act === 'edit') {
    modal('Edit the token of ' + names[0], function (b) { b.appendChild(edit.node); },
          [{words: 'No, leave it', close: true}, {words: 'Save', icon: 'save', cls: 'primary', go: function () {
            if (!edit.check()) return;
            run();
          }}], 'tk-wide');
    return;
  }
  tkTwice({title: a.title + ': ' + who, lede: lede, body: body, icon: a.icon, danger: a.danger,
           check: edit ? edit.check : null,
           ask: (act === 'delete' ? (TK_INFO.trash_days ? 'Take ' + who + ' away into the trash?' : 'Take ' + who + ' away for good?')
                 : a.title + ' ' + who + '?'),
           ask2: act === 'delete' ? (TK_INFO.trash_days ? 'Put back from Tokens - Trash within ' + TK_INFO.trash_days + ' days.' : 'This cannot be taken back.')
                 : (edit ? edit.said() : a.says),
           typed: act === 'delete' && count > 1 ? count : null,
           button: a.title + (count > 1 ? ' ' + num(count) : ''), go: run});
}

/** What Edit… changes: each part switched on by itself. */
function tkEditForm(names, info) {
  var node = el('div', 'tk-edit');
  var parts = [];
  var part = function (title, says, input) {
    var row = el('div', 'tk-ed-row');
    var sw = el('label', 'tk-ed-sw');
    var cb = el('input');
    cb.type = 'checkbox';
    sw.appendChild(cb);
    var t = el('div', 'tk-ed-t');
    t.appendChild(el('b', '', title));
    t.appendChild(el('span', '', says));
    sw.appendChild(t);
    row.appendChild(sw);
    var w = el('div', 'tk-ed-in');
    w.appendChild(input);
    row.appendChild(w);
    var sync = function () { row.classList.toggle('on', cb.checked); w.hidden = !cb.checked; };
    cb.onchange = sync;
    sync();
    node.appendChild(row);
    var p = {cb: cb};
    parts.push(p);
    return p;
  };
  var sel = function (opts, v) {
    var s = el('select');
    opts.forEach(function (o) { var op = el('option', '', o[1]); op.value = o[0]; s.appendChild(op); });
    if (v !== undefined) s.value = v;
    return s;
  };
  /* The note: set, added to, or emptied. */
  var nbox = el('div', 'tk-ed-note');
  var how = sel([['set', 'Write it in place of the note there is'], ['add', 'Add it to the end of the note there is'], ['clear', 'Empty the note']]);
  var ta = el('textarea', 'tk-ed-ta');
  ta.rows = 2;
  ta.maxLength = 400;
  ta.placeholder = 'a note, 400 characters at most';
  if (names.length === 1) {
    var one = info(names[0]);
    if (one.note) ta.value = one.note;
  }
  how.onchange = function () { ta.hidden = how.value === 'clear'; };
  nbox.appendChild(how);
  nbox.appendChild(ta);
  var pNote = part('The note', 'what the list shows beside the token', nbox);
  var win = sel([['-1', 'As the setting says']].concat([0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 20].map(function (n) { return [String(n), n + ' step(s) either way']; })));
  var pWin = part('Clock drift allowed', 'for a phone whose clock is off', win);
  var lang = sel([['', 'As the settings say'], ['cs', 'Čeština'], ['en', 'English']]);
  var pLang = part('Language', 'of the codes sent and of the questions', lang);
  var fmt = sel([['', 'As the settings say'], ['html', 'HTML'], ['text', 'Plain text']]);
  var mails = names.filter(function (n) { return (info(n).kind || 'totp') === 'mail'; }).length;
  var pFmt = mails || names.length > 1 ? part('Mail form', mails ? 'of the codes by e-mail (' + num(mails) + ' of them)' : 'only tokens with codes by e-mail - the others are left be', fmt) : null;
  var jobs = function () {
    var out = [];
    if (pNote.cb.checked) out.push({action: 'note', how: how.value === 'add' ? 'add' : 'set', note: how.value === 'clear' ? '' : ta.value});
    if (pWin.cb.checked) out.push({action: 'window', window: Number(win.value)});
    if (pLang.cb.checked) out.push({action: 'lang', value: lang.value});
    if (pFmt && pFmt.cb.checked) out.push({action: 'mail_fmt', value: fmt.value});
    return out;
  };
  return {
    node: node, jobs: jobs,
    check: function () {
      if (!jobs().length) { toast('switch on what is to change', 'bad'); return false; }
      if (pNote.cb.checked && how.value === 'add' && !ta.value.trim()) { toast('write what is to be added to the note', 'bad'); return false; }
      return true;
    },
    said: function () {
      var w = [];
      if (pNote.cb.checked) w.push(how.value === 'clear' ? 'the note emptied' : (how.value === 'add' ? 'added to the note: ' : 'the note: ') + (how.value === 'clear' ? '' : '“' + ta.value.slice(0, 80) + '”'));
      if (pWin.cb.checked) w.push('clock drift: ' + win.options[win.selectedIndex].text);
      if (pLang.cb.checked) w.push('language: ' + lang.options[lang.selectedIndex].text);
      if (pFmt && pFmt.cb.checked) w.push('mail form: ' + fmt.options[fmt.selectedIndex].text);
      return w.join(' · ');
    }
  };
}

/** Done in batches, with a bar; what was done, left be or refused said at the end. */
function tkRun(title, names, jobs, act) {
  var total = names.length * jobs.length, step = 0;
  var done = {}, skipped = [], failed = [];
  var bar, label, stopped = false;
  modal(title, function (body) {
    var p = el('div', 'tk-prog');
    bar = el('div', 'tk-prog-bar');
    var track = el('div', 'tk-prog-track');
    track.appendChild(bar);
    p.appendChild(track);
    label = el('div', 'tk-prog-l', 'Starting…');
    p.appendChild(label);
    body.appendChild(p);
  }, [{words: 'Stop', icon: 'close', go: function () { stopped = true; }}], 'tk-wide');
  var BATCH = 200;
  var queue = [];
  jobs.forEach(function (j) {
    for (var i = 0; i < names.length; i += BATCH) queue.push({job: j, names: names.slice(i, i + BATCH)});
  });
  var next = function () {
    if (!queue.length || stopped) return finish();
    var q = queue.shift();
    var body = {};
    for (var k in q.job) body[k] = q.job[k];
    body.names = q.names;
    return api('tokens-bulk', body, 120).then(function (d) {
      (d.done || []).forEach(function (n) { done[n] = 1; });
      skipped = skipped.concat(d.skipped || []);
      failed = failed.concat(d.failed || []);
    }).catch(function (e) {
      q.names.forEach(function (n) { failed.push({name: n, why: String(e && e.message || e)}); });
    }).then(function () {
      step += q.names.length;
      if (bar) bar.style.width = Math.round(100 * step / Math.max(1, total)) + '%';
      if (label) label.textContent = num(step) + ' of ' + num(total) + '…';
      return next();
    });
  };
  var finish = function () {
    var gone = Object.keys(done);
    if (act === 'delete') gone.forEach(function (n) { delete TK_SEL[n]; });
    modal(title, function (body) {
      var head = el('div', 'tk-done ' + (failed.length ? 'warn' : 'ok'));
      head.innerHTML = iconMarkup(failed.length ? 'info' : 'check', 26);
      head.appendChild(el('div', 'tk-done-t', stopped ? 'Stopped.' : 'Done.'));
      body.appendChild(head);
      body.appendChild(tkTiles([[gone.length, 'done', 'ok'], [skipped.length, 'left as they were', 'dim'],
                                [failed.length, 'refused', failed.length ? 'crit' : 'dim']]));
      if (act === 'delete' && gone.length && TK_INFO.trash_days) {
        var p = el('p', 'note', 'They wait in the trash ' + TK_INFO.trash_days + ' days. ');
        var tr = el('a', '', 'Open the trash');
        tr.href = '#';
        tr.onclick = function (e) { e.preventDefault(); tkTrash(); };
        p.appendChild(tr);
        body.appendChild(p);
      }
      var why = function (title, list) {
        if (!list.length) return;
        body.appendChild(el('div', 'tk-sub-h', title));
        var ul = el('div', 'tk-why');
        list.slice(0, 300).forEach(function (x) {
          var r = el('div', 'tk-why-r');
          r.appendChild(noI18n(el('span', 'mono', x.name)));
          r.appendChild(el('span', 'muted', x.why));
          ul.appendChild(r);
        });
        body.appendChild(ul);
      };
      why('Refused', failed);
      why('Left as they were', skipped);
    }, [{words: 'Close', close: true}], 'tk-wide');
    loadTokens();
    tkDrawPicks(true);
  };
  next();
}

/* ---- the chosen ones exported ------------------------------------------- */
function tkExportMany(names) {
  var lock = true, phrase = '';
  tkTwice({
    title: 'Export ' + num(names.length) + ' token(s)', icon: 'download', danger: true,
    lede: 'Each as the .totp file totpcgi keeps: its key and its unused recovery codes. Whoever has the file can sign in as any of them. That they were exported, and by whom, is written down.',
    body: function (body) {
      var sg = el('div', 'seg');
      [['lock', 'Locked with a passphrase'], ['open', 'Not locked']].filter(function (o) { return o[0] === 'lock' || !hsOn('export:unlocked'); }).forEach(function (o) {
        var bt = el('button', (o[0] === 'lock') === lock ? 'on' : '', o[1]);
        bt.type = 'button';
        bt.onclick = function () {
          lock = o[0] === 'lock';
          Array.prototype.forEach.call(sg.children, function (x) { x.classList.toggle('on', x === bt); });
          pf.hidden = !lock;
        };
        sg.appendChild(bt);
      });
      body.appendChild(formField('How', sg));
      var pw = textBox(phrase, 'a passphrase, 8 characters at least', 'mono');
      pw.type = 'password';
      pw.autocomplete = 'new-password';
      pw.oninput = function () { phrase = pw.value; };
      var pf = formField('Passphrase', pw);
      pf.hidden = !lock;
      body.appendChild(pf);
      body.appendChild(el('div', 'tk-sub-h', 'The tokens'));
      body.appendChild(tkNameList(names));
    },
    check: function () {
      if (lock && phrase.length < 8) { toast('a passphrase of 8 characters at least - or choose not locked', 'bad'); return false; }
      return true;
    },
    ask: 'Export the keys of ' + num(names.length) + ' token(s)?',
    ask2: 'Keep the file as you keep passwords.',
    button: 'Export them',
    go: function () {
      tokensExport({names: names, lock: lock, passphrase: lock ? phrase : ''}).then(function (d) {
        closeModal();
        toast(num(d.count || 0) + ' token(s) exported' + ((d.lost || []).length ? ' - ' + d.lost.length + ' left out (their keys cannot be opened)' : ''), 'good');
      }).catch(oops);
    }
  });
}

/* ---- the trash ------------------------------------------------------------ */
function tkTrash() {
  var picked = {};
  var q = '';
  var draw = function (body) {
    clear(body);
    var top = el('div', 'tk-tr-top');
    var lede = el('div', 'tk-tr-lede');
    lede.innerHTML = iconMarkup('trash', 22);
    var lt = el('div', '');
    lt.appendChild(el('b', '', 'Tokens taken away'));
    lt.appendChild(el('span', '', TK_INFO.trash_days
      ? 'Each waits here ' + TK_INFO.trash_days + ' days, then is gone for good. Put back, it is as it was: the same key and QR code, the same recovery codes - nobody enrols again.'
      : 'The trash is switched off (Settings - Tokens): a token taken away is gone at once. What is still here goes within the hour.'));
    lede.appendChild(lt);
    top.appendChild(lede);
    body.appendChild(top);
    var bar = el('div', 'filterbar tk-tr-bar');
    var sb = el('input');
    sb.type = 'search';
    sb.placeholder = 'a name, an owner, a note, who took it away…';
    sb.value = q;
    sb.className = 'tk-tr-q';
    bar.appendChild(sb);
    var back = cmdButton('Put back', 'undo', 'primary');
    var purge = cmdButton('Delete for good', 'trash', 'danger');
    var empty = cmdButton('Empty the trash', 'broom', 'danger');
    bar.appendChild(back);
    if (ADMIN) { bar.appendChild(purge); bar.appendChild(empty); }
    body.appendChild(bar);
    var list = el('div', 'tk-tr-list');
    body.appendChild(list);
    var rows = [];
    var mark = function () {
      var n = Object.keys(picked).length;
      back.disabled = !n || !TOKADMIN;
      purge.disabled = !n;
      empty.disabled = !rows.length && !q;
      setButtonIcon(back, 'undo', n ? 'Put back ' + num(n) : 'Put back');
      setButtonIcon(purge, 'trash', n ? 'Delete ' + num(n) + ' for good' : 'Delete for good');
    };
    var load = function () {
      api('tokens-trash&q=' + encodeURIComponent(q)).then(function (d) {
        rows = d.rows || [];
        TK_INFO.trash_days = d.days;
        Object.keys(picked).forEach(function (k) { if (!rows.some(function (r) { return r.key === k; })) delete picked[k]; });
        clear(list);
        if (!rows.length) {
          var e = el('div', 'tk-tr-empty');
          e.innerHTML = iconMarkup('trash', 40);
          e.appendChild(el('div', '', q ? 'Nothing in the trash holds that.' : 'The trash is empty.'));
          list.appendChild(e);
          mark();
          return;
        }
        var all = el('input', 'tk-cb');
        all.type = 'checkbox';
        all.onclick = function () { rows.forEach(function (r) { if (all.checked) picked[r.key] = r; else delete picked[r.key]; }); load(); };
        all.checked = rows.every(function (r) { return picked[r.key]; });
        list.appendChild(listTable(['', 'Token', 'It was', 'Taken away', 'Kept', ''], rows, function (r) {
          var tr = el('tr', picked[r.key] ? 'tk-on' : '');
          var c0 = el('td');
          var cb = el('input', 'tk-cb');
          cb.type = 'checkbox';
          cb.checked = !!picked[r.key];
          cb.onclick = function (ev) { ev.stopPropagation(); if (cb.checked) picked[r.key] = r; else delete picked[r.key]; tr.classList.toggle('tk-on', cb.checked); mark(); };
          c0.appendChild(cb);
          tr.appendChild(c0);
          var c1 = el('td');
          c1.appendChild(noI18n(el('span', 'mono', r.name)));
          if (r.display) c1.appendChild(noI18n(el('span', 'sub', r.display)));
          if (r.note) c1.appendChild(noI18n(el('span', 'sub muted', r.note)));
          tr.appendChild(c1);
          var c2 = el('td');
          c2.appendChild(stateTag(r.state));
          c2.appendChild(el('span', 'tag ' + kindTagClass(r.kind), {totp: 'the app', mail: 'e-mail', sms: 'SMS'}[r.kind] || r.kind));
          if (r.taken) c2.appendChild(el('span', 'tag warn', 'has a token again'));
          tr.appendChild(c2);
          var c3 = el('td', 'small');
          c3.appendChild(el('div', '', stamp(r.at)));
          var bw = el('div', 'muted');
          bw.appendChild(el('span', '', 'by '));
          bw.appendChild(noI18n(el('span', '', r.by || '?')));
          if (r.how) bw.appendChild(noI18n(el('span', '', ' · ' + r.how)));
          c3.appendChild(bw);
          tr.appendChild(c3);
          var c4 = el('td', 'small');
          var left = Math.max(0, (r.ends || 0) - Date.now() / 1000);
          var whole = Math.max(1, (r.ends || 0) - (r.at || 0));
          var dleft = Math.ceil(left / 86400);
          c4.appendChild(el('div', left < 86400 * 3 ? 'warn' : '', left < 86400 ? 'less than a day' : dleft + ' days left'));
          var meter = el('div', 'tk-meter' + (left < 86400 * 3 ? ' warn' : ''));
          var fill = el('span', '');
          fill.style.width = Math.max(3, Math.round(100 * left / whole)) + '%';
          meter.appendChild(fill);
          c4.appendChild(meter);
          tr.appendChild(c4);
          var c5 = el('td', 'rowtools');
          var mayBack = TOKADMIN && (ADMIN || r.state === 'pending');
          var b1 = iconButton('undo', r.taken ? 'There is a token of that name again' : (mayBack ? 'Put it back, as it was' : 'A token that was in use: a full administrator puts it back'));
          b1.disabled = !mayBack || r.taken;
          b1.onclick = function (ev) { ev.stopPropagation(); tkTrashDo('restore', [r], again); };
          c5.appendChild(b1);
          if (ADMIN) {
            var b2 = iconButton('trash', 'Delete it for good');
            b2.onclick = function (ev) { ev.stopPropagation(); tkTrashDo('purge', [r], again); };
            c5.appendChild(b2);
          }
          tr.appendChild(c5);
          tr.onclick = function () { cb.click(); };
          return tr;
        }, 'rows', {own: true}));
        var th0 = list.querySelector('thead th');
        if (th0) th0.appendChild(all);
        mark();
      }).catch(oops);
    };
    var again = function () { load(); tkDrawPicks(true); loadTokens(); };
    sb.addEventListener('input', debounce(function () { q = sb.value; load(); }, 250));
    back.onclick = function () { tkTrashDo('restore', Object.keys(picked).map(function (k) { return picked[k]; }), again); };
    purge.onclick = function () { tkTrashDo('purge', Object.keys(picked).map(function (k) { return picked[k]; }), again); };
    empty.onclick = function () { tkTrashDo('empty', [], again); };
    load();
  };
  modal('Trash', draw, [{words: 'Close', close: true}], 'large');
}

function tkTrashDo(act, rows, then) {
  var n = rows.length;
  var names = rows.map(function (r) { return r.name; });
  var keys = rows.map(function (r) { return r.key; });
  var who = n === 1 ? names[0] : num(n) + ' tokens';
  var post = function () {
    api('tokens-trash-do', {action: act, keys: keys}).then(function (d) {
      closeModal();
      toast(d.message, (d.failed || []).length ? 'warn' : 'good');
      (d.failed || []).slice(0, 3).forEach(function (f) { toast((f.name || '') + ': ' + f.why, 'bad'); });
    }).catch(oops);
  };
  modalOver(function () {
    if (act === 'restore') {
      if (n === 1) {
        modal('Put the token of ' + names[0] + ' back', function (b) {
          b.appendChild(el('p', 'note', 'It comes back as it was when it was taken away: the same key and QR code, the same recovery codes, switched on or off as it was. That you put it back is written down.'));
        }, [{words: 'No, leave it', close: true}, {words: 'Put it back', icon: 'undo', cls: 'primary', go: post}], true);
        return;
      }
      tkTwice({title: 'Put back: ' + who, icon: 'undo', lede: 'Each comes back as it was when it was taken away - the same key, the same recovery codes. One whose name has a token again is left in the trash.',
               body: function (b) { b.appendChild(tkNameList(names)); },
               ask: 'Put ' + who + ' back?', ask2: 'They can sign in again at once.', button: 'Put back ' + num(n), go: post});
      return;
    }
    var all = act === 'empty';
    tkTwice({title: all ? 'Empty the trash' : 'Delete for good: ' + who, icon: 'trash', danger: true,
             lede: all ? 'Everything in the trash is gone for good - it can no longer be put back.' : 'Gone for good: it can no longer be put back; each has to enrol again.',
             body: function (b) { if (!all) b.appendChild(tkNameList(names)); },
             ask: all ? 'Empty the trash for good?' : 'Delete ' + who + ' for good?', ask2: 'This cannot be taken back.',
             typed: !all && n > 1 ? n : null, button: all ? 'Empty it' : 'Delete for good', go: post});
  }, function () { if (then) then(); });
}

/* ---- set up once ---------------------------------------------------------- */
(function tkSetup() {
  var table = $('tk-table');
  if (!table) return;
  var card = table.parentNode;
  var picks = el('div', 'tk-picks');
  picks.id = 'tk-picks';
  var sel = el('div', 'tk-selbar');
  sel.id = 'tk-selbar';
  sel.hidden = true;
  card.insertBefore(picks, table);
  card.insertBefore(sel, table);
  var fb = card.querySelector('.filterbar');
  if (fb) {
    var tb = cmdButton('Trash', 'trash', '');
    tb.id = 'tk-trash';
    tb.title = 'The tokens taken away: put back as they were, or deleted for good';
    tb.onclick = tkTrash;
    fb.insertBefore(tb, $('tk-names') || $('tk-add') || null);
  }
})();
