"""1.0.374 round 3: the console's keys - one sequence read at a time, a byte that is not UTF-8 no
longer waits for ever; the Settings screen kept when its reload comes back empty."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('96_console.py', [(
"""                r, _w, _x = select.select([fd], [], [], 0.05)
                if not r:
                    return 'esc'
                rest = os.read(fd, 8)
""",
"""                r, _w, _x = select.select([fd], [], [], 0.05)
                if not r:
                    return 'esc'
                # One sequence, not eight bytes (1.0.374): three PgDn held came in one read,
                # the key lost and '[6~' typed into the filter. Read to its end and no further.
                rest = os.read(fd, 1)
                while len(rest) < 8:
                    last = rest[-1:]
                    if len(rest) >= 2 and (last.isalpha() or last == b'~'):
                        break
                    if len(rest) == 1 and rest not in (b'[', b'O'):
                        break
                    r, _w, _x = select.select([fd], [], [], 0.05)
                    if not r:
                        break
                    rest += os.read(fd, 1)
"""), (
"""            except UnicodeDecodeError:
                more = ch
                while len(more) < 4:
                    more += os.read(fd, 1)
                    try:
                        return more.decode('utf-8')
                    except UnicodeDecodeError:
                        continue
                return ''""",
"""            except UnicodeDecodeError:
                # The rest of a letter, if it comes at once (1.0.374): a byte of Latin-2 waited
                # for ever here, and ate the Enter after it.
                more = ch
                while len(more) < 4:
                    r, _w, _x = select.select([fd], [], [], 0.05)
                    if not r:
                        return None
                    nxt = os.read(fd, 1)
                    if not nxt or not (0x80 <= nxt[0] <= 0xbf):
                        return None
                    more += nxt
                    try:
                        return more.decode('utf-8')
                    except UnicodeDecodeError:
                        continue
                return None"""), (
"""                    if not said_bad:
                        cur = rows[sel][1]['key']
                        rows = self._settings_rows()
                        sel = next((i for i, r in enumerate(rows)
                                    if r[0] == 'set' and r[1]['key'] == cur), sel)""",
"""                    if not said_bad:
                        cur = rows[sel][1]['key']
                        # Not read again (1.0.374): the old ones kept - an empty list ended the
                        # whole console on the next key.
                        rows = self._settings_rows() or rows
                        sel = next((i for i, r in enumerate(rows)
                                    if r[0] == 'set' and r[1]['key'] == cur), sel)"""),
])
print('console 374 ok')
