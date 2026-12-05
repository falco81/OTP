# ---- RADIUS: guessing from one place held back (1.0.137) -----------------------------
# Every token counts its own wrong codes and locks itself (lockout_after), and
# that is all there was: from one place - one address behind the VPN - a
# guesser could try every user's code a few times a day, or lock every token
# out on purpose. Switched on (radius_guard), the place each request comes
# from is counted too: the Calling-Station-Id the VPN sends (the address the
# person connects from; a MAC address on Wi-Fi). Too many refusals from one
# place in the window - or too many different names refused from it - and the
# place is blocked for a while: its requests are refused at once, nothing of
# them checked, so they neither guess further nor count against anybody's
# token. Counted in each node's memory, as the pages' sign-ins are, and shown
# with them (Settings - Sign-in protection), each cleared by hand or all.
GUARD_KIND = 'radius-src'
# Refusals that are this server's trouble, not somebody's guess: never counted.
GUARD_NOT_GUESSES = ('gone away', 'could not decide', 'cannot be built', 'is not set up',
                     'cannot be sent', 'does not decode', 'too many codes sent',
                     'has no directory', 'nowhere to send', 'too many answers at once',
                     'longer than a RADIUS packet', 'no realm takes', 'may not use the realm',
                     'carries no', 'already been used', 'could not be asked',
                     # The account's own state in the directory, refused before any
                     # password or code is looked at (1.0.207): a disabled account's
                     # VPN reconnecting blocked everybody behind the same address.
                     'is disabled in the directory', 'has expired in the directory',
                     'the account may not sign in', 'more than one account in',
                     # This server's own trouble (1.0.255): a token whose key this node
                     # cannot open, a directory that could not say whether a name is
                     # another account, a second window that ran out or was answered on
                     # the other node - none of them a code tried, all of them counted.
                     'cannot be opened on this machine', 'could not say whether',
                     'asked for too long ago',
                     # 1.0.262: a second window answered in the minute after it ran out, and
                     # a recovery code while the servers are apart - neither a guess
                     'the code ran out', 'cannot be used while the two servers',
                     # a suffix added to a name that had one (1.0.265): no guess either
                     'more than one @',
                     # this node's own limit of requests at the directory (1.0.265)
                     'this node is busy',
                     # nothing typed (1.0.348): a client asking first with no password guesses nothing
                     'the password is empty')


def guard_on():
    return bool(CONFIG.get('radius_guard'))


def guard_source(w):
    """Where a request comes from, as the VPN says it: an address (IPv6 by its
    /64 - one machine's to choose from), or what else it sends (a MAC)."""
    raw = str((w or {}).get('Calling-Station-Id') or '').strip()
    if not raw:
        return ''
    # An address with its port (1.0.139): 203.0.113.5:51234 or [2001:db8::5]:51234
    # was a new place at every connection, and never blocked.
    m = re.match(r'^\[([^\]]+)\](?::\d+)?\Z', raw) or \
        re.match(r'^(\d{1,3}(?:\.\d{1,3}){3}):\d+\Z', raw)
    if m:
        raw = m.group(1)
    try:
        a = ipaddress.ip_address(raw.split('%')[0].strip('[]'))
        if a.version == 6:
            if a.ipv4_mapped:
                return str(a.ipv4_mapped)
            return str(ipaddress.ip_network('%s/64' % a, strict=False))
        return str(a)
    except ValueError:
        return re.sub(r'[^0-9A-Za-z:._-]', '', raw).lower()[:64]


def guard_trusted(src):
    """A place never blocked: radius_guard_trusted (an office behind one
    address, a monitor that signs in)."""
    raw = str(CONFIG.get('radius_guard_trusted') or '')
    if not raw.strip() or not src:
        return False
    try:
        a = ipaddress.ip_network(src, strict=False)
    except ValueError:
        return src in [x.strip().lower() for x in re.split(r'[\s,;]+', raw) if x.strip()]
    for x in re.split(r'[\s,;]+', raw):
        if not x.strip():
            continue
        try:
            net = ipaddress.ip_network(x.strip(), strict=False)
        except ValueError:
            continue
        if net.version != a.version:
            continue
        if a.prefixlen >= net.prefixlen and a.subnet_of(net):
            return True
        # One IPv6 address (1.0.146): requests are told apart by their /64
        # only, so the /64 it is in is the one trusted.
        if a.version == 6 and a.prefixlen == 64 and net.overlaps(a):
            return True
    return False


def guard_blocked(daemon, src):
    """(until, why) while the place is blocked, else None."""
    if not src:
        return None
    info = daemon.login_info.get((GUARD_KIND, src))
    if not info:
        return None
    until = fnum(info.get('blocked_until'))
    if until > time.time():
        return until, info.get('blocked_why') or 'too many wrong sign-ins'
    return None


def guard_is_guess(d):
    # A wrong code asked again is a guess too (1.0.207): in challenge, mail and
    # SMS realms only the last refusal of a round was counted.
    if d.result == 'challenge' and str(d.reason or '').startswith('the code was not right'):
        return True
    if d.result != 'reject':
        return False
    reason = str(d.reason or '')
    return not any(w in reason for w in GUARD_NOT_GUESSES)


def guard_count(daemon, src, name):
    """One refusal from `src` for `name`: counted; blocked at the limit."""
    t = time.time()
    tries = int(CONFIG.get('radius_guard_tries') or 20)
    nlimit = int(CONFIG.get('radius_guard_names') or 0)
    span = 60 * int(CONFIG.get('radius_guard_window_min') or 15)
    block = 60 * int(CONFIG.get('radius_guard_block_min') or 30)
    key = (GUARD_KIND, src)
    name = str(name or '').strip().lower()[:120]
    newly = None
    with ApiHandler.THROTTLE_LOCK:
        fails = [x for x in daemon.login_fails[key] if t - x < span] + [t]
        # Kept to the limits set (1.0.139): tries up to 10000, names up to 1000.
        daemon.login_fails[key] = fails[-max(1000, tries):]
        info = daemon.login_info.setdefault(key, {'others': []})
        names = {n: ts for n, ts in odict(info.get('names')).items() if t - ts < span}
        if name:
            names[name] = t
            cap = max(500, nlimit)
            if len(names) > cap:
                names = dict(sorted(names.items(), key=lambda kv: kv[1])[-cap:])
            others = [x for x in info.get('others') or [] if x != name]
            info['others'] = (others + [name])[-6:]
        info.update(limit=tries, span=span, what='wrong sign-ins', at=t, names=names,
                    names_limit=nlimit, guard=True)
        if fnum(info.get('blocked_until')) <= t:
            why = None
            if len(fails) >= tries:
                why = '%d wrong sign-ins in %d min' % (len(fails), span // 60)
            elif nlimit and len(names) >= nlimit:
                why = '%d different names refused in %d min' % (len(names), span // 60)
            if why:
                info['blocked_until'] = t + block
                info['blocked_why'] = why
                info['blocked_at'] = t
                newly = why
    if newly:
        try:
            daemon.store.add_event('radius', '%s is blocked for %d min - %s; the names: %s'
                                   % (src, block // 60, newly, ', '.join(
                                       (daemon.login_info.get(key) or {}).get('others') or [])),
                                   'warn')
        except Exception:                               # noqa: BLE001
            pass
        LOCKOUTS_SENT['sig'] = None


def guard_left(until):
    left = max(0, int(until - time.time()))
    return '%d min' % ((left + 59) // 60) if left >= 60 else '%d s' % left
