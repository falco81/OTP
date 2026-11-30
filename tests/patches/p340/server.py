"""1.0.340 (server, PARTS): Names from the directory on the Tokens tab takes the name as the
directory has it now - a name changed there was kept as it was, only tokens without one asked."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit(PARTS / '80_daemon.py', [
("""    def fill_names(self, names=None, limit=500, by='', quiet=False):""",
 """    def fill_names(self, names=None, limit=500, by='', quiet=False, refresh=False):"""),
("""        done = {'filled': 0, 'not_found': 0, 'no_directory': 0, 'trouble': 0}
        dead = set()
        if names is None:
""",
 """        done = {'filled': 0, 'renamed': 0, 'not_found': 0, 'no_directory': 0, 'trouble': 0}
        dead = set()
        had = {}
        if names is None and refresh:
            # Every token, its name as the directory has it now (1.0.340): asked by hand, a name
            # changed in the directory stayed as it was - only tokens without one were asked.
            rows = self.store.db.rows("SELECT name, display FROM tokens ORDER BY id LIMIT 5000")
            had = {r['name']: str(r.get('display') or '') for r in rows}
            names = [r['name'] for r in rows]
        if names is None:
"""),
("""            if self.store.db.run('UPDATE tokens SET display = ? WHERE name = ?',
                                 (str(entry['display'])[:300], name)):
                done['filled'] += 1
        if (done['filled'] or by) and not quiet:
""",
 """            now = str(entry['display'])[:300]
            if refresh and name in had:
                if had[name] == now:
                    continue
                if self.store.db.run('UPDATE tokens SET display = ? WHERE name = ? AND '
                                     "COALESCE(display, '') = ?", (now, name, had[name])):
                    done['renamed' if had[name] else 'filled'] += 1
                continue
            if self.store.db.run('UPDATE tokens SET display = ? WHERE name = ?',
                                 (now, name)):
                done['filled'] += 1
        if refresh and not quiet:
            self.store.add_event('tokens', 'names from the directory: %d token(s) given their '
                                 'owner\\'s name, %d renamed as the directory has it now, %d not found, '
                                 '%d with no directory, %d could not be asked'
                                 % (done['filled'], done['renamed'], done['not_found'],
                                    done['no_directory'], done['trouble']), who=by or None)
            return done
        if (done['filled'] or by) and not quiet:
"""),
])

edit(PARTS / '90_api.py', [
("""        got = h.d.fill_names(by=who)
        return dict(got, message='%d token(s) given their owner\\'s name; %d not found in the '
                    'directory, %d with no directory to ask, %d could not be asked'
                    % (got['filled'], got['not_found'], got['no_directory'], got['trouble']))
""",
 """        got = h.d.fill_names(by=who, refresh=True)
        return dict(got, message='%d token(s) given their owner\\'s name, %d renamed as the '
                    'directory has it now; %d not found in the directory, %d with no directory to '
                    'ask, %d could not be asked'
                    % (got['filled'], got['renamed'], got['not_found'], got['no_directory'],
                       got['trouble']))
"""),
])
