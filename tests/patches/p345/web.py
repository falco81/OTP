"""1.0.345 (web, OUTDIR): Settings - Roles; tabs and buttons a role may not use hidden or greyed out."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])
HERE = pathlib.Path(__file__).resolve().parent


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit(OUT / 'web/admin/index.php', [
("""'lockouts' => '/api/lockouts', 'net' => '/api/net',""",
 """'lockouts' => '/api/lockouts', 'rbac' => '/api/rbac', 'net' => '/api/net',"""),
("""'lockouts' => '/api/lockouts', 'trial' => '/api/trial',""",
 """'lockouts' => '/api/lockouts', 'rbac' => '/api/rbac', 'trial' => '/api/trial',"""),
("""    <button type="button" data-pane="people" data-icon="person\"""",
 """    <button type="button" data-pane="roles" data-icon="lock" title="What a token administrator and a read-only account may see and do - switched one by one, with ready-made sets, and whose tokens they look after.">Roles</button>
    <button type="button" data-pane="people" data-icon="person\""""),
("""  <div class="ctl-pane" id="pane-selinux" hidden>""",
 """  <div class="ctl-pane" id="pane-roles" hidden>
    <div class="ctl-head"><h2 class="ctl-title">Roles</h2>
      <p class="ctl-lede">What a token administrator and a read-only account may see and do here - each thing
        switched on or off, a ready-made set in one click, and the domains whose tokens a token administrator
        looks after. Switched off, a tab is not shown and a button is greyed out; the server refuses it
        whatever a page asks. A full administrator may always everything.</p></div>
    <div id="rbac-host"></div>
  </div>
  <div class="ctl-pane" id="pane-selinux" hidden>"""),
])

