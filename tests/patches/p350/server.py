"""1.0.350 (server, PARTS): fixes found by the run under heavy load."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = PARTS / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


# ---- 1. a new realm of a name taken: said, not a 500 (as clients and directories) ----
edit('50_storage.py', [
("""        if ident and not old:
            raise ValueError('that realm was taken away meanwhile - open it again')
""",
 """        if ident and not old:
            raise ValueError('that realm was taken away meanwhile - open it again')
        # A name taken (1.0.350): the database's own refusal was a 500 - "the API broke".
        # A realm being taken into this one may give its name up.
        clash = self.db.row('SELECT id, name FROM realms WHERE LOWER(name) = ?', (name.lower(),))
        if clash and (not old or clash['id'] != old['id']) and \\
                clash['name'].lower() not in [str(x).lower() for x in absorb or []]:
            raise ValueError('there is a realm called %s already' % name)
"""),
])

# ---- 2. a right directory password gives back its own count, not the newest one ----
edit('65_codes.py', [
("""def node_key_add(store, prefix, name, keep, most=None, limit=None, streak=None):""",
 """def node_key_add(store, prefix, name, keep, most=None, limit=None, streak=None, got=None):"""),
("""            try:
                store.db.run('INSERT INTO meta (k, v) VALUES (?, ?)', (k, new))
                return _node_key_recount(store, prefix, name, k, t, keep, limit, streak)
            except Exception:                           # noqa: BLE001
                continue
        if store.db.run('UPDATE meta SET v = ? WHERE k = ? AND v = ?', (new, k, raw)):
            return _node_key_recount(store, prefix, name, k, t, keep, limit, streak)
    return False""",
 """            try:
                store.db.run('INSERT INTO meta (k, v) VALUES (?, ?)', (k, new))
            except Exception:                           # noqa: BLE001
                continue
        elif not store.db.run('UPDATE meta SET v = ? WHERE k = ? AND v = ?', (new, k, raw)):
            continue
        done = _node_key_recount(store, prefix, name, k, t, keep, limit, streak)
        # Its own time told (1.0.350): given back later, that one is taken out - not the newest.
        if done and got is not None:
            got.append(t)
        return done
    return False"""),
])
edit('90_api.py', [
("""    if not node_key_add(h.store, 'adpw', who, span * (most + 1), limit=most, streak=span):""",
 """    got = []
    if not node_key_add(h.store, 'adpw', who, span * (most + 1), limit=most, streak=span, got=got):"""),
("""        raise ApiError(429, 'too many wrong passwords for this name: try again in %d min' % wait)
    return who


def dir_pw_done(h, held, wrong):
    \"\"\"The place given back when the password was right (or the directory not reached).\"\"\"
    if held and not wrong:
        try:
            node_key_give_back(h.store, 'adpw', held)""",
 """        raise ApiError(429, 'too many wrong passwords for this name: try again in %d min' % wait)
    return DirPwHeld(who, got[0] if got else None)


class DirPwHeld(str):
    \"\"\"The name a place is held for, and the time it was held at (1.0.350): a right password
    gave back the NEWEST time of the name - with sign-ins at once, another's wrong password,
    which then never counted.\"\"\"

    def __new__(cls, who, at=None):
        self = str.__new__(cls, who)
        self.at = at
        return self


def dir_pw_done(h, held, wrong):
    \"\"\"The place given back when the password was right (or the directory not reached).\"\"\"
    if held and not wrong:
        try:
            node_key_give_back(h.store, 'adpw', str(held), getattr(held, 'at', None))"""),
])

print('p350 server ok')
