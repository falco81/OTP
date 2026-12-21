"""1.0.376 pages: helpdesk/Kerberos answers said, whois gating, polls not stacked, helpdesk boxes.
Argument: the web dir of the version (out/otp-1.0.376/web)."""
import sys, os
W = sys.argv[1]
def sub(fn, pairs):
    p = os.path.join(W, fn); s = open(p).read()
    for a, b in pairs:
        n = s.count(a); assert n == 1, (fn, n, a[:90]); s = s.replace(a, b)
    open(p, 'w').write(s)

sub('assets/helpdesk.js', [
("""  function hdApi(act, b) { return api('helpdesk', Object.assign({action: act}, b || {})); }""",
"""  function hdApi(act, b) { return api('helpdesk', Object.assign({action: act}, b || {})); }
  /* An answer that says no as its result (1.0.376): {ok: false, steps...} with 200 is the test's
     finding - api() threw it as "HTTP 200", and the steps were never drawn. */
  function hdAsk(act, b) {
    return hdApi(act, b).catch(function (e) {
      if (e && e.status >= 200 && e.status < 300 && e.data && e.data.ok === false && !e.data.error) return e.data;
      throw e;
    });
  }"""),
("""      hdApi('run', {}).then(function (x) {""", """      hdAsk('run', {}).then(function (x) {"""),
("""      hdApi('try', {config: c}).then(function (x) {""", """      hdAsk('try', {config: c}).then(function (x) {"""),
("""        if (HD.saved) HD.cfg = JSON.parse(HD.saved);""",
 """        if (HD.saved) HD.cfg = JSON.parse(HD.saved);
        HD.extraBad = false;"""),
("""        HD.cfg = clone(d.config);""", """        HD.cfg = clone(d.config);
        HD.extraBad = false;"""),
("""      HD.cfg = clone(x.config);""", """      HD.cfg = clone(x.config);
      HD.extraBad = false;"""),
("""    ef.value = c.extra_fields && Object.keys(c.extra_fields).length ? JSON.stringify(c.extra_fields, null, 1) : '';
    ef.oninput = function () {
      try { c.extra_fields = ef.value.trim() ? JSON.parse(ef.value) : {}; ef.classList.remove('bad'); } catch (e) { ef.classList.add('bad'); }""",
"""    ef.value = c.extra_fields && Object.keys(c.extra_fields).length ? JSON.stringify(c.extra_fields, null, 1) : '';
    /* What was typed and is not JSON kept across tabs (1.0.376): drawn again, the last good value
       stood in its place and was saved as it, the text lost. */
    if (HD.extraBad && typeof HD.extraText === 'string') { ef.value = HD.extraText; ef.classList.add('bad'); }
    ef.oninput = function () {
      HD.extraText = ef.value;
      try { c.extra_fields = ef.value.trim() ? JSON.parse(ef.value) : {}; ef.classList.remove('bad'); HD.extraBad = false; } catch (e) { ef.classList.add('bad'); HD.extraBad = true; }"""),
("""    var bad = document.querySelector('.hd-extra.bad');
    if (bad) { toast('Other fields (JSON): not valid JSON - put it right first', 'bad'); bad.focus(); return Promise.resolve(false); }""",
"""    var bad = document.querySelector('.hd-extra.bad');
    if (bad || HD.extraBad) { toast('Other fields (JSON): not valid JSON - put it right first', 'bad'); if (bad) bad.focus(); return Promise.resolve(false); }"""),
("""    i.oninput = function () {
      var n = Number(i.value);
      if (i.value !== '' && !isNaN(n)) { set(Math.max(min, Math.min(max, Math.round(n)))); touch(); }
    };
    return i;""",
"""    i.oninput = function () {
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
    return i;"""),
])

