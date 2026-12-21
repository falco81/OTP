"""1.0.373 round 2: command line and database files."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts')


def sub(f, pairs):
    p = os.path.join(P, f)
    s = open(p).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(p, 'w').write(s)


# 1. A file whose path holds # ? or %: read as a URI, the path cut there, or another file opened.
s = open(os.path.join(P, '85_dbfiles.py')).read()
assert s.count("sqlite3.connect('file:%s?mode=ro' % path, uri=True)") == 2
s = s.replace("sqlite3.connect('file:%s?mode=ro' % path, uri=True)",
              "sqlite3.connect(sqlite_ro_uri(path), uri=True)")
s = s.replace("""def _peek_sqlite(path):""", """def sqlite_ro_uri(path):
    \"\"\"An SQLite file opened read-only by its own name (1.0.373): # ? and % in a path were
    read as a URI's own - the file not found, or another one opened.\"\"\"
    return Path(str(path)).resolve().as_uri() + '?mode=ro'


def _peek_sqlite(path):""", 1)
open(os.path.join(P, '85_dbfiles.py'), 'w').write(s)

# 2. --limit below 0: everything on SQLite, a traceback on PostgreSQL and MariaDB.
sub('95_cli.py', [(
"""    g.add_argument('--limit', type=int, default=40, metavar='N', help='how many rows [40]')""",
"""    g.add_argument('--limit', type=cli_count, default=40, metavar='N', help='how many rows [40]')"""),
(
"""def cli_ha(args, pal):""",
"""def cli_count(text):
    \"\"\"A number of rows: 0 or more (1.0.373).\"\"\"
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError('%s is not a whole number' % text)
    if n < 0:
        raise argparse.ArgumentTypeError('%d is below 0' % n)
    return n


def cli_ha(args, pal):"""),
# 3. An import where files were not taken said done with 0.
(
"""    if args.import_totpcgi:
        if not Path(args.import_totpcgi).is_dir():""",
"""    import_missed = 0
    if args.import_totpcgi:
        if not Path(args.import_totpcgi).is_dir():"""),
(
"""        store.add_event('import', 'totpcgi files imported from %s: %s' % (
            args.import_totpcgi, dict(n)), who=who)
        args.fill_names = True""",
"""        store.add_event('import', 'totpcgi files imported from %s: %s' % (
            args.import_totpcgi, dict(n)), who=who)
        args.fill_names = True
        # Some not taken: the names filled all the same, and 1 at the end (1.0.373) - a script
        # carried on as if every token had come over.
        import_missed = n.get('not', 0)"""),
(
"""                             got['trouble'])))
        return 0
""",
"""                             got['trouble'])))
        if import_missed:
            print(pal.warn_line('%d file(s) were not imported' % import_missed))
            return 1
        return 0
"""),
# 5. _ in a prefix is any one letter to LIKE.
(
"""                q = ("SELECT COUNT(*) FROM meta WHERE " + ' AND '.join(
                    "k NOT LIKE '%s%%'" % p for p in META_TRANSIENT))""",
"""                q = ("SELECT COUNT(*) FROM meta WHERE " + ' AND '.join(
                    "k NOT LIKE '%s%%' ESCAPE '!'" % like_pattern(p) for p in META_TRANSIENT))"""),
])
sub('20_db.py', [(
"""                        "k NOT LIKE '%s%%'" % p.replace("'", "") for p in META_TRANSIENT))""",
"""                        "k NOT LIKE '%s%%' ESCAPE '!'" % like_pattern(p.replace("'", ""))
                        for p in META_TRANSIENT))"""),
])
print('cli 373 ok')
