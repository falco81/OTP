"""1.0.346 (web, OUTDIR): Settings - Roles with what a role sees of a token and the keys of tokens;
saved with the one save bar; a token's window and menu as the role may."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])
HERE = pathlib.Path(__file__).resolve().parent
P345 = HERE.parent / 'p345'


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


A = OUT / 'web/assets/admin.js'
C = OUT / 'web/assets/otp.css'
# The Roles pane as a whole: the one of 1.0.345 replaced.
edit(A, [((P345 / 'rb345.js').read_text(), (HERE / 'rb346.js').read_text())])
edit(C, [((P345 / 'rb345.css').read_text(), (HERE / 'rb346.css').read_text())])

edit(A, [
# a token not to be opened by the role
("""function tokenPeek(name) {
  peek(name,""",
 """function tokenPeek(name) {
  if (!MAY('view.open')) {      /* (1.0.346) */
    toast('Your role may not open a token - a full administrator sets what it may on Settings - Roles.', 'bad');
    return;
  }
  peek(name,"""),
# what of it the role does not see, said in its window
("""    var t = d.token;
    $('modal-box').className = 'box tokwin';
    var whoBtn""",
 """    var t = d.token;
    $('modal-box').className = 'box tokwin';
    if (d.hidden && d.hidden.length) {      /* (1.0.346) */
      var hid = el('p', 'note small rbac-hid');
      hid.innerHTML = iconMarkup('lock', 13);
      hid.appendChild(el('span', '', 'Your role does not see here:'));
      d.hidden.forEach(function (k) { hid.appendChild(el('b', 'rbac-hid-k', (RBAC_INFO[k] || [k])[0])); });
      body.appendChild(hid);
    }
    var whoBtn"""),
# the code now
("""    if (ADMIN && !t.key_lost && !sent && STATUS && STATUS.admin_show_key !== false) facts.appendChild(codeNowTile(name));""",
 """    if (rbacKey('tok.code', name) && !t.key_lost && !sent && STATUS && STATUS.admin_show_key !== false) facts.appendChild(codeNowTile(name));"""),
("""    var colA = grid, colB = grid;
    var showKeys = ADMIN && STATUS && STATUS.admin_show_key !== false;""",
 """    var colA = grid, colB = grid;
    /* Where keys may be shown at all, then each thing as the role may (1.0.346). */
    var keysHere = STATUS && STATUS.admin_show_key !== false;
    var showKeys = keysHere && rbacKey('tok.qr', name);"""),
("""      var dsv = rbacGate(cmdButton('Save', 'save', ''), 'tok.edit', 'edit a token', name);""",
 """      var dsv = rbacGate(rbacGate(cmdButton('Save', 'save', ''), 'tok.edit', 'edit a token', name), 'view.dest', 'see where the codes of a token go');"""),
("""    if (showKeys && !t.key_lost && !sent) {
      var ex = cmdButton('Export .totp', 'download', '');""",
 """    if (keysHere && rbacKey('tok.totp', name) && !t.key_lost && !sent) {
      var ex = cmdButton('Export .totp', 'download', '');"""),
("""    var rc = actCard('Recovery codes', num(t.scratch_left || 0) + ' left · each works once, in place of a code from the phone');
    if (showKeys) {""",
 """    var rc = actCard('Recovery codes', num(t.scratch_left || 0) + ' left · each works once, in place of a code from the phone');
    if (keysHere && rbacKey('tok.codes', name)) {"""),
("""    if (showKeys) {      /* as the API: they are shown, so where keys may be (1.0.44) */""",
 """    if (keysHere && rbacKey('tok.scratch', name)) {      /* as the API: they are shown, so where keys may be (1.0.44) */"""),
("""      if (showKeys && !t.key_lost && !sent) {
        /* Its QR code by mail again (1.0.27), to where it went last time. */""",
 """      if (keysHere && rbacKey('tok.mail', name) && !t.key_lost && !sent) {
        /* Its QR code by mail again (1.0.27), to where it went last time. */"""),
("""      if (ADMIN) {
        nt.add('Move to', 'Another realm or another person.', [mbox, rmove]);""",
 """      if (rbacKey('tok.rename', name)) {      /* or a token administrator given it (1.0.346) */
        nt.add('Move to', 'Another realm or another person.', [mbox, rmove]);"""),
("""      var ns = rbacGate(cmdButton('Save', 'save', ''), 'tok.edit', 'edit a token', name);""",
 """      var ns = rbacGate(rbacGate(cmdButton('Save', 'save', ''), 'tok.edit', 'edit a token', name), 'view.note', 'see the note of a token');"""),
("""      nt.add('Note', 'Seen only here.', [nb, ns]);""",
 """      if (MAY('view.note')) nt.add('Note', 'Seen only here.', [nb, ns]);      /* not seen: not there (1.0.346) */"""),
# the menu on a token
("""  var showKeys = ADMIN && STATUS && STATUS.admin_show_key !== false;
  var m = el('div', 'tk-menu');""",
 """  var keysHere = STATUS && STATUS.admin_show_key !== false;      /* each as the role may (1.0.346) */
  var showKeys = keysHere && rbacKey('tok.qr', name);
  var m = el('div', 'tk-menu');"""),
("""  item('Open', 'eye', function () { tokenPeek(name); }, {kbd: 'Enter', sub: 'the QR code, the recovery codes, a code tried, its history'});""",
 """  item('Open', 'eye', function () { tokenPeek(name); }, {kbd: 'Enter', may: 'view.open', sub: 'the QR code, the recovery codes, a code tried, its history'});"""),
("""  }, {hide: !showKeys || sent, off: !r.scratch_kept || !r.scratch_left, sub: num(r.scratch_left || 0) + ' left · written down that you looked'});
  item('Export .totp…', 'download', function () { tokenExport(name); }, {hide: !showKeys || sent, off: r.key_lost});""",
 """  }, {hide: !keysHere || !rbacKey('tok.codes', name) || sent, off: !r.scratch_kept || !r.scratch_left, sub: num(r.scratch_left || 0) + ' left · written down that you looked'});
  item('Export .totp…', 'download', function () { tokenExport(name); }, {hide: !keysHere || !rbacKey('tok.totp', name) || sent, off: r.key_lost});"""),
# many chosen: as .totp files where the role may
("""  if (ADMIN && STATUS && STATUS.admin_show_key !== false) {
    add('Export…', 'download', function () { tkExportMany(Object.keys(TK_SEL)); }, '', 'As .totp files in a ZIP locked with a passphrase');""",
 """  if ((ADMIN || (TOKADMIN && MAY('tok.totp') && ME && ME.may && ME.may['tok.totp'] === true)) && STATUS && STATUS.admin_show_key !== false) {
    add('Export…', 'download', function () { tkExportMany(Object.keys(TK_SEL)); }, '', 'As .totp files in a ZIP locked with a passphrase');"""),
# the note in the edit window: not written over blind
("""  var pNote = part('The note', 'what the list shows beside the token', nbox);""",
 """  var pNote = part('The note', 'what the list shows beside the token', nbox);
  if (!MAY('view.note')) {      /* not seen, not written over (1.0.346) */
    pNote.cb.checked = false;
    pNote.cb.disabled = true;
    nbox.hidden = true;
  }"""),
])

edit(C, [("""/* The keys of tokens: marked as what they are (1.0.346). */""",
          """/* The keys of tokens: marked as what they are (1.0.346). */
.rbac-hid{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin:0 0 10px}
.rbac-hid-k{font-weight:600;padding:1px 8px;border-radius:6px;background:var(--panel2);font-size:12px}""")])
print('p346 web ok')
