"""1.0.369: otp --radtest names its own request. It named the last row of the log, and the
server writes a request's row a moment after it answers: now and then the row of the request
before - "every step of it: otp --request N" showed somebody else's. It waits (2 s at most)
for a row newer than the newest before it asked; none, the last row as before."""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts')
p = os.path.join(P, '95_cli.py'); s = open(p).read()
a = """        print(pal.dim('Sent Access-Request to %s:%d, User-Name = "%s", User-Password = "******"'
                      % (server, port, user)))

        def told(said, ok=False):"""
b = """        try:
            # The newest row before it asks (1.0.369): its own is the one after it.
            asked_after = int((store.db.row('SELECT id FROM radius_log ORDER BY id DESC LIMIT 1')
                               or {}).get('id') or 0)
        except Exception:                               # noqa: BLE001
            asked_after = None
        print(pal.dim('Sent Access-Request to %s:%d, User-Name = "%s", User-Password = "******"'
                      % (server, port, user)))

        def told(said, ok=False):"""
assert s.count(a) == 1, 'radtest send'
s = s.replace(a, b, 1)
a = """        row = store.db.row('SELECT id FROM radius_log ORDER BY id DESC LIMIT 1')
        if row and server in ('127.0.0.1', 'localhost', '::1'):
            print(pal.dim('  every step of it: otp --request %d' % row['id']))"""
b = """        row = store.db.row('SELECT id FROM radius_log ORDER BY id DESC LIMIT 1')
        if asked_after is not None and server in ('127.0.0.1', 'localhost', '::1'):
            # Written a moment after the answer (1.0.369): waited for, 2 s at most.
            until = time.time() + 2
            while (not row or int(row['id']) <= asked_after) and time.time() < until:
                time.sleep(0.1)
                row = store.db.row('SELECT id FROM radius_log ORDER BY id DESC LIMIT 1')
        if row and server in ('127.0.0.1', 'localhost', '::1'):
            print(pal.dim('  every step of it: otp --request %d' % row['id']))"""
assert s.count(a) == 1, 'radtest row'
s = s.replace(a, b, 1)
open(p, 'w').write(s)
print('radtest 369 ok')
