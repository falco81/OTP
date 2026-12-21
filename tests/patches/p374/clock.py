"""1.0.374 round 3: the clock guard - this node's row dated when written, not when the look began;
time servers that stopped answering asked every 30 s, not at every 5 s step."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('87z_clock.py', [(
"""    mark = time.monotonic() if now is None else now
    now = time.time() if now is None else now
    if not clock_engaged():""",
"""    mark = time.monotonic() if now is None else now
    given = now is not None
    now = time.time() if now is None else now
    if not clock_engaged():"""),
(
"""    elif time.monotonic() - CLOCK['ref_mono'] > CLOCK_REF_EVERY_S or not CLOCK['ref_mono'] or \\
            clock_stepped() or CLOCK.pop('measure_now', False):""",
"""    elif (time.monotonic() - CLOCK['ref_mono'] > CLOCK_REF_EVERY_S or not CLOCK['ref_mono'] or
          clock_stepped() or CLOCK.pop('measure_now', False)) and \\
            not (CLOCK['ref_err'] and CLOCK['ref'] is not None and not clock_stepped() and
                 0 <= time.monotonic() - CLOCK.get('ref_tried', -1e12) < CLOCK_REF_RETRY_S):
        # Servers that did not answer just now, the last measurement kept: asked again in
        # 30 s (1.0.374), not at every step - 3 s a server each 5 s step held the row back."""),
(
"""        try:
            store.set_meta('clock:state:' + node_name(), json.dumps(clock_state_here(now)))
        except Exception:                               # noqa: BLE001
            pass


def clock_state_here(now=None):""",
"""        try:
            # Dated when written (1.0.374): dated when the look began, after 15 s of servers
            # that did not answer it was 35 s old before the next - stale to the other node.
            store.set_meta('clock:state:' + node_name(),
                           json.dumps(clock_state_here(now if given else time.time())))
        except Exception:                               # noqa: BLE001
            pass


CLOCK_REF_RETRY_S = 30.0


def clock_state_here(now=None):"""),
])
print('clock 374 ok')
