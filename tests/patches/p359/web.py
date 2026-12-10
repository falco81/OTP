"""1.0.359 (web, OUTDIR): Tokens - the columns hold still. As it comes the list has widths of its own (shares of
the table, as a layout set by hand), so another filter, another page or a refresh never moves a column; a
layout somebody set by hand still wins, and putting it back as it comes gives these again."""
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


edit(OUT / 'web/assets/cols.js', [
("""function colsWidths(table, head, mine) {
  var widths = mine && mine.w;
  var cells = head.cells;
  if (!widths || !Object.keys(widths).length) {""",
 """var COLS_DEFAULT = {};     /* by the id around a table: its widths as it comes (1.0.359) */
function colsDefaultOf(table) {
  var at = table.parentNode && table.parentNode.closest ? table.parentNode.closest('[id]') : null;
  return (at && COLS_DEFAULT[at.id]) || null;
}
function colsWidths(table, head, mine) {
  var widths = mine && mine.w;
  var cells = head.cells;
  /* Nobody sized it: the widths the list comes with, where it has some (1.0.359) - a list whose
     columns followed what its rows held jumped at every filter and every page. */
  if (!widths || !Object.keys(widths).length) widths = colsDefaultOf(table);
  if (!widths || !Object.keys(widths).length) {"""),
])

edit(OUT / 'web/assets/admin.js', [
("""function loadTokens() {
  sbPaint('tk-q');""",
 """/* The token list as it comes (1.0.359): each column a width of its own - in pixels on a list
   1850 wide, kept as shares of whatever width it has - so nothing moves from one filter, page or
   refresh to the next. The state has room for itself and one flag of the directory. A layout
   somebody sets by hand takes its place. */
COLS_DEFAULT['tk-table'] = {'name': 215, 'state': 250, 'codes': 110, 'language': 90, 'made': 160,
  'by': 120, 'last used': 160, 'from': 180, 'recovery codes': 145, 'wrong': 80, 'note': 235, '#11': 115};
function loadTokens() {
  sbPaint('tk-q');"""),
])

p = OUT / 'web/assets/otp.css'
s = p.read_text()
a = ".tk-sw{display:flex;flex-wrap:nowrap;align-items:center;gap:4px;white-space:nowrap}"
assert s.count(a) == 1
s = s.replace(a, ".tk-sw{display:flex;flex-wrap:wrap;align-items:center;gap:4px}")
s = s.replace("/* Tokens - the state's pills on one line (1.0.358), centred alike; the column as wide as they need. */",
              "/* Tokens - the state's pills on a line, centred alike (1.0.358); a column of its own width since\n   1.0.359, so more than fit go on to a second line, still centred alike. */")
s += """
/* Tokens - the columns hold still (1.0.359): a window narrower than the list scrolls it sideways
   rather than squeezing it. */
#tk-table table.cols-set{min-width:1300px}
#tk-table table.cols-set .tk-nt .mono{overflow-wrap:anywhere}
"""
p.write_text(s)
print('p359 web ok')
