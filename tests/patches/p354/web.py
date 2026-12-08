"""1.0.354 (web, OUTDIR): bugs found in 1.0.352 and 1.0.353.
 - the practice window: Settings - Mail texts threw (the mail's picture is a frame of no origin of its
   own there: nothing of it to reach) and was drawn a sliver high; what is about the server itself
   said as a fault, in red, twice;
 - Look now on the Tokens page: turning for ever when the pages could not be asked (signed out,
   the daemon away), the button never given back;
 - the directory report skipped as all well: said so, not "this one went";
 - the practice window: answers reaching a page loaded again; the language chosen in it forgotten;
   a token administrator kept to domains told how the made-up firm stands for them."""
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


edit(OUT / 'web/assets/core.js', [
# the answers meant for the page before the window's pages loaded themselves again: ids of their own
("""var PV_SEQ = 0, PV_WAIT = {};""",
 """var PV_SEQ = 0, PV_WAIT = {};
/* This page's own (1.0.354): loaded again (its language changed), the answers still on their way to
   the page before reached this one's 1, 2, 3 - the tokens' list taken for who is signed in. */
var PV_DOC = Math.random().toString(36).slice(2) + Date.now().toString(36);"""),
("""    var id = ++PV_SEQ;
    var timer = setTimeout(function () {""",
 """    var id = PV_DOC + ':' + (++PV_SEQ);
    var timer = setTimeout(function () {"""),
("""function pvSaid(words) { toast(words || PV_NOT_DONE, 'practice'); }""",
 """var PV_SAID = {words: '', at: 0};
function pvSaid(words) {
  words = words || PV_NOT_DONE;
  /* Once (1.0.354): a pane asking twice said it twice. */
  if (PV_SAID.words === words && Date.now() - PV_SAID.at < 4000) return;
  PV_SAID = {words: words, at: Date.now()};
  toast(words, 'practice');
}"""),
("""      } else if (data.practice === 'not_done') {""",
 """      } else if (data.practice === 'not_done' || data.practice === 'host') {
        /* About the server itself (1.0.354): said as what it is, not as a fault in red. */"""),
])

edit(OUT / 'web/assets/admin.js', [
# ---- the practice window: kept to domains, told how
("""    PVW.sub.appendChild(el('span', '', ' · ' + RBAC_ROLE[role][0]));""",
 """    PVW.sub.appendChild(el('span', '', ' · ' + RBAC_ROLE[role][0]));
    /* Kept to domains (1.0.354): the made-up firm's stand for them. */
    if (role === 'tokenadmin' && (RBAC.scope || []).length) {
      PVW.sub.appendChild(el('span', '', ' · '));
      var sc = el('span', 'pvw-scope', 'its domains are corp.example here, partner.example is outside them');
      sc.title = sc.textContent;
      PVW.sub.appendChild(sc);
    }"""),
# ---- Mail texts: three "The sign-in code by mail" told apart (the VPN's, SSH's, the enrolment pages')
("""      b.appendChild(el('span', 'tx-item-t', m.short || m.title));
      var st = el('span', 'tx-item-s');""",
 """      /* The same short name more than once in a group (1.0.354): its whole name under it - three
         "The sign-in code by mail" could not be told apart (the VPN's, SSH's, the enrolment pages'). */
      var twin = m.short && ms.filter(function (o) { return (o.short || o.title) === m.short; }).length > 1;
      if (twin && m.title && m.title !== m.short) {
        var tw = el('span', 'tx-item-w');
        tw.appendChild(el('span', 'tx-item-t', m.short));
        tw.appendChild(el('span', 'tx-item-d', m.title));
        b.appendChild(tw);
      } else {
        b.appendChild(el('span', 'tx-item-t', m.short || m.title));
      }
      var st = el('span', 'tx-item-s');"""),
# ---- Mail texts in the practice window
("""      var doc = frame.contentDocument;
      Array.prototype.forEach.call(doc.querySelectorAll('[data-slot]'), function (slot) {""",
 """      var doc = frame.contentDocument;
      /* A frame with no origin of its own to reach (1.0.354): in the practice window the mail is
         shown as it is, not written in - it threw, and stayed a sliver high. */
      if (!doc) { frame.style.height = '720px'; return; }
      Array.prototype.forEach.call(doc.querySelectorAll('[data-slot]'), function (slot) {"""),
# ---- Look now: never turning for ever
("""      var look = el('button', 'tk-pg-btn');
      look.type = 'button';""",
 """      var look = el('button', 'tk-pg-btn');
      look.id = 'tk-dirlook';
      look.type = 'button';"""),
("""      if (!d.dir_busy && (w.seen || Date.now() - w.from > 12000)) {
        TK_DIRW = null;""",
 """      if (!d.dir_busy && (w.seen || Date.now() - w.from > 12000)) {
        TK_DIRW = null;
        tkDirLookBack();"""),
("""    }).catch(function () { w.t = setTimeout(tick, 5000); });
  };
  w.t = setTimeout(tick, 1500);
}""",
 """    }).catch(function (e) {
      if (TK_DIRW !== w) return;
      /* Not for ever (1.0.354): signed out, or six times in a row not answered - the button given back. */
      w.bad = (w.bad || 0) + 1;
      if (w.bad >= 6 || (e && (e.status === 401 || e.status === 403))) { TK_DIRW = null; tkDirLookBack(); return; }
      w.t = setTimeout(tick, 5000);
    });
  };
  w.t = setTimeout(tick, 1500);
}
function tkDirLookBack() {
  var b = $('tk-dirlook');
  if (b) { b.classList.remove('spin'); b.disabled = false; }
}"""),
# ---- the directory report skipped
("""      if (dr.sent) { dn.appendChild(document.createTextNode(' ')); dn.appendChild(el('span', '', 'This one went.')); }""",
 """      if (dr.sent) { dn.appendChild(document.createTextNode(' ')); dn.appendChild(el('span', '', 'This one went.')); }
      if (dr.quiet) { dn.appendChild(document.createTextNode(' ')); dn.appendChild(el('span', '', 'This one had nothing in it and was not sent.')); }"""),
])
p = OUT / 'web/assets/otp.css'
css = p.read_text()
assert '.tx-item-d{' not in css
css += ('\n/* 1.0.354: the window\'s header keeps one line while there is room (its line under the title cut short),'
        ' wrapping only on a narrow screen; a mail text\'s whole name under a short one used twice */\n'
        '.pvw-who{flex:1 1 320px}\n'
        '.tx-item-w{display:flex;flex-direction:column;gap:1px;min-width:0}\n'
        '.tx-item-d{font-size:11.5px;font-weight:400;color:var(--tx-dim);line-height:1.3}\n')
p.write_text(css)

edit(OUT / 'web/admin/index.php', [
# the language chosen in the window: its own, not the one it was opened in
("""$lang    = $pv_boot ? otp_lang_pick(['prefs' => ['lang' => substr((string) ($_GET['lang'] ?? ''), 0, 12)]], 'en')""",
 """$pv_lang = $pv_boot ? (string) (((array) (((array) ($pv_boot['me'] ?? []))['prefs'] ?? []))['lang'] ?? '') : '';   /* (1.0.354) */
$lang    = $pv_boot ? otp_lang_pick(['prefs' => ['lang' => substr($pv_lang !== '' ? $pv_lang : (string) ($_GET['lang'] ?? ''), 0, 12)]], 'en')"""),
])
print('web 354 ok')
