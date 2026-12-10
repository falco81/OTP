"""1.0.358 (web, OUTDIR): Tokens - more rows on a page (1000, 2000, 5000), the state's pills on one line;
the Clear button yellow only while something is filtered, as every other button when not."""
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


edit(OUT / 'web/admin/index.php', [
("""<select id="tk-per"><option>50</option><option selected>100</option><option>500</option></select>""",
 """<select id="tk-per"><option>50</option><option selected>100</option><option>500</option><option>1000</option><option>2000</option><option>5000</option></select>"""),
])

edit(OUT / 'web/assets/admin.js', [
("""        var st = el('td');
        st.appendChild(stateTag(r.state));
        if (r.pending) st.appendChild(el('span', 'tag info', 'a new one waits'));
        if (r.key_lost) st.appendChild(el('span', 'tag crit', 'key lost'));
        tkDirTags(st, r.dir);         /* the owner's account in the directory (1.0.344) */
        tr.appendChild(st);""",
 """        /* The state's pills in a row of their own (1.0.358): side by side they sat a few pixels
           apart, the directory's lower or higher than the state's. */
        var stc = el('td', 'tk-stcell');
        var st = el('div', 'tk-sw');
        stc.appendChild(st);
        st.appendChild(stateTag(r.state));
        if (r.pending) st.appendChild(el('span', 'tag info', 'a new one waits'));
        if (r.key_lost) st.appendChild(el('span', 'tag crit', 'key lost'));
        tkDirTags(st, r.dir);         /* the owner's account in the directory (1.0.344) */
        tr.appendChild(stc);"""),
])

# The Clear button (1.0.358): yellow only while something is filtered - painted again after it is
# pressed and whenever a list is loaded (a link or a menu fills the box too); grey-white as every
# other button when nothing is; on Tokens it knows, and takes away, a ready-made filter as well.
edit(OUT / 'web/assets/admin.js', [
("""function searchButtons(input, go, selects, times) {""",
 """function sbPaint(id) { var i = $(id); if (i && i._sbPaint) i._sbPaint(); }
function searchButtons(input, go, selects, times, more) {"""),
("""    if (input._qs) input._qs.said('');
    go();
  };
  var paint = function () {
    var busy = !!input.value.trim() || (selects || []).some(function (id) {
      var sel = typeof id === 'string' ? $(id) : id;
      return sel && sel.options && sel.options.length && sel.value !== sel.options[0].value;
    });""",
 """    if (input._qs) input._qs.said('');
    if (more && more.clear) more.clear();
    paint();
    go();
  };
  var paint = function () {
    var busy = !!input.value.trim() || (selects || []).some(function (id) {
      var sel = typeof id === 'string' ? $(id) : id;
      return sel && sel.options && sel.options.length && sel.value !== sel.options[0].value;
    }) || !!(more && more.busy && more.busy());"""),
("""searchButtons($('tk-q'), function () { PAGE.tokens = 0; loadTokens(); }, ['tk-state', 'tk-kind']);""",
 """searchButtons($('tk-q'), function () { PAGE.tokens = 0; loadTokens(); }, ['tk-state', 'tk-kind'], null,
              {busy: function () { return !!TK_PICK; }, clear: function () { TK_PICK = ''; tkPicksMark(); }});"""),
("""function loadTokens() {
  var per = Number($('tk-per').value);""",
 """function loadTokens() {
  sbPaint('tk-q');
  var per = Number($('tk-per').value);"""),
("""function loadRequests() {
  var per = Number($('rq-per').value);""",
 """function loadRequests() {
  sbPaint('rq-q');
  var per = Number($('rq-per').value);"""),
("""function loadEvents() {
  var per = 100;""",
 """function loadEvents() {
  sbPaint('ev-q');
  var per = 100;"""),
("""function loadEnrolment() {
  var per = 100;""",
 """function loadEnrolment() {
  sbPaint('en-q');
  var per = 100;"""),
("""function loadMailq(quiet) {
  if (!$('mq-table')) return;""",
 """function loadMailq(quiet) {
  if (!$('mq-table')) return;
  sbPaint('mq-q');"""),
])

p = OUT / 'web/assets/otp.css'
s = p.read_text()
assert '.tk-sw{' not in s
s = s.replace('.btn.sb-clear{opacity:.55}\n', '', 1) if s.count('.btn.sb-clear{opacity:.55}\n') == 1 else s
assert '.btn.sb-clear{opacity' not in s
p.write_text(s + """
/* Tokens - the state's pills on one line (1.0.358), centred alike; the column as wide as they need. */
.tk-sw{display:flex;flex-wrap:nowrap;align-items:center;gap:4px;white-space:nowrap}
.tk-sw > .tag, .tk-sw > .tag.tk-flag{margin:0}
.tk-sw > .tag.tk-flag{display:inline-flex}
""")
print('p358 web ok')
