"""1.0.344 (web, OUTDIR): tokens chosen and done at once, the right button, ready-made filters, the
owners' accounts in the directory, the trash."""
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
("""        'radius-row' => '/api/radius/row', 'otp' => '/api/otp', 'tokens' => '/api/tokens',""",
 """        'radius-row' => '/api/radius/row', 'otp' => '/api/otp', 'tokens' => '/api/tokens',
        'tokens-picks' => '/api/tokens/picks', 'tokens-trash' => '/api/tokens/trash',"""),
("""        'token' => '/api/token', 'token-import' => '/api/token/import', 'tokens-backup' => '/api/tokens/backup', 'tokens-export' => '/api/tokens/export',""",
 """        'token' => '/api/token', 'token-import' => '/api/token/import', 'tokens-backup' => '/api/tokens/backup', 'tokens-export' => '/api/tokens/export',
        'tokens-bulk' => '/api/tokens/bulk', 'tokens-trash-do' => '/api/tokens/trash',"""),
])

edit(OUT / 'web/assets/admin.js', [
("""var PAGE = {tokens: 0, requests: 0, codes: 0, events: 0, enrolment: 0};""",
 """var PAGE = {tokens: 0, requests: 0, codes: 0, events: 0, enrolment: 0};
/* The tokens chosen, the ready-made filter, what the trash and the directory say (1.0.344) - here,
   before the list is first drawn. */
var TK_PICK = '', TK_SEL = {}, TK_ROWS = [], TK_TOTAL = 0, TK_LAST = null;
var TK_INFO = {trash: 0, trash_days: 30, counts: {}, dir_every: 4, at: 0};"""),
("""      + '&kind=' + (($('tk-kind') || {}).value || '') + '&limit=' + per + '&offset=' + PAGE.tokens * per).then(function (d) {""",
 """      + '&kind=' + (($('tk-kind') || {}).value || '') + '&pick=' + encodeURIComponent(TK_PICK)
      + '&limit=' + per + '&offset=' + PAGE.tokens * per).then(function (d) {"""),
("""        var n = el('td');
        n.appendChild(noI18n(el('span', 'mono', r.name)));
        if (r.display) n.appendChild(noI18n(el('span', 'sub', r.display)));
        tr.appendChild(n);
        var st = el('td');""",
 """        /* A box to choose it by (1.0.344), in the name's cell: a column of its own would have
           lost the layout somebody gave this table. */
        var n = el('td', 'tk-ncell');
        var nw = el('div', 'tk-nw');
        n.appendChild(nw);
        nw.appendChild(tkCheck(r));
        var nt = el('div', 'tk-nt');
        nw.appendChild(nt);
        nt.appendChild(noI18n(el('span', 'mono', r.name)));
        if (r.display) nt.appendChild(noI18n(el('span', 'sub', r.display)));
        tr.appendChild(n);
        var st = el('td');"""),
("""        if (r.key_lost) st.appendChild(el('span', 'tag crit', 'key lost'));""",
 """        if (r.key_lost) st.appendChild(el('span', 'tag crit', 'key lost'));
        tkDirTags(st, r.dir);         /* the owner's account in the directory (1.0.344) */"""),
("""        tr.onclick = function () { tokenPeek(r.name); };""",
 """        tr.onclick = function () { tokenPeek(r.name); };
        tkRowWire(tr, r);"""),
("""    pager('tk-pager', PAGE.tokens, per, d.total, function (p) { PAGE.tokens = p; loadTokens(); });""",
 """    pager('tk-pager', PAGE.tokens, per, d.total, function (p) { PAGE.tokens = p; loadTokens(); });
    tkAfterDraw(host, d);"""),
("""    if (t.key_lost) tags.appendChild(el('span', 'tag crit', 'key cannot be opened'));""",
 """    if (t.key_lost) tags.appendChild(el('span', 'tag crit', 'key cannot be opened'));
    tkDirTags(tags, t.dir, true);     /* the owner's account in the directory (1.0.344) */"""),
("""  confirmThen('Take the token of ' + name + ' away',
    'They cannot sign in to the VPN until they enrol a new one.', 'Take it away', function () {""",
 """  confirmThen('Take the token of ' + name + ' away',
    TK_INFO.trash_days ? 'It goes to the trash for ' + TK_INFO.trash_days + ' days (Tokens - Trash), to be put back as it was. Until then they cannot sign in to the VPN.'
      : 'They cannot sign in to the VPN until they enrol a new one.', 'Take it away', function () {"""),
])

with open(OUT / 'web/assets/admin.js', 'a') as f:
    f.write((HERE / 'tk344.js').read_text())
with open(OUT / 'web/assets/otp.css', 'a') as f:
    f.write((HERE / 'tk344.css').read_text())
print('p344 web ok')