sub('assets/admin.js', [
("""  api('kerberos', {action: 'ad'}).then(function (x) {
    KRB.adAsking = false; KRB.ad = x;""",
"""  apiAnswer('kerberos', {action: 'ad'}).then(function (x) {   /* its no said, not "HTTP 200" (1.0.376) */
    KRB.adAsking = false; KRB.ad = x;"""),
("""  if (TOKADMIN) {
    var who = iconButton('person', 'In the directory: who it is, whether the account is switched off, its groups');""",
"""  if (TOKADMIN && MAY('see.whois')) {     /* the role's switch, as the API (1.0.376) */
    var who = iconButton('person', 'In the directory: who it is, whether the account is switched off, its groups');"""),
("""      if (u.source === 'directory' && TOKADMIN) info.onclick""",
 """      if (u.source === 'directory' && TOKADMIN && MAY('see.whois')) info.onclick"""),
("""    if (ME.source === 'directory' && TOKADMIN) {     /* whois is a token administrator's (1.0.146) */""",
 """    if (ME.source === 'directory' && TOKADMIN && MAY('see.whois')) {     /* whois is a token administrator's (1.0.146), as the role allows (1.0.376) */"""),
("""  tryb.disabled = !d.on;
  tryb.onclick = function () {""",
"""  tryb.disabled = !d.on;
  /* What the directory says of the certificate's person is the whois switch's (1.0.373 server,
     1.0.376 the button): a role without it was refused on the new tab. */
  if (d.on) rbacGate(tryb, 'see.whois', 'see what the directory says of a person');
  tryb.onclick = function () {"""),
# polls: one at a time, not while the tab is hidden (1.0.376)
("""    if (TAB !== 'settings' || PANE !== 'acme') { acPoll(false); return; }
    api('acme').then(function (d) { AC.d = d; drawAcme(); if (!(d.work && d.work.busy)) acPoll(false); }).catch(function () {});""",
"""    if (TAB !== 'settings' || PANE !== 'acme') { acPoll(false); return; }
    if (AC.polling || document.hidden) return;      /* one at a time (1.0.376) */
    AC.polling = true;
    api('acme').then(function (d) { AC.d = d; drawAcme(); if (!(d.work && d.work.busy)) acPoll(false); }).catch(function () {}).then(function () { AC.polling = false; });"""),
("""    if (TAB !== 'settings' || PANE !== 'selinux') { sePoll(false); return; }
    api('selinux').then(function (d) { SE.d = d; drawSelinux(); if (!seBusy(d)) sePoll(false); }).catch(function () {});""",
"""    if (TAB !== 'settings' || PANE !== 'selinux') { sePoll(false); return; }
    if (SE.polling || document.hidden) return;      /* one at a time (1.0.376) */
    SE.polling = true;
    api('selinux').then(function (d) { SE.d = d; drawSelinux(); if (!seBusy(d)) sePoll(false); }).catch(function () {}).then(function () { SE.polling = false; });"""),
("""      if (TAB !== 'settings' || PANE !== 'sshkeys') { skPoll(false); return; }
      api('sshkeys').then(function (d) { SK.d = d; drawSshKeys(true); if (!skPending() && Date.now() >= (SK.until || 0)) skPoll(false); }).catch(function () {});""",
"""      if (TAB !== 'settings' || PANE !== 'sshkeys') { skPoll(false); return; }
      if (SK.polling || document.hidden) return;    /* one at a time (1.0.376) */
      SK.polling = true;
      api('sshkeys').then(function (d) { SK.d = d; drawSshKeys(true); if (!skPending() && Date.now() >= (SK.until || 0)) skPoll(false); }).catch(function () {}).then(function () { SK.polling = false; });"""),
("""      if (TAB !== 'settings' || PANE !== 'sshd') { sdPoll(false); return; }
      api('sshd').then(function (d) { SD.d = d; drawSshd(true); if (!sdBusy(d)) sdPoll(false); }).catch(function () {});""",
"""      if (TAB !== 'settings' || PANE !== 'sshd') { sdPoll(false); return; }
      if (SD.polling || document.hidden) return;    /* one at a time (1.0.376) */
      SD.polling = true;
      api('sshd').then(function (d) { SD.d = d; drawSshd(true); if (!sdBusy(d)) sdPoll(false); }).catch(function () {}).then(function () { SD.polling = false; });"""),
])
print('web 376 ok')
