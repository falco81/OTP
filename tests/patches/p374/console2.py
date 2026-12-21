"""1.0.374: the byte after a Latin-2 one kept for the next key, not eaten (the Enter was)."""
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
"""            r, _w, _x = select.select([fd], [], [], wait)
            if not r:
                return None
            ch = os.read(fd, 1)
            if ch == b'\\x1b':""",
"""            back = getattr(self, '_back', b'')
            if back:
                # Read past a byte that was not UTF-8 (1.0.374): its key now.
                self._back = b''
                ch = back
            else:
                r, _w, _x = select.select([fd], [], [], wait)
                if not r:
                    return None
                ch = os.read(fd, 1)
            if ch == b'\\x1b':"""), (
"""                    nxt = os.read(fd, 1)
                    if not nxt or not (0x80 <= nxt[0] <= 0xbf):
                        return None""",
"""                    nxt = os.read(fd, 1)
                    if not nxt or not (0x80 <= nxt[0] <= 0xbf):
                        self._back = nxt or b''       # the next key's, not eaten
                        return None""")])
print('console2 374 ok')
