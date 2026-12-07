"""1.0.352 (web, OUTDIR): the directory report on Alerts and reports (looked at, sent now), Look now on
the Tokens page turning while the accounts are looked at, and how often a link to its setting."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit(OUT / 'web/assets/admin.js', [
# ---- the directory report in the card of the report
("""    row.appendChild(pv); row.appendChild(pn); row.appendChild(sn);
    rc.appendChild(row);
    host.appendChild(rc);
  });
  alLog();
}""",
 """    row.appendChild(pv); row.appendChild(pn); row.appendChild(sn);
    rc.appendChild(row);
    /* The directory report (1.0.352): the token owners' accounts as the directory has them. */
    var dr = d.dirrep || {}, dto = d.dirrep_to || [];
    rc.appendChild(el('h3', 'al-sub', 'The directory report'));
    var dn = el('p', 'note');
    if (dr.on) {
      dn.appendChild(el('span', '', {daily: 'It goes every day.', weekly: 'It goes every week.', monthly: 'It goes every month.'}[dr.every] || ''));
      if (dr.sent) { dn.appendChild(document.createTextNode(' ')); dn.appendChild(el('span', '', 'This one went.')); }
      dn.appendChild(document.createTextNode(' '));
      if (dto.length) {
        dn.appendChild(el('span', '', 'It goes to'));
        dn.appendChild(document.createTextNode(' '));
        dn.appendChild(noI18n(el('span', '', dto.join(', ') + '.')));
      } else dn.appendChild(el('span', '', 'No address to send it to yet.'));
    } else {
      dn.appendChild(el('span', '', 'Off - switch on A directory report by mail in the settings below, and choose what goes in it. Looking at it here works all the same.'));
    }
    rc.appendChild(dn);
    if (!dr.look_h) {
      var dw = el('p', 'note warn');
      dw.appendChild(el('span', '', 'The owners\\' accounts are not looked at by themselves - the report says what the last Look now found.'));
      dw.appendChild(document.createTextNode(' '));
      var dl = el('a', '', 'Settings → Tokens');
      dl.href = '#settings/tokens';
      dw.appendChild(dl);
      rc.appendChild(dw);
    }
    var row2 = el('div', 'btnrow');
    var dp = cmdButton('Look at it', 'eye', '');
    explain(dp, 'The directory report as the mail will look, with the accounts as they are now - nothing is sent.');
    dp.onclick = function () { alPreview('', 'dir_preview', dp); };
    var ds = cmdButton('Send it now', 'mail', 'primary');
    ds.disabled = !d.mail || !dto.length;
    ds.onclick = function () { confirmThen('Send the directory report', 'The directory report goes now to ' + htmlText(dto.join(', ')) + '.', 'Send it', function () { alAct('dir_report', {}, ds); }, false); };
    row2.appendChild(dp); row2.appendChild(ds);
    rc.appendChild(row2);
    host.appendChild(rc);
  });
  alLog();
}"""),
("""function alPreview(period) {
  api('alerts', {action: 'preview', period: period}).then(function (x) {""",
 """function alPreview(period, action, b) {
  if (b) busy(b, true);
  api('alerts', {action: action || 'preview', period: period}).then(function (x) {
    if (b) busy(b, false);"""),
("""    }, [{words: 'Close', close: true}], 'al-report');
  }).catch(oops);
}""",
 """    }, [{words: 'Close', close: true}], 'al-report');
  }).catch(function (e) { if (b) busy(b, false); oops(e); });
}"""),
("""    var KIND = {alert: ['alert', 'warn'], report: ['report', 'info'], test: ['test', 'dim']};""",
 """    var KIND = {alert: ['alert', 'warn'], report: ['report', 'info'], dirreport: ['directory report', 'info'], test: ['test', 'dim']};"""),
# ---- Look now: turning while the accounts are looked at; how often, a link to its setting
("""    said.appendChild(el('span', '', TK_INFO.dir_every ? 'every ' + TK_INFO.dir_every + ' h' : 'switched off in Settings'));""",
 """    var often = el('a', 'tk-pg-often', TK_INFO.dir_every ? 'every ' + TK_INFO.dir_every + ' h' : 'switched off in Settings');
    often.href = '#settings/tokens';
    often.title = 'How often, or not by itself at all - Settings → Tokens';
    said.appendChild(often);"""),
("""      look.disabled = !!TK_INFO.busy;
      look.onclick = function () {
        look.disabled = true;
        api('token', {action: 'dir_check'}).then(function (x) {
          toast(x.message, 'good');
          if (said.firstChild) said.firstChild.textContent = 'being looked at now…';
          [8000, 25000, 60000, 150000].forEach(function (ms) { setTimeout(function () { tkDrawPicks(true); }, ms); });
        }).catch(function (e) { look.disabled = false; oops(e); });
      };""",
 """      look.disabled = !!TK_INFO.busy;
      if (TK_INFO.busy) { look.classList.add('spin'); tkDirWatch(false); }
      look.onclick = function () {
        look.disabled = true;
        look.classList.add('spin');
        api('token', {action: 'dir_check'}).then(function (x) {
          toast(x.message, 'good');
          if (said.firstChild) said.firstChild.textContent = 'being looked at now…';
          tkDirWatch(true);
        }).catch(function (e) { look.disabled = false; look.classList.remove('spin'); oops(e); });
      };"""),
("""/* ---- the filters folded away (1.0.347) ----------------------------------- */""",
 """/* While the owners' accounts are looked at (1.0.352): asked every few seconds until done - the
   button turning meanwhile - then the filters and the list drawn again. */
var TK_DIRW = null;
function tkDirWatch(fresh) {
  if (TK_DIRW && !fresh) return;
  if (TK_DIRW) clearTimeout(TK_DIRW.t);
  var w = TK_DIRW = {from: Date.now(), seen: false, t: 0};
  var tick = function () {
    if (TK_DIRW !== w) return;
    api('tokens-picks').then(function (d) {
      if (TK_DIRW !== w) return;
      if (d.dir_busy) w.seen = true;
      /* Not yet begun right after the click: a few seconds given before "not busy" means done. */
      if (!d.dir_busy && (w.seen || Date.now() - w.from > 12000)) {
        TK_DIRW = null;
        if (fresh) toast('The owners\\' accounts were looked at', 'good');
        tkDrawPicks(true);
        if (/^#tokens/.test(location.hash || '')) loadTokens();
        return;
      }
      w.t = setTimeout(tick, 2500);
    }).catch(function () { w.t = setTimeout(tick, 5000); });
  };
  w.t = setTimeout(tick, 1500);
}

/* ---- the filters folded away (1.0.347) ----------------------------------- */"""),
])

with open(OUT / 'web/assets/otp.css', 'a') as f:
    f.write("""
/* 1.0.352: Look now turning while the owners' accounts are looked at; how often, a link to it;
   the directory report's part of the card of the report. */
.tk-pg-btn.spin svg{animation:turn 1s linear infinite}
.tk-pg-btn.spin:disabled{opacity:.85}
@media (prefers-reduced-motion: reduce){.tk-pg-btn.spin svg{animation:none}}
.tk-pg-often{color:inherit;text-decoration:underline dotted;text-underline-offset:2px}
.tk-pg-often:hover{color:var(--info)}
.al-sub{margin:20px 0 6px;padding-top:14px;border-top:1px solid var(--line);font-size:14px;font-weight:700}
""")
print('p352 web ok')
