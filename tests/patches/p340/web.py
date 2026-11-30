"""1.0.340 (web, OUTDIR): Settings - Accounts: the groups and what each may do right under the
groups picked from the directory; Names from the directory says it renames too."""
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


ix = OUT / 'web/admin/index.php'
s = ix.read_text()
start = s.index('    <div class="card full">\n      <h2>The groups, and what each one may do</h2>')
end = s.index('      <div id="ag-groups" style="margin-top:14px"></div>\n    </div>\n', start)
end += len('      <div id="ag-groups" style="margin-top:14px"></div>\n    </div>\n')
card = s[start:end]
s = s[:start] + s[end:]
anchor = '    <div class="card full"><div id="sect-people"></div></div>\n'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + card)
a = ("title=\"Every token without its owner's name is given it from the directory of its realm - as an "
     "enrolment on the enrolment pages does.")
assert s.count(a) == 1
s = s.replace(a, "title=\"Every token is given its owner's name as the directory of its realm has it now - "
              "a name changed there is changed here too; one without a name gets it, as an enrolment "
              "on the enrolment pages does.")
ix.write_text(s)

edit(OUT / 'web/assets/admin.js', [
("""      toast(d.message, d.filled ? 'good' : '');
      if (typeof loadTokens === 'function') loadTokens();""",
 """      toast(d.message, (d.filled || d.renamed) ? 'good' : '');
      if (typeof loadTokens === 'function') loadTokens();"""),
])
