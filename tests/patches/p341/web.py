"""1.0.341 (web, OUTDIR): a check beside the backup (this machine's nightly copy) shown as such."""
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


edit(OUT / 'web/assets/admin.js', [
("""      row.appendChild(el('span', 'dot ' + (k.ok ? 'ok' : 'bad')));
      row.appendChild(el('span', '', k.what));
      if (k.said) row.appendChild(noI18n(el('span', 'muted small', '- ' + k.said)));""",
 """      /* Beside the backup, not part of it (1.0.341): this machine's nightly copy - a bad one a
         warning, never what makes the backup not good. */
      row.appendChild(el('span', 'dot ' + (k.ok ? 'ok' : (k.aside ? 'warn' : 'bad'))));
      row.appendChild(el('span', '', k.what));
      if (k.said) row.appendChild(noI18n(el('span', 'muted small', '- ' + k.said)));
      if (k.aside) row.appendChild(el('span', 'muted small', '(this machine\\'s, not part of the backup)'));"""),
])
