"""1.0.373 round 2: the root helper - sshd's trial put back by one hand at a time,
a reload that failed said, dnf needs-restarting that hangs or is missing."""
import os, sys
F = sys.argv[1]


def sub(pairs):
    s = open(F).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (n, a[:80])
        s = s.replace(a, b)
    open(F, 'w').write(s)


sub([(
"""def sshd_put_back(why='not kept in time'):
    \"\"\"What was there before the change on trial, back.\"\"\"
    t = sshd_trial_read()""",
"""SSHD_LOCK = os.environ.get('OTP_SSHD_LOCK', '/run/otp-sshd.lock')
_SSHD_HELD = [0, None]


class sshd_one_hand(object):
    \"\"\"sshd changed by one hand at a time (1.0.373): the timer of a trial, the helper served
    after a restart and an asked change each put files back or in - two at once left a mix of
    both, and the trial's state dropped by one under the other's feet. Taken again inside, it
    is the same hand.\"\"\"

    def __enter__(self):
        if _SSHD_HELD[0] == 0:
            import fcntl
            try:
                fd = os.open(SSHD_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            except OSError:
                fd = None
            if fd is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            _SSHD_HELD[1] = fd
        _SSHD_HELD[0] += 1
        return self

    def __exit__(self, *a):
        _SSHD_HELD[0] -= 1
        if _SSHD_HELD[0] == 0 and _SSHD_HELD[1] is not None:
            try:
                os.close(_SSHD_HELD[1])
            finally:
                _SSHD_HELD[1] = None
        return False


def sshd_put_back(why='not kept in time'):
    \"\"\"What was there before the change on trial, back.\"\"\"
    with sshd_one_hand():
        return _sshd_put_back(why)


def _sshd_put_back(why):
    t = sshd_trial_read()"""), (
"""    try:
        sshd_reload()
    except Refused:
        pass
    _drop(SSHD_STATE)
    write_here('sshd-back.json', json.dumps({'at': time.time(), 'hash': t.get('hash'),
                                             'why': why}))
    return True""",
"""    reloaded = ''
    try:
        sshd_reload()
    except Refused as e:
        # The files are back, sshd still runs with the trial's (1.0.373): said, not passed over.
        reloaded = str(e)[:300]
    _drop(SSHD_STATE)
    write_here('sshd-back.json', json.dumps({'at': time.time(), 'hash': t.get('hash'),
                                             'why': why + ('; but sshd did not take the old files '
                                                           'in again: %s' % reloaded if reloaded
                                                           else ''),
                                             'reload_failed': reloaded}))
    return True"""), (
"""def sshd_do(r):
    do = r.get('do')""",
"""def sshd_do(r):
    with sshd_one_hand():
        return _sshd_do(r)


def _sshd_do(r):
    do = r.get('do')"""), (
"""        nr = subprocess.run(['dnf', 'needs-restarting', '-r'], capture_output=True,
                            text=True, env=env, timeout=300)""",
"""        try:
            nr = subprocess.run(['dnf', 'needs-restarting', '-r'], capture_output=True,
                                text=True, env=env, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            # dnf not there, or hung on a lock for five minutes (1.0.373): the update is done,
            # and whether to restart is not known - said, and not restarted, not failed.
            if say:
                say('whether a restart is needed could not be asked of dnf: %s' % str(e)[:200])
            return False"""),
])
print('helper 373 ok')
