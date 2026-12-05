"""1.0.347 (web, OUTDIR): Tokens - the ready-made filters folded away behind a Filters button, the boxes
to choose rows by shown with them; a filter in use said under the bar while they are folded."""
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


A = OUT / 'web/assets/admin.js'
C = OUT / 'web/assets/otp.css'
K = OUT / 'web/assets/core.js'

# a funnel: filters
edit(K, [("""  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',""",
          """  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  /* A funnel: filters (1.0.347). */
  filter: '<path d="M3 5h18l-7 8.5V19l-4 2v-7.5z"/>',""")])

edit(A, [
# the button, the line saying the filter in use, folded as last time (folded the first time)
("""  card.insertBefore(picks, table);
  card.insertBefore(sel, table);
  var fb = card.querySelector('.filterbar');
  if (fb) {""",
 """  /* Folded away until asked for (1.0.347): the filters, and the boxes to choose rows by with them. */
  var said = el('div', 'tk-fsaid');
  said.id = 'tk-fsaid';
  said.hidden = true;
  card.insertBefore(said, table);
  card.insertBefore(picks, table);
  card.insertBefore(sel, table);
  var fb = card.querySelector('.filterbar');
  if (fb) {
    var fbtn = el('button', 'btn cmd tk-fbtn');
    fbtn.type = 'button';
    fbtn.id = 'tk-fbtn';
    fbtn.innerHTML = iconMarkup('filter', 16);
    fbtn.appendChild(el('span', 'tk-fbtn-w', 'Filters'));
    fbtn.appendChild(noI18n(el('span', 'tk-fbtn-n')));
    fbtn.appendChild(el('span', 'tk-fbtn-chev'));
    fbtn.title = 'The ready-made filters and what the directory says of the owners - and the boxes to choose many tokens by';
    fbtn.setAttribute('aria-controls', 'tk-picks');
    fbtn.onclick = function () { tkFiltersOpen(!TK_FOPEN); };
    /* after the search box - or the box it is wrapped in */
    var at = $('tk-q');
    while (at && at.parentNode !== fb) at = at.parentNode;
    fb.insertBefore(fbtn, at ? at.nextSibling : fb.firstChild);
  }
  var keep = '0';
  try { keep = localStorage.getItem('otp-tk-filters') || '0'; } catch (e) { }
  tkFiltersOpen(keep === '1', true);
  if (fb) {"""),
# each time a filter is picked: the button and the line said again
("""function tkPicksMark() {
  var host = $('tk-picks');
  if (!host) return;""",
 """/* ---- the filters folded away (1.0.347) ----------------------------------- */
var TK_FOPEN = false;
function tkFiltersOpen(on, first) {
  TK_FOPEN = !!on;
  if (!first) { try { localStorage.setItem('otp-tk-filters', TK_FOPEN ? '1' : '0'); } catch (e) { } }
  var tab = $('tab-tokens');
  if (tab) tab.classList.toggle('tk-fshut', !TK_FOPEN);
  var p = $('tk-picks');
  if (p) p.hidden = !TK_FOPEN;
  var b = $('tk-fbtn');
  if (b) {
    b.classList.toggle('open', TK_FOPEN);
    b.setAttribute('aria-expanded', TK_FOPEN ? 'true' : 'false');
  }
  if (TK_FOPEN && !first) tkDrawPicks(false);
  tkFiltersSaid();
}
/* The filter in use: a number on the button, and - folded - a line under the bar to take it away by. */
function tkFiltersSaid() {
  var b = $('tk-fbtn');
  if (b) {
    var n = b.querySelector('.tk-fbtn-n');
    if (n) { n.textContent = TK_PICK ? '1' : ''; n.hidden = !TK_PICK; }
    b.classList.toggle('on', !!TK_PICK);
  }
  var s = $('tk-fsaid');
  if (!s) return;
  clear(s);
  var p = TK_PICK && TK_PICKS.concat(TK_DIRPICKS).filter(function (x) { return x.k === TK_PICK; })[0];
  s.hidden = TK_FOPEN || !p;
  if (!p) return;
  var c = el('span', 'tk-fchip ' + (p.sev || ''));
  c.innerHTML = iconMarkup(p.icon, 13);
  c.appendChild(el('span', 'tk-fchip-l', 'Filter:'));
  c.appendChild(el('b', '', p.words));
  var x = el('button', 'tk-fchip-x');
  x.type = 'button';
  x.innerHTML = iconMarkup('close', 11);
  x.title = 'Take the filter away - every token again';
  x.setAttribute('aria-label', 'Take the filter away');
  x.onclick = function () {
    TK_PICK = '';
    PAGE.tokens = 0;
    tkPicksMark();
    loadTokens();
  };
  c.appendChild(x);
  s.appendChild(c);
}

function tkPicksMark() {
  tkFiltersSaid();
  var host = $('tk-picks');
  if (!host) return;"""),
# the boxes: shown with the filters, or while something is chosen (a row chosen from its menu)
("""function tkRefreshMarks() {
  var host = $('tk-table');""",
 """function tkRefreshMarks() {
  var tab = $('tab-tokens');
  if (tab) tab.classList.toggle('tk-chosen', Object.keys(TK_SEL).length > 0);      /* (1.0.347) */
  var host = $('tk-table');"""),
])

edit(C, [("""thead th input.tk-cb-all{margin-right:10px}""",
          """thead th input.tk-cb-all{margin-right:10px}
/* The filters folded away (1.0.347): the button, the filter in use said under the bar, the boxes
   to choose rows by only with the filters open - or while something is chosen. */
.tk-fbtn{display:inline-flex;align-items:center;gap:6px}
.tk-fbtn.open{border-color:var(--info);background:var(--panel2)}
.tk-fbtn-n{display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;padding:0 5px;
  border-radius:9px;background:var(--info);color:#0d1117;font-size:11px;font-weight:700}
.tk-fbtn-n[hidden]{display:none}
.tk-fbtn-chev{width:0;height:0;border-left:4px solid transparent;border-right:4px solid transparent;
  border-top:5px solid currentColor;opacity:.7;transition:transform .2s;margin-left:2px}
.tk-fbtn.open .tk-fbtn-chev{transform:rotate(180deg)}
.tk-fsaid{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0 2px}
.tk-fsaid[hidden]{display:none}
.tk-fchip{display:inline-flex;align-items:center;gap:6px;padding:3px 5px 3px 10px;border-radius:999px;font-size:12.5px;
  background:rgba(88,166,255,.12);border:1px solid rgba(88,166,255,.45);color:var(--tx)}
.tk-fchip-l{color:var(--tx-dim)}
.tk-fchip b{font-weight:600}
.tk-fchip-x{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border-radius:50%;
  border:0;background:rgba(255,255,255,.08);color:inherit;cursor:pointer;padding:0}
.tk-fchip-x:hover{background:rgba(255,255,255,.18)}
#tab-tokens.tk-fshut:not(.tk-chosen) input.tk-cb{display:none}
.tk-picks[hidden]{display:none}""")])
print('p347 web ok')
