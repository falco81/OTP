"""1.0.366: Settings -> Helpdesk (Jira) on the pages - helpdesk.js (the kit's, made otp's),
helpdesk.css (Classic) and its Spectro copy, the rail button, the pane, the relay and the
stylesheet/script in admin/index.php, the pane drawn from admin.js showPane.

  OTP_WEB=<out>/web KIT_WEB=<kit>/source/web python3 web.py
The kit's files are read as data (never run)."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.environ['OTP_WEB'].rstrip('/') + '/'
KIT = (os.environ.get('KIT_WEB') or os.path.join(HERE, 'kit_web')).rstrip('/') + '/'


def edit(path, pairs):
    s = open(path, encoding='utf-8').read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:80], s.count(a))
        s = s.replace(a, b)
    open(path, 'w', encoding='utf-8').write(s)


assert not os.path.exists(W + 'assets/helpdesk.js'), 'applied already'

# ---- helpdesk.js ---------------------------------------------------------------------------------
js = open(KIT + 'helpdesk.js', encoding='utf-8').read()
# one route on otp's side: POST /api/helpdesk {action: ...}
n = len(re.findall(r"api\('helpdesk/(\w+)', ", js))
js = re.sub(r"api\('helpdesk/(\w+)', ", r"hdApi('\1', ", js)
assert n >= 8 and "helpdesk/" not in js.replace('docs/helpdesk-jira', ''), n
js = js.replace("  function tr(s) {",
                "  function hdApi(act, b) { return api('helpdesk', Object.assign({action: act}, b || {})); }\n"
                "  function tr(s) {", 1)
# otp has no teams: no Teams in a rule, no {team} in the texts
pairs = [
    ("      m.appendChild(field('Teams', listIn(r.teams, 'Web, Europe', function (v) { r.teams = v; }), 'A team takes the teams below it. Empty: any - and acme\\'s own.'));\n", ''),
    ("    ['team', 'The team it belongs to'], ", '    '),
    ("['facts', 'The problem: category, level, node, team, since, how long, site, version, key']",
     "['facts', 'The problem: category, level, node, since, how long, site, version, key']"),
    ("['details', 'What acme knows of it: the certificate, the target, the test, the last error']",
     "['details', 'What otp knows of it: what to do first for its kind']"),
    ("['steps', 'The steps of its last job (as many lines as set)']",
     "['steps', 'Nothing in otp (kept for the texts of acme)']"),
    ("'{details} and {steps}: the certificate, the target or the test, the last error, the last job.'",
     "'{details}: what to do first for its kind of problem.'"),
    ("'Each kind of problem on or off. A ticket only for what lasts long enough - a renewal or a deployment is tried again by itself, a server restarting fails its test for a moment.'",
     "'Each kind of problem on or off. A ticket only for what lasts long enough - a node restarting or a directory server rebooting is gone again in a moment.'"),
    ("listIn(c.labels, 'acme, pki',", "listIn(c.labels, 'otp, mfa',"),
    ("listIn(c.components, 'PKI',", "listIn(c.components, 'MFA',"),
    # switched off (as saved): "Run a turn now" greyed - and the server runs it as a trial anyway
    ("    row.appendChild(btn('Raise a test ticket', 'flag', 'ghost', function () {\n",
     "    if (!(HD.d && HD.d.config && HD.d.config.on)) {\n"
     "      row.lastChild.disabled = true;\n"
     "      row.lastChild.title = tr('Switched off: a turn sends nothing. Switch on the trial or live and save first.');\n"
     "    }\n"
     "    row.appendChild(btn('Raise a test ticket', 'flag', 'ghost', function () {\n"),
    # registered with otp's showPane (admin.js)
    ("  window.ACME_EXTRA_PANES = window.ACME_EXTRA_PANES || {};\n"
     "  window.ACME_EXTRA_PANES.helpdesk = function () { drawPane(); };\n"
     "  window.ACME_HELPDESK = {draw: drawPane};\n",
     "  window.OTP_HELPDESK = {draw: drawPane};\n"),
]
for a, b in pairs:
    assert js.count(a) == 1, (a[:70], js.count(a))
    js = js.replace(a, b)
js = js.replace('acme', 'otp').replace('ACME', 'OTP').replace('Acme', 'Otp')
js = js.replace('(1.0.152, docs/helpdesk-jira.md)', '(1.0.366, docs/helpdesk-jira.md)')
assert 'acme' not in js.lower().replace('kept for the texts of otp', '')
js = js.replace("'Nothing in otp (kept for the texts of otp)'", "'Nothing in otp (empty)'")
open(W + 'assets/helpdesk.js', 'w', encoding='utf-8').write(js)

# ---- the stylesheets -----------------------------------------------------------------------------
for src, dst in (('helpdesk.css', 'assets/helpdesk.css'),
                 ('looks/spectro/helpdesk.css', 'assets/looks/spectro/helpdesk.css')):
    css = open(KIT + src, encoding='utf-8').read()
    css = css.replace('acme', 'otp').replace('Acme', 'Otp')
    os.makedirs(os.path.dirname(W + dst), exist_ok=True)
    open(W + dst, 'w', encoding='utf-8').write(css)

# ---- admin.js: the pane drawn when opened --------------------------------------------------------
edit(W + 'assets/admin.js', [
    ("  if (name === 'alerts') loadAlerts();\n",
     "  if (name === 'alerts') loadAlerts();\n"
     "  if (name === 'helpdesk' && window.OTP_HELPDESK) OTP_HELPDESK.draw();\n"),
])

# ---- admin/index.php -----------------------------------------------------------------------------
P = W + 'admin/index.php'
s = open(P, encoding='utf-8').read()
rel = "'alerts' => '/api/alerts', "
assert s.count(rel) == 2, s.count(rel)
s = s.replace(rel, rel + "'helpdesk' => '/api/helpdesk', ")
open(P, 'w', encoding='utf-8').write(s)
BTN = ('    <button type="button" class="fulladmin-only" data-pane="alerts" data-icon="bell" '
       'title="A mail when something is wrong, and a report of the week by mail.">Alerts and reports</button>\n')
edit(P, [
    (BTN, BTN + '    <button type="button" class="fulladmin-only" data-pane="helpdesk" data-icon="flag" '
     'title="The gravest problems otp sees raised as tickets in Jira Service Management, Cloud or '
     'Data Center - only what is set, after it has lasted, within limits: no flood of tickets.">'
     'Helpdesk (Jira)</button>\n'),
    ('  <div class="ctl-pane" id="pane-alerts" hidden>\n',
     '  <div class="ctl-pane" id="pane-helpdesk" hidden>\n'
     '    <div class="ctl-head"><h2 class="ctl-title">Helpdesk (Jira)</h2>\n'
     '      <p class="ctl-lede">The gravest problems otp sees - RADIUS not answering, a node gone, the\n'
     '        database, a directory, a full disk, a backup, otp\'s own certificate - raised as tickets in\n'
     '        Jira Service Management, Cloud or Data Center: one ticket a problem, closed when it is over.\n'
     '        Off until switched on; switched on, it starts in the trial and raises nothing until made live.</p></div>\n'
     '    <div id="hd-host"></div>\n'
     '  </div>\n\n'
     '  <div class="ctl-pane" id="pane-alerts" hidden>\n'),
    ('<script nonce="<?= h($nonce) ?>" src="/assets/admin.js?v=<?= h(OTP_VERSION) ?>"></script>\n',
     '<script nonce="<?= h($nonce) ?>" src="/assets/admin.js?v=<?= h(OTP_VERSION) ?>"></script>\n'
     '<?php if ($me && is_file(dirname(__DIR__) . \'/assets/helpdesk.js\')): /* Settings → Helpdesk (Jira) (1.0.366) */ ?>\n'
     '<link rel="stylesheet" nonce="<?= h($nonce) ?>" href="<?= h(otp_css(\'helpdesk.css\', $look[\'look\'])) ?>">\n'
     '<script nonce="<?= h($nonce) ?>" src="/assets/helpdesk.js?v=<?= h(OTP_VERSION . \'-\' . (int) @filemtime(dirname(__DIR__) . \'/assets/helpdesk.js\')) ?>"></script>\n'
     '<?php endif; ?>\n'),
])
print('web 366 ok')

# ---- the base of the Spectro copy (tools/looks/spectro/base): the classic as it is now -----------
T = os.environ.get('OTP_TOOLS')
if T:
    import shutil
    shutil.copyfile(W + 'assets/helpdesk.css', T.rstrip('/') + '/looks/spectro/base/helpdesk.css')
    print('base of helpdesk.css set')

# ---- docs/helpdesk-jira.md -----------------------------------------------------------------------
O = os.environ.get('OTP_OUT')
if O:
    import shutil
    shutil.copyfile(os.path.join(HERE, 'docs', 'helpdesk-jira.md'), O.rstrip('/') + '/docs/helpdesk-jira.md')
    print('docs/helpdesk-jira.md')
