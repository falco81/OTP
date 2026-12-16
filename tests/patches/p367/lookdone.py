"""1.0.367: "Look now" done when the look is done, not 12 s after the click at the soonest.

A look of a few owners was over before the page first asked (2.5 s); the page, never having seen
it busy, then waited out its 12 s for a look that might not have begun. Each look now counts
itself when it ends, the click is told the count before it, and the page is done the moment the
count is past it. A node of before 1.0.367 (no count) is waited for as before."""
import os
P = os.environ.get('OTP_PARTS', '/home/claude/build/parts') + '/'
W = os.environ.get('OTP_WEB') + '/'


def sub(path, pairs):
    s = open(path, encoding='utf-8').read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, a[:80])
        s = s.replace(a, b)
    open(path, 'w', encoding='utf-8').write(s)


sub(P + '80_daemon.py', [
    ("    DIR_STATE_LOCK = threading.Lock()\n",
     "    DIR_STATE_LOCK = threading.Lock()\n"
     "    DIR_STATE_DONE = [0]        # looks ended since the start (1.0.367): \"Look now\" knows its own is over\n"),
    ("""        try:
            return self._dir_states(by, quiet, force)
        finally:
            self.DIR_STATE_LOCK.release()""",
     """        try:
            return self._dir_states(by, quiet, force)
        finally:
            self.DIR_STATE_DONE[0] += 1
            self.DIR_STATE_LOCK.release()"""),
])
sub(P + '90_api.py', [
    ("""        if h.d.DIR_STATE_LOCK.locked():
            return {'message': 'the accounts are being looked at already'}
        h.d.dir_states_later(by=s['name'], force=True)""",
     """        if h.d.DIR_STATE_LOCK.locked():
            return {'message': 'the accounts are being looked at already'}
        # The looks ended before this one (1.0.367): the page done once the count is past it.
        done_before = h.d.DIR_STATE_DONE[0] if hasattr(h.d, 'DIR_STATE_DONE') else None
        h.d.dir_states_later(by=s['name'], force=True)"""),
    ("""        return {'message': 'the accounts are being looked at - at most 10 a second, in the '
                           'background', 'busy': True}""",
     """        return {'message': 'the accounts are being looked at - at most 10 a second, in the '
                           'background', 'busy': True, 'done_before': done_before}"""),
    ("""            'dir_busy': h.d.DIR_STATE_LOCK.locked() if hasattr(h.d, 'DIR_STATE_LOCK') else False}""",
     """            'dir_busy': h.d.DIR_STATE_LOCK.locked() if hasattr(h.d, 'DIR_STATE_LOCK') else False,
            'dir_done': h.d.DIR_STATE_DONE[0] if hasattr(h.d, 'DIR_STATE_DONE') else None}"""),
])
sub(W + 'assets/admin.js', [
    ("""          tkDirWatch(true);
        }).catch(function (e) { look.disabled = false;""",
     """          tkDirWatch(true, x.done_before);
        }).catch(function (e) { look.disabled = false;"""),
    ("""function tkDirWatch(fresh) {
  if (TK_DIRW && !fresh) return;
  if (TK_DIRW) clearTimeout(TK_DIRW.t);
  var w = TK_DIRW = {from: Date.now(), seen: false, t: 0};""",
     """function tkDirWatch(fresh, before) {
  if (TK_DIRW && !fresh) return;
  if (TK_DIRW) clearTimeout(TK_DIRW.t);
  var w = TK_DIRW = {from: Date.now(), seen: false, t: 0, n: 0};""" ),
    ("""      if (d.dir_busy) w.seen = true;
      /* Not yet begun right after the click: a few seconds given before "not busy" means done. */
      if (!d.dir_busy && (w.seen || Date.now() - w.from > 12000)) {""",
     """      if (d.dir_busy) w.seen = true;
      /* Done the moment the server's count of looks ended is past the one before the click
         (1.0.367): a look of a few owners was over before the first ask, and the page waited 12 s.
         A node without the count: "not busy" after a few seconds, as before. */
      var counted = typeof before === 'number' && typeof d.dir_done === 'number';
      if (!d.dir_busy && (counted ? d.dir_done > before
                                  : (w.seen || Date.now() - w.from > 12000))) {"""),
    ("""      w.t = setTimeout(tick, 2500);
    }).catch(function (e) {
      if (TK_DIRW !== w) return;
      /* Not for ever (1.0.354)""",
     """      /* Asked soon at first (1.0.367): most looks are over within a few seconds. */
      w.n += 1;
      w.t = setTimeout(tick, w.n < 5 ? 700 : 2500);
    }).catch(function (e) {
      if (TK_DIRW !== w) return;
      /* Not for ever (1.0.354)"""),
    ("  w.t = setTimeout(tick, 1500);\n}", "  w.t = setTimeout(tick, 700);\n}"),
])
print('p367 lookdone ok')
