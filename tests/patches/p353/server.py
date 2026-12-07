"""1.0.353 (server, PARTS): the practice copy of the pages - Settings - Roles - Open as this role."""
import sys, pathlib, shutil
PARTS = pathlib.Path(sys.argv[1])
HERE = pathlib.Path(__file__).resolve().parent


def edit(name, pairs, base=PARTS):
    p = base / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


shutil.copyfile(HERE / '90v_preview.py', PARTS / '90v_preview.py')
edit('build.sh', [('parts/90d_dbagent.py parts/96_console.py', 'parts/90d_dbagent.py parts/90v_preview.py parts/96_console.py')],
     base=PARTS.parent)
# A window's questions are looks at a copy that is nobody's: answered while the nodes are apart too.
edit('87y_split.py', [("""              '/api/acme-push/', '/api/health', '/api/alerts', '/api/logs')""",
                       """              '/api/acme-push/', '/api/health', '/api/alerts', '/api/logs', '/api/preview')""")])
print('server 353 ok')
