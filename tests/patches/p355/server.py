"""1.0.355 (server, PARTS): a realm saved under the name of a realm it takes into itself - meant to be
allowed (1.0.350), refused all the same ("there is a realm called corp already"); let through, the row
written before the other's was taken away met the database's own refusal (a 500)."""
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


edit('50_storage.py', [
("""            if old and other['id'] == old['id']:
                continue
            if other['name'].lower() == name.lower():
                raise ValueError('there is a realm called %s already' % name)""",
 """            if old and other['id'] == old['id']:
                continue
            # One taken into this one gives its name up (1.0.355): the check above lets it, this
            # one refused it all the same.
            if other['name'].lower() == name.lower() and \\
                    other['name'].lower() not in [str(x).lower() for x in absorb or []]:
                raise ValueError('there is a realm called %s already' % name)"""),
("""        with self.lock:
            if old:
                self.db.update('realms', old['id'], row)
                ident = old['id']
                if old.get('name') and row.get('name') and old['name'] != row['name']:
                    # The clients that may use it, told its new name (1.0.36).
                    self._client_realms_rename(old['name'], row['name'])
            else:
                row['created'] = time.time()
                ident = self.db.insert('realms', row)
            for other in taken:
                self._client_realms_rename(other['name'], name)
                self.db.run('DELETE FROM realms WHERE id = ?', (int(other['id']),))
            self._realms = None""",
 """        with self.lock, self.db.transaction():
            # Those taken in gone first, all of it at once (1.0.355): its name written while
            # another still had it was the database's own refusal, and a fault between the
            # writes left half of it done.
            for other in taken:
                self.db.run('DELETE FROM realms WHERE id = ?', (int(other['id']),))
            if old:
                self.db.update('realms', old['id'], row)
                ident = old['id']
                if old.get('name') and row.get('name') and old['name'] != row['name']:
                    # The clients that may use it, told its new name (1.0.36).
                    self._client_realms_rename(old['name'], row['name'])
            else:
                row['created'] = time.time()
                ident = self.db.insert('realms', row)
            for other in taken:
                self._client_realms_rename(other['name'], name)
        self._realms = None"""),
])
print('p355 server ok')


# A repeat of a request coming the moment its answer went (1.0.355): the answer was kept for repeats only
# after it was sent - a NAS quick enough with its repeat found the request "still being answered" and got
# nothing (seen on loopback, once in a few dozen runs). Kept first, then sent.
edit('70_radius_server.py', [
("""        if reply and not getattr(reply, 'sent', False):
            try:
                sock.sendto(reply, peer)
            except OSError as e:
                log_sparing('radius-send:%s' % ip, 'the answer to %s could not be sent: %s' % (ip, e),
                            'warn', every=300)   # one line a place in 5 min (1.0.265), not one a reply
        if window:
            with self.seen_lock:
                # A refusal still waiting out its delay is not handed to a
                # repeat of the request either (1.0.36): it would have skipped
                # the wait.
                if reply is None and pkt.code == ACCESS_REQUEST:
                    # Left unanswered (no database, 1.0.59): the NAS's repeat
                    # is tried again, not swallowed as "repeated".
                    seen.pop(key, None)
                elif key in seen:
                    seen[key] = (arrived, bytes(reply) if reply else None,
                                      getattr(reply, 'late_until', 0))
""",
 """        # Kept for a repeat before it is sent (1.0.355), not after: a repeat coming in between found
        # the request "still being answered" and got nothing.
        if window:
            with self.seen_lock:
                # A refusal still waiting out its delay is not handed to a
                # repeat of the request either (1.0.36): it would have skipped
                # the wait.
                if reply is None and pkt.code == ACCESS_REQUEST:
                    # Left unanswered (no database, 1.0.59): the NAS's repeat
                    # is tried again, not swallowed as "repeated".
                    seen.pop(key, None)
                elif key in seen:
                    seen[key] = (arrived, bytes(reply) if reply else None,
                                      getattr(reply, 'late_until', 0))
        if reply and not getattr(reply, 'sent', False):
            try:
                sock.sendto(reply, peer)
            except OSError as e:
                log_sparing('radius-send:%s' % ip, 'the answer to %s could not be sent: %s' % (ip, e),
                            'warn', every=300)   # one line a place in 5 min (1.0.265), not one a reply
"""),
("""        else:
            try:
                if sock is not None:
                    sock.sendto(bytes(reply), peer)
            except OSError as e:
                log_sparing('radius-send:%s' % ip, 'the answer to %s could not be sent: %s' % (ip, e),
                            'warn', every=300)   # one line a place in 5 min (1.0.265), not one a reply
            if remember is not None:
                remember(bytes(reply))
""",
 """        else:
            # Kept before it is sent (1.0.355): kept after, a repeat quick enough came in between and
            # got nothing.
            if remember is not None:
                remember(bytes(reply))
            try:
                if sock is not None:
                    sock.sendto(bytes(reply), peer)
            except OSError as e:
                log_sparing('radius-send:%s' % ip, 'the answer to %s could not be sent: %s' % (ip, e),
                            'warn', every=300)   # one line a place in 5 min (1.0.265), not one a reply
"""),
])
