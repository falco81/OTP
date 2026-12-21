"""1.0.373 round 2: alerts and what goes out - the cap of wrong directory passwords per person kept
its own time again; a 'right again' trap that did not go is sent again; traps in English always and
cut to 255 bytes; the SIEM keeps the lines of a collector away a moment; the last errors of
replication said."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('65_codes.py', [
    ("""                try:
                    got = [float(x) for x in json.loads(r['v'] or '[]') if t - float(x) < keep]
                except (ValueError, TypeError):
                    continue
                others += len(got)
                theirs += got""",
     """                try:
                    # not `got` (1.0.373): that is the caller's list, where its own time is told
                    there = [float(x) for x in json.loads(r['v'] or '[]') if t - float(x) < keep]
                except (ValueError, TypeError):
                    continue
                others += len(there)
                theirs += there"""),
])

sub('90s_snmp.py', [
    ("""            got = ag.trap(1, [('str', k), ('str', p.get('level') or ''),
                              ('str', str(p.get('title') or '')[:255]),
                              ('str', str(p.get('said') or '')[:255]), ('str', node_name())])""",
     """            got = ag.trap(1, [('str', k), ('str', p.get('level') or ''),
                              ('str', snmp_cut(p.get('title'))),
                              ('str', snmp_cut(p.get('said'))), ('str', node_name())])"""),
    ("""        p = known.pop(k)
        changed = True
        if p.get('sent'):
            ag.trap(2, [('str', k), ('str', 'ok'), ('str', 'right again'), ('str', ''),
                        ('str', node_name())])""",
     """        p = known[k]
        changed = True
        if p.get('sent'):
            got = ag.trap(2, [('str', k), ('str', 'ok'), ('str', 'right again'), ('str', ''),
                              ('str', node_name())]) or {}
            if got and not all(v == 'sent' for v in got.values()) and \\
                    int(p.get('clear_tries') or 0) < SNMP_CLEAR_TRIES:
                # Not gone (1.0.373): the manager kept the alarm for good - sent again next time.
                p['clear_tries'] = int(p.get('clear_tries') or 0) + 1
                continue
        known.pop(k, None)"""),
    ("""                 (B + (5, 3, 1, 4, i), 'str', str(p.get('title') or '')[:255]),
                 (B + (5, 3, 1, 5, i), 'str', str(p.get('said') or '')[:255])]""",
     """                 (B + (5, 3, 1, 4, i), 'str', snmp_cut(p.get('title'))),
                 (B + (5, 3, 1, 5, i), 'str', snmp_cut(p.get('said')))]"""),
    ("""def snmp_view(store):""",
     """SNMP_CLEAR_TRIES = 60


def snmp_cut(s, n=255):
    \"\"\"A DisplayString: 255 bytes at most (1.0.373) - 255 letters of Czech were up to 510 bytes, and a
    strict manager threw the trap away.\"\"\"
    return str(s or '').encode('utf-8')[:n].decode('utf-8', 'ignore')


def snmp_view(store):"""),
])

sub('88z_alerts.py', [
    ("""                    snmp_traps_tick(daemon, cur if cur is not None else
                                    alert_problems(store, 'en'))""",
     """                    # in English always (1.0.373): the mails' language changed the traps'
                    snmp_traps_tick(daemon, alert_problems(store, 'en'))"""),
])

sub('60s_siem.py', [
    ("""        self.down = {}
        self.dropped = 0""",
     """        self.down = {}
        self.dropped = 0
        self.held = {}              # key: the lines of a collector away a moment (1.0.373)"""),
    ("""                until = self.down.get(key, 0.0)
                if time.time() < until:
                    # Counted (1.0.206): thrown away without a word, the metrics
                    # said nothing was lost while events and sign-ins were.
                    self.dropped += 1
                    return 'not reachable - tried again at %s' % time.strftime(
                        '%H:%M:%S', time.localtime(until))
                # RFC 5425 / 6587: a length and a space before each message.
                data = b'%d ' % len(raw) + raw""",
     """                until = self.down.get(key, 0.0)
                if time.time() < until:
                    # Kept, not thrown away (1.0.373): a collector restarting a few seconds lost
                    # 30 s of sign-ins. Thrown away (and counted) only beyond SIEM_HELD lines.
                    self._hold(key, raw)
                    return 'not reachable - tried again at %s' % time.strftime(
                        '%H:%M:%S', time.localtime(until))
                # RFC 5425 / 6587: a length and a space before each message - those kept first.
                held = list(self.held.get(key) or [])
                data = b''.join(b'%d ' % len(x) + x for x in held + [raw])"""),
    ("""                        if attempt == 2:
                            raise
            self.sent[key] += 1""",
     """                        if attempt == 2:
                            raise
                if held:
                    self.held.pop(key, None)
                    self.sent[key] += len(held)
            self.sent[key] += 1"""),
    ("""            if proto != 'udp':
                self.down[key] = time.time() + 30
                self.conns.pop(target, None)
            return said""",
     """            if proto != 'udp':
                self.down[key] = time.time() + 30
                self.conns.pop(target, None)
                if raw not in (self.held.get(key) or []):
                    self._hold(key, raw)
            return said

    def _hold(self, key, raw):
        q = self.held.setdefault(key, [])
        q.append(raw)
        if len(q) > SIEM_HELD:
            del q[:len(q) - SIEM_HELD]
            self.dropped += 1"""),
])
s = open(P + '60s_siem.py').read()
if 'SIEM_HELD = ' not in s:
    i = s.index('\nclass ')
    s = s[:i] + '\nSIEM_HELD = 5000             # lines kept per collector while it is away (1.0.373)\n' + s[i:]
    open(P + '60s_siem.py', 'w').write(s)

sub('88w_web.py', [
    ("""        if was is not None and errs > was:
            # Said at once, then at most every 30 min with what came meanwhile (1.0.370): an error
            # that comes back every 5 s wrote 17 000 lines in a day and hid everything else.
            HA_SEEN['errnew:' + name] = HA_SEEN.get('errnew:' + name, 0) + errs - was
            if time.time() - fnum(HA_SEEN.get('errsaid:' + name)) >= REPL_ERR_EVENT_EVERY_S:""",
     """        if was is not None and errs > was:
            # Said at once, then at most every 30 min with what came meanwhile (1.0.370): an error
            # that comes back every 5 s wrote 17 000 lines in a day and hid everything else.
            HA_SEEN['errnew:' + name] = HA_SEEN.get('errnew:' + name, 0) + errs - was
        # ...and what came last said too, once its 30 min are over (1.0.373): a burst that then
        # stopped was said as "1 new error" and the rest never.
        if HA_SEEN.get('errnew:' + name):
            if time.time() - fnum(HA_SEEN.get('errsaid:' + name)) >= REPL_ERR_EVENT_EVERY_S:"""),
])
print('alerts 373 ok')