A = OUT / 'web/assets/admin.js'
edit(A, [
# the tabs a role may not see: not shown, and not opened by the address either
("""  if (!ADMIN) $('save-bar').hidden = true;""",
 """  if (!ADMIN) $('save-bar').hidden = true;
  /* What a full administrator switched off for this role (1.0.345). */
  [['overview', 'see.overview'], ['requests', 'see.requests'], ['enrolment', 'see.enrolment'], ['events', 'see.events'],
   ['settings', 'see.settings'], ['test', 'see.test']].forEach(function (t) {
    var b = document.querySelector('.tabs button[data-tab="' + t[0] + '"]');
    if (b && !MAY(t[1])) b.hidden = true;
  });
  var mqb = document.querySelector('[data-pane="mailq"]');
  if (mqb && !MAY('see.mailq')) mqb.hidden = true;
  rbacGate($('tk-add'), 'tok.create', 'make tokens');
  rbacGate($('tk-names'), 'tok.dir', 'ask the directory about the owners');"""),
("""  if (TABS.indexOf(name) < 0) name = 'overview';""",
 """  if (TABS.indexOf(name) < 0) name = 'overview';
  /* The Overview switched off for this role (1.0.345): the first tab it may see. */"""),
("""  if (btn && btn.hidden) name = 'overview';""",
 """  if (btn && btn.hidden) name = 'overview';
  var ov = document.querySelector('.tabs button[data-tab="' + name + '"]');
  if (ov && ov.hidden) name = rbacFirstTab();"""),
("""  if (name === 'selinux') loadSelinux(); else sePoll(false);""",
 """  if (name === 'selinux') loadSelinux(); else sePoll(false);
  if (name === 'roles') rbacLoad();                                 /* (1.0.345) */"""),
# a token's window
("""var tb = cmdButton('Try', 'check', '');""",
 """var tb = rbacGate(cmdButton('Try', 'check', ''), 'tok.test', 'try a code', name);"""),
("""      ac.add('In use', """,
 """      rbacGate(b, 'tok.switch', 'switch tokens off and on', name);
      ac.add('In use', """),
("""un.disabled = !t.failures && !t.locked_until;""",
 """un.disabled = !t.failures && !t.locked_until;
      rbacGate(un, 'tok.unlock', 'let a token try again', name);"""),
("""var ns = cmdButton('Save', 'save', '');""",
 """var ns = rbacGate(cmdButton('Save', 'save', ''), 'tok.edit', 'edit a token', name);"""),
("""var dsv = cmdButton('Save', 'save', '');""",
 """var dsv = rbacGate(cmdButton('Save', 'save', ''), 'tok.edit', 'edit a token', name);"""),
("""var tst = cmdButton('Send a test', t.kind === 'mail' ? 'mail' : 'phone', '');""",
 """var tst = rbacGate(cmdButton('Send a test', t.kind === 'mail' ? 'mail' : 'phone', ''), 'tok.edit', 'edit a token', name);"""),
("""var re = cmdButton('New QR code', 'refresh', '');""",
 """var re = rbacGate(cmdButton('New QR code', 'refresh', ''), 'tok.create', 'make tokens', name);"""),
("""var drop = cmdButton('Throw away', 'forget', '');""",
 """var drop = rbacGate(cmdButton('Throw away', 'forget', ''), 'tok.create', 'make tokens', name);"""),
("""var del = cmdButton('Take the token away', 'forget', 'danger');""",
 """var del = cmdButton('Take the token away', 'forget', 'danger');
      rbacGate(del, 'tok.delete', 'take tokens away', name);"""),
("""var whoBtn = cmdButton('In the directory', 'person', '');""",
 """var whoBtn = rbacGate(cmdButton('In the directory', 'person', ''), 'see.whois', 'see a person in the directory');"""),
("""var m = cmdButton('Make a token', 'token', 'primary');""",
 """var m = rbacGate(cmdButton('Make a token', 'token', 'primary'), 'tok.create', 'make tokens', name);"""),
# the menu on the right button
("""    if (o.hide) return null;""",
 """    if (o.hide) return null;
    if (o.may && !MAY(o.may)) { o.off = true; o.sub = 'your role may not'; }   /* (1.0.345) */
    else if (o.may && o.may.indexOf('tok.') === 0 && !rbacScopeOk(name)) { o.off = true; o.sub = 'not of a domain your role looks after'; }"""),
("""{hide: !TOKADMIN, sub: 'who it is""",
 """{hide: !TOKADMIN || !MAY('see.whois'), sub: 'who it is"""),
("""if (r.state === 'disabled') item('Switch on', 'power', function () { tokenDo(name, 'enable', {}); });""",
 """if (r.state === 'disabled') item('Switch on', 'power', function () { tokenDo(name, 'enable', {}); }, {may: 'tok.switch'});"""),
("""else item('Switch off', 'ban', function () { tokenDo(name, 'disable', {}); }, {sub: 'every code refused until switched on'});""",
 """else item('Switch off', 'ban', function () { tokenDo(name, 'disable', {}); }, {may: 'tok.switch', sub: 'every code refused until switched on'});"""),
("""{off: !(r.failures || r.locked_until), sub:""",
 """{may: 'tok.unlock', off: !(r.failures || r.locked_until), sub:"""),
("""{sub: 'the note, the clock drift, the language'});""",
 """{may: 'tok.edit', sub: 'the note, the clock drift, the language'});"""),
("""{cls: 'danger', off: !tokenMayReplace(r.state),""",
 """{cls: 'danger', may: 'tok.delete', off: !tokenMayReplace(r.state),"""),
# the bar of what is chosen
("""  if (TOKADMIN) {
    add('Switch off', 'ban', function () { tkBulk('disable'); },""",
 """  if (TOKADMIN && MAY('tok.bulk')) {
    if (MAY('tok.switch')) add('Switch off', 'ban', function () { tkBulk('disable'); },"""),
("""    add('Switch on', 'power', function () { tkBulk('enable'); });""",
 """    if (MAY('tok.switch')) add('Switch on', 'power', function () { tkBulk('enable'); });"""),
("""    add('Let try again', 'undo', function () { tkBulk('unlock'); }""",
 """    if (MAY('tok.unlock')) add('Let try again', 'undo', function () { tkBulk('unlock'); }"""),
("""    add('Edit…', 'edit', function () { tkBulk('edit'); }""",
 """    if (MAY('tok.edit')) add('Edit…', 'edit', function () { tkBulk('edit'); }"""),
("""  if (TOKADMIN) add('Take away…', 'trash', function () { tkBulk('delete'); }, 'danger');""",
 """  if (TOKADMIN && MAY('tok.bulk') && MAY('tok.delete')) add('Take away…', 'trash', function () { tkBulk('delete'); }, 'danger');"""),
# the trash
("""back.disabled = !n || !TOKADMIN;""",
 """back.disabled = !n || !TOKADMIN || !MAY('tok.trash');"""),
])

with open(A, 'a') as f:
    f.write((HERE / 'rb345.js').read_text())
with open(OUT / 'web/assets/otp.css', 'a') as f:
    f.write((HERE / 'rb345.css').read_text())
print('p345 web ok')
