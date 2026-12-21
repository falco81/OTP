

# ---------------------------------------------------------------------------
# Deciding: one Access-Request, step by step
# ---------------------------------------------------------------------------
# The order (1.0.33): the realm and whether this client may use it, the
# directory - is the account there, in use, in a group that lets in - and
# its password, and the code last. Somebody who does not know the password
# can then neither guess codes nor lock a token out by guessing them, and a
# code is only used up by a request that would otherwise be let in. (Until
# 1.0.32 the code came first, as the old token server had it.)
#
# Every step is written down - what was asked, what came back, how long it
# took - and kept with the request, so that "why was I refused" is answered
# by opening one row rather than by reading a debug log.

# ---- the answer from the address the request came to (1.0.223) ---------------------------
# Listening on every address (0.0.0.0 / ::), the answer went out from the address the
# kernel chose for the way back - the node's own, not the VIP address the VPN had asked.
# Most VPNs throw such an answer away (it is not from the server they asked), so RADIUS on
# the VIP address did not work. The address each request came to is read with it
# (IP_PKTINFO / IPV6_PKTINFO) and the answer sent from it.
IP_PKTINFO = getattr(socket, 'IP_PKTINFO', 8)
IPV6_RECVPKTINFO = getattr(socket, 'IPV6_RECVPKTINFO', 49)
IPV6_PKTINFO = getattr(socket, 'IPV6_PKTINFO', 50)
RADIUS_PKTINFO = {}


def radius_pktinfo_on(sock, fam, bind):
    """Asked for on a socket listening on every address: the address each request came to."""
    if bind not in ('0.0.0.0', '::', ''):
        return
    got = []
    try:
        sock.setsockopt(socket.IPPROTO_IP, IP_PKTINFO, 1)
        got.append(4)
    except OSError:
        pass
    if fam == socket.AF_INET6:
        try:
            sock.setsockopt(socket.IPPROTO_IPV6, IPV6_RECVPKTINFO, 1)
            got.append(6)
        except OSError:
            pass
    if got:
        RADIUS_PKTINFO[sock.fileno()] = got


class RadiusReplyVia(object):
    """The socket, answering from the address the request came to."""
    __slots__ = ('sock', 'anc')

    def __init__(self, sock, anc):
        self.sock, self.anc = sock, anc

    def sendto(self, data, peer):
        if self.anc:
            try:
                return self.sock.sendmsg([data], self.anc, 0, peer)
            except OSError:
                pass                    # as before: the kernel's choice
        return self.sock.sendto(data, peer)

    def __getattr__(self, name):
        return getattr(self.sock, name)


def radius_recv(sock):
    """(data, the socket to answer on, peer)."""
    if sock.fileno() not in RADIUS_PKTINFO:
        data, peer = sock.recvfrom(4096)
        return data, sock, peer
    data, ancdata, _flags, peer = sock.recvmsg(4096, 256)
    anc = []
    for level, kind, cdata in ancdata:
        try:
            if level == socket.IPPROTO_IP and kind == IP_PKTINFO and len(cdata) >= 12:
                # struct in_pktinfo {int ifindex; in_addr spec_dst; in_addr addr}: sent
                # back with the address it came to as the one to send from.
                anc = [(socket.IPPROTO_IP, IP_PKTINFO, struct.pack('=i4s4s', 0, cdata[8:12], b'\0' * 4))]
            elif level == socket.IPPROTO_IPV6 and kind == IPV6_PKTINFO and len(cdata) >= 20:
                # struct in6_pktinfo {in6_addr addr; unsigned ifindex}
                if not cdata[:12] == b'\0' * 10 + b'\xff\xff':
                    anc = [(socket.IPPROTO_IPV6, IPV6_PKTINFO, cdata[:16] + struct.pack('=I', 0))]
        except (struct.error, TypeError):
            anc = []
    return data, (RadiusReplyVia(sock, anc) if anc else sock), peer


class Decision(object):
    def __init__(self):
        self.steps = []
        self.began = time.time()
        self.result = 'reject'
        self.reason = ''
        self.otp = ''
        self.reply = []                 # [(Name, value)]
        self.realm = ''
        self.user = ''
        self.token_name = ''
        self.display = ''
        self.state = None               # an Access-Challenge's State (1.0.76)
        self.message = ''               # and the words of its second window
        self.silent = ''                # left unanswered, and why (1.0.223)

    def step(self, what, ok, said='', since=None):
        one = {'what': what, 'ok': ok, 'said': str(said or '')[:600]}
        if since is not None:
            one['ms'] = int((time.time() - since) * 1000)
        self.steps.append(one)
        if debugging('radius'):
            log('radius %s: %s%s' % (self.user or '?', what,
                                     (' - ' + str(said)) if said else ''), 'debug')
        return one

    def refuse(self, reason):
        self.result = 'reject'
        self.reason = reason
        return self


def client_realm_list(client):
    """The realms a client may use, by name, lower case; [] for any."""
    raw = (client or {}).get('realms') or ''
    if isinstance(raw, (list, tuple)):
        got = raw
    else:
        got = re.split(r'[,;\n]+', str(raw))
    return [str(x).strip().lower() for x in got if str(x).strip()]


def ipv6_usable():
    """Can a socket listen on :: here (the kernel's IPv6 on)?"""
    try:
        t = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    except OSError:
        return False
    try:
        t.bind(('::', 0))
        return True
    except OSError:
        return False
    finally:
        t.close()


def realm_main_name(user, realm):
    """novak@dpmo.local as novak@dpmo.cz, where dpmo.local is another suffix
    of the realm whose own is dpmo.cz (1.0.117). Anything else as it is."""
    who, at, where = str(user or '').rpartition('@')
    if at and realm and where.lower() in (realm.get('aliases') or []) and \
            realm.get('suffix') not in (None, '', '*'):
        return '%s@%s' % (who, realm['suffix'])
    return str(user or '')


def realm_names(user, realm):
    """The name as written, then under each suffix of its realm (1.0.117)."""
    out = [str(user or '')]
    who, at, _where = out[0].rpartition('@')
    if at and realm and realm.get('suffix') not in (None, '', '*'):
        for suf in [realm['suffix']] + list(realm.get('aliases') or []):
            n = '%s@%s' % (who, suf)
            if n.lower() not in [x.lower() for x in out]:
                out.append(n)
    return out


# The request's Proxy-State, measured for the reply it goes back in (1.0.287) - one request a thread.
RADIUS_PROXY_STATE = threading.local()


def reply_too_long(pairs):
    """Why an Accept with these pairs could not be sent, or '' (1.0.255): measured as the
    answer is built - the header, a Message-Authenticator where one is sent - before the code
    is used. The request's Proxy-State is added when it is sent, and checked again there."""
    try:
        size = 20 + (18 if CONFIG.get('radius_reply_ma', 1) else 0) + \
            sum(len(attr_bytes(n, v)) for n, v in pairs) + int(getattr(RADIUS_PROXY_STATE, 'size', 0) or 0)
    except (RadiusError, ValueError, struct.error) as e:
        return 'the answer cannot be built: %s' % e
    if size > 4096:
        return 'the answer would be %d bytes, more than a RADIUS packet may be' % size
    return ''


def chal_done(store, state, name):
    """The question dropped after its code was taken (1.0.255): a database that fails it now
    is written down, not raised - the code is used (the token's step, once_take), the person
    let in, and the question runs out by itself."""
    try:
        chal_drop(store, state)
    except Exception as e:                              # noqa: BLE001
        log('a code for %s was right and is let in; the question it answered could not be '
            'dropped: %s' % (name, e), 'warn')


class Authenticator(object):
    """What the RADIUS server asks: may this person in, and with what."""

    def __init__(self, store, tokens, dirs):
        self.store = store
        self.tokens = tokens
        self.dirs = dirs                 # name -> Directory

    def directory(self, name):
        return self.dirs.get(str(name or '').lower())

    @staticmethod
    def full_name(user, client_realm):
        """The name as it will be looked up: DOMAIN\\name as name, and the
        client's own realm added to a name that has none - what FreeRADIUS's
        hints file did, NAS by NAS. A dot at the end of the realm is dropped
        (corp.cz. is corp.cz) and a name with nothing before its @ is no
        name at all (1.0.33)."""
        said = str(user or '').strip()
        if not said.isascii():
            # One form of the letters (1.0.224), as the token's name has been since 1.0.222:
            # sent decomposed, the directory found nobody.
            said = unicodedata.normalize('NFC', said)
        if said.count('@') > 1:
            # novak@foo@x.cz (1.0.101): the realm by the last @, the account
            # by the first - and a token under the rest, a second one for the
            # same person. Not a name.
            return ''
        if '\\' in said and '@' in said:
            # DOMAIN\\name@realm (1.0.101): the directory finds name, the
            # token is looked for under the whole of it - a second token for
            # the same person, made by whoever has the password before its
            # owner enrols. Not a name.
            return ''
        if '\\' in said:
            said = said.split('\\', 1)[1]
            if '\\' in said:
                # A\B\novak (1.0.248): B\novak@realm was left - the form refused above. The
                # directory found novak by the last backslash, the token was another one, made
                # by whoever had the password before novak enrolled. Not a name.
                return ''
        if '@' in said:
            who, _, where = said.rpartition('@')
            where = where.strip().rstrip('.')
            who = who.strip()
            if not who or not where:
                return ''
            return '%s@%s' % (who, where)
        if not said:
            return ''
        if client_realm:
            said = '%s@%s' % (said, str(client_realm).strip().lstrip('@').rstrip('.'))
        return said

    @staticmethod
    def token_name(user, realm):
        if realm and realm.get('token_name') == 'bare':
            # Before the last @, as the realm is found by it (1.0.101).
            return norm_name(user.rpartition('@')[0] or user)
        # Under the realm's own suffix (1.0.117): novak@dpmo.local is
        # novak@dpmo.cz where dpmo.local is another suffix of the realm.
        return norm_name(realm_main_name(user, realm))

    def ldap_gone(self, d, e=None):
        """The directory cannot be reached from here. Refused, as before - or, with "Step
        aside when the directory cannot be reached" and the other node well (1.0.223), left
        unanswered: a refusal is the VPN's last word, no answer makes it ask the other node
        (or the VIP address once it has moved) at once, not after the 15 s of the watch.
        Nothing was used up yet: the directory is asked before the code."""
        # Not for this node's own limit (a directory busy here), nor for the reading account
        # refused - the directory's own answer, the same on the other node (1.0.224).
        why = '' if getattr(e, 'refused', False) else clock_dir_failover(self.store)
        if why and getattr(e, 'held', False):
            # This node's own limit (1.0.348): with the other node well and reaching the directory,
            # left to it - refused, FTD, UAG and the Connection Server took it as the last word and
            # a right password and code failed in a morning's crowd.
            why = 'this node is busy at the directory - the other node answers'
        if why:
            d.silent = why
        if getattr(e, 'held', False):
            # This node's own limit of requests at the directory at once (1.0.265), said as
            # such: "gone away" sent people looking at a directory answering in milliseconds.
            return d.refuse(getattr(e, 'busy_said', '') or
                            'this node is busy: requests wait for the directory')
        return d.refuse('LDAP server(s) have gone away')

    @staticmethod
    def alias_clash(ad, typed, tname, entry, raise_gone=False, realm=None):
        """Words when the token `tname` - the typed name under the realm's main suffix
        (1.0.117) - is another account's userPrincipalName than the one signing in, else ''
        (1.0.224): xavier@corpnet.example (Yvonne's UPN) took the token xavier@corpnet.cz,
        Xavier's, and Yvonne signed in as Xavier with her own phone."""
        if not tname:
            return ''
        # Every spelling of the token's name under the realm's suffixes (1.0.373): with nobody
        # holding novak@dpmo.cz, novak@dpmo.local and novak@legacy.cz - two people - both came to
        # the token novak@dpmo.cz, and either signed in as the other with their own phone.
        names = [tname]
        if realm and '@' in str(tname) and realm.get('aliases') and realm.get('token_name') != 'bare':
            names = realm_names(tname, realm)
        names = [n for n in names if norm_name(n) != norm_name(typed)]
        for n in names:
            said = Authenticator._alias_clash_one(ad, typed, n, entry, raise_gone)
            if said:
                return said
        return ''

    @staticmethod
    def _alias_clash_one(ad, typed, tname, entry, raise_gone):
        try:
            # Kept under the bare name: that is an account name to a realm of plain names.
            other = ad.find_user(tname, 'upn' if '@' in str(tname) else 'sam')
        except LdapError as e:
            # Not known is no "no clash" (1.0.248): with the directory away or busy for this one
            # look, another account's token was taken as the person's own. Away or busy here is
            # said as the directory gone, where the caller handles that (the other node asked).
            if raise_gone and (isinstance(e, LdapUnreachable) or getattr(e, 'held', False)):
                raise
            return 'the directory could not say whether %s is another account (%s)' % (
                tname, str(e)[:120])
        if other and other.get('many') and '@' not in str(tname):
            return ''       # a plain name many answer to (a forest's base): as before, not refused
        if other and other.get('many'):
            # More than one answers to it (1.0.249): not known whose it is - refused, as
            # same_entry refuses it (a directory with two of one userPrincipalName).
            return ('more than one account in the directory answers to %s - which one the token '
                    'is cannot be said' % tname)
        if other and \
                str(other.get('dn') or '').lower() != str((entry or {}).get('dn') or '').lower():
            return ('%s is another account in the directory than %s - a suffix of the realm '
                    'that names two people differently' % (tname, typed))
        return ''

    def same_person(self, user, realm, gone=None):
        """The name of the token the directory entry of `user` already has under another
        spelling ('' when none, or when the directory cannot be asked now - the sign-in
        then goes on as it would have)."""
        ad = self.directory(realm.get('directory'))
        if not ad:
            return ''
        lookup = realm.get('lookup') or ''
        if lookup not in ('upn', 'sam'):
            lookup = 'upn' if '@' in user else 'sam'
        try:
            entry = self.find_person(ad, user, lookup, realm)
        except LdapError as e:
            if gone is not None and isinstance(e, LdapUnreachable):
                gone.append(e)      # the directory not reached: said by the caller (1.0.224)
            return ''
        if not entry or entry.get('many'):
            return ''
        return self.same_entry(realm, entry, gone=gone)

    def same_entry(self, realm, entry, unproven=False, gone=None):
        """The token the directory entry has under another spelling, proven its own (by its
        DN), or ''. Used by RADIUS and the enrolment pages alike (1.0.224)."""
        try:
            cand = portal_same_person(self.store, realm, entry) or ''
        except Exception:                               # noqa: BLE001
            return ''
        if not cand:
            return ''
        # And proven the same entry (1.0.224): the token's own name, looked up as its own realm
        # reads names, must find this very account - by its DN. Nothing taken on the spelling
        # of a name alone.
        try:
            r2 = self.store.realm_for(cand)
            ad2 = self.directory((r2 or {}).get('directory'))
            if not r2 or not ad2:
                return ''
            how2 = r2.get('lookup') or ''
            if how2 not in ('upn', 'sam'):
                how2 = 'upn' if '@' in cand else 'sam'
            other = self.find_person(ad2, cand, how2, r2)
        except LdapError as e:
            # Not proven either way: RADIUS lets nobody in on it; the enrolment pages
            # (unproven=True) keep the token as the person's, and make no second one.
            # The directory not reached (1.0.311): said so by the caller - "no token", a refusal
            # counted as a guess, sent the VPN nowhere else.
            if gone is not None and isinstance(e, LdapUnreachable) and not unproven:
                gone.append(e)
            return cand if unproven else ''
        if not other or other.get('many') or \
                str(other.get('dn') or '').lower() != str(entry.get('dn') or '').lower():
            return ''
        return cand

    @classmethod
    def token_for(cls, store, user, realm):
        """(the token's name, how it was found). Its own name first; then
        the name as written, for a token made before the suffix became
        another of the realm's (1.0.117); then the same account's token in
        another realm reading the same directory by the account name - the
        one the enrolment pages found and kept (portal_same_person)."""
        mine = cls.token_name(user, realm)
        if store.token(mine) or not realm:
            return mine, ''
        typed = norm_name(user)
        if typed != mine and store.token(typed):
            return typed, 'made before @%s was another suffix of the realm %s' % (
                typed.rpartition('@')[2], realm['name'])
        if realm.get('lookup') == 'sam' and realm.get('directory') and '@' in str(user):
            who = str(user).rpartition('@')[0]
            here = str(realm.get('directory') or '').lower()
            for r in store.realms():
                if not r.get('enabled') or r['id'] == realm['id'] or \
                        str(r.get('directory') or '').lower() != here or \
                        r.get('lookup') != 'sam' or r.get('suffix') in (None, '', '*'):
                    continue
                cand = cls.token_name('%s@%s' % (who, r['suffix']), r)
                if store.token(cand):
                    return cand, 'the same account (%s) in the realm %s, on the same directory' % (
                        who, r['name'])
        return mine, ''

    @staticmethod
    def find_person(ad, user, lookup, realm):
        """The directory entry; by userPrincipalName also under the realm's
        other suffixes (1.0.117): novak@dpmo.local whose UPN is
        novak@dpmo.cz."""
        entry = ad.find_user(user, lookup)
        if entry or lookup != 'upn':
            return entry
        for alt in realm_names(user, realm)[1:]:
            entry = ad.find_user(alt, 'upn')
            if entry:
                return entry
        return None

    def decide(self, user, password, client_realm='', src='', rid='', chap=False,
               how='radius', client=None):
        d = Decision()
        d.user = self.full_name(user, client_realm or CONFIG.get('default_realm') or '')
        if not d.user:
            if str(user or '').count('@') > 1:
                # A suffix added to a name that had one (1.0.264): UAG's Name ID suffix on a
                # UPN typed whole - said so, not "no User-Name".
                d.step('a name', False, 'the name has more than one @ - a suffix added twice?')
                return d.refuse('the name has more than one @ (a suffix added to a name that had '
                                'one already?)')
            d.step('a name', False, 'the request carries no User-Name, or only a realm')
            return d.refuse('the request carries no User-Name')
        bad = name_letters_problem(d.user)
        if bad:
            # Letters of another language, switched off (1.0.154): refused
            # before anything is asked - no directory, no token.
            d.step('a name', False, bad)
            return d.refuse('the name has letters this server does not take')
        if d.user != str(user):
            d.step('the name is read as %s' % d.user, True,
                   'the client adds @%s to a name without a realm' % client_realm
                   if client_realm and '@' not in str(user) else '')
        realm = self.store.realm_for(d.user)
        if not realm:
            d.step('a realm for %s' % d.user, False, 'no realm takes this name')
            return d.refuse('no realm takes the name %s' % d.user)
        d.realm = realm['name']
        d.step('the realm is %s' % realm['name'], True, {
            'otp': 'the password is the code from the phone',
            'password_otp': 'the password is the directory password followed by the code',
            'password': 'the password is the directory password alone',
            'challenge': 'the directory password, then the code in a second window'}[
                realm['auth_mode']])
        # Whether this client may use that realm at all (1.0.33): without it
        # the name typed chose the realm, and with it how strictly the
        # person is checked - user@wifi through the VPN, password alone.
        allowed = client_realm_list(client)
        if allowed and realm['name'].lower() not in allowed:
            d.step('the client may use the realm %s' % realm['name'], False,
                   'the client %s may use only: %s' % ((client or {}).get('name') or '?',
                                                       ', '.join(allowed)))
            return d.refuse('the client %s may not use the realm %s'
                            % ((client or {}).get('name') or '?', realm['name']))
        if chap or password is None:
            d.step('a password', False, 'CHAP or no User-Password: a one-time code can only '
                   'travel as PAP')
            return d.refuse('the request carries no User-Password (PAP)')
        # A tab or a line end is what somebody typed (1.0.227): "123<Tab>456" was said to be
        # a shared secret not the same as on the client.
        if password and any((ord(c) < 32 and c not in '\t\r\n') or c == '\ufffd' for c in password):
            d.step('the password reads as text', False, 'what came is not text - is the shared '
                   'secret the same on both sides?')
            return d.refuse('the password does not decode: the shared secret is probably '
                            'not the same as on the client')
        if not password:
            d.step('a password', False, 'it is empty')
            return d.refuse('the password is empty')
        d.token_name, found_how = self.token_for(self.store, d.user, realm)
        if realm.get('directory') and realm.get('auth_mode') != 'password' and \
                not self.store.token(d.token_name):
            # The token the enrolment pages tied this person to (1.0.222): signed in there
            # as falco@corp.loc, the page found falco@corp.cz - his userPrincipalName, the
            # same account - and would make no other; here the name typed found nothing,
            # and he was refused for good. The same entry, the same rule
            # (portal_same_person). Only for a name with no token of its own.
            gone = []
            same = self.same_person(d.user, realm, gone)
            if gone:
                # Not found because the directory was not reached (1.0.224): a realm of the
                # second window refused it as "no token" - an answer, and a wrong sign-in
                # counted against the VPN's address. As the directory's lookup below would.
                d.step('look %s up in %s' % (d.user, realm.get('directory')), False, str(gone[0]))
                return self.ldap_gone(d, gone[0])
            if same:
                d.token_name, found_how = same, 'the same account in the directory, its token %s' % same
        if d.token_name != norm_name(d.user):
            d.step('the token is %s' % d.token_name, True, found_how or (
                'the realm keeps its tokens under @%s' % realm.get('suffix')
                if realm.get('token_name') != 'bare' else 'the realm keeps its tokens under '
                'the name alone'))
        mode = realm['auth_mode']
        # ---- a code in a second window (1.0.76) ---------------------------
        # A token that gets its codes by mail or SMS always signs in so - the
        # password is the directory's and the code is asked for after it,
        # whatever the realm says of a code from the phone; a realm in the
        # "challenge" mode asks so of the app's tokens too. Everybody else
        # signs in exactly as before.
        challenge = None
        tok = self.store.token(d.token_name) if mode != 'password' else None
        kind = token_kind(tok) if tok else None
        if mode == 'challenge':
            if not tok:
                d.step('a token for %s' % d.token_name, False, SAY_NONE)
                d.otp = SAY_NONE
                return d.refuse('Denied by the token server: ' + SAY_NONE)
            challenge = kind
        elif tok and kind in ('mail', 'sms'):
            challenge = kind
        if challenge:
            if tok.get('state') == 'pending':
                d.step('the token of %s' % d.token_name, False, SAY_PENDING)
                d.otp = SAY_PENDING
                return d.refuse('Denied by the token server: ' + SAY_PENDING)
            if challenge in ('mail', 'sms') and challenge not in code_channels():
                why = ('sending mail is not set up' if challenge == 'mail'
                       else 'sending SMS is not set up')
                d.step('a code by %s' % ('mail' if challenge == 'mail' else 'SMS'), False, why)
                return d.refuse('Denied by the token server: the code cannot be sent - ' + why)
            d.step('the code comes in a second window', True,
                   'the token gets %s; the password is the directory password'
                   % CODE_KIND_WORDS[challenge])
        # ---- where the password ends and the code begins -------------------
        code, ad_password = None, None
        guessed = False
        if challenge:
            ad_password = password
        elif mode == 'otp':
            code = password
            if re.fullmatch(r'[0-9]{6,12}', code_typed(password), re.ASCII):
                code = code_typed(password)     # as typed on the Czech row (1.0.226)
        elif mode == 'password_otp':
            # Nothing after the code (1.0.255): "Heslo123456 " with a space or a newline the
            # client left on it found no code, and the password went to the directory cut short.
            # Only what comes after the code - a password's own spaces inside it stay.
            password = password.rstrip()
            tok = self.store.token(d.token_name)
            digits = int((tok or {}).get('digits') or CONFIG.get('totp_digits') or 6)
            splits = []
            if len(password) > digits:
                splits.append((password[-digits:], password[:-digits]))
            sd = int(CONFIG.get('scratch_digits') or 8)
            if len(password) > sd and sd != digits:
                splits.append((password[-sd:], password[:-sd]))
            # Every length a recovery code may have (1.0.214): 6 to 12 since 1.0.207 (an
            # import, a .totp file, scratch_digits changed later) - one of another length
            # than scratch_digits was never found, and the password before it went to the
            # directory with digits at its end, a wrong password counted there too. Tried
            # only by the dry check below, after the two above.
            for ln in range(6, 13):
                if ln not in (digits, sd) and len(password) > ln:
                    splits.append((password[-ln:], password[:-ln]))
            # Digits only (1.0.224): a code is stripped of dashes since 1.0.222, and
            # "Heslo-" + a 7-digit recovery code split as "Heslo" + "-1234567" - the password
            # cut short went to the directory, and the code was never found.
            digits_only = [x for x in splits if x[0].isascii() and x[0].isdigit()]
            # A code typed with something between its digits (1.0.227): "1234 5678",
            # "467164-244388", the Czech row - the raw length is longer than the code, and an
            # 11-12 digit recovery code typed so was never tried; the password with digits on
            # it went to the directory. Tried after the plain digits, so nothing that worked
            # before changes; the tail starts and ends with a digit as typed, so "Heslo-" +
            # code still leaves "Heslo-" as the password.
            typed = []
            for ln in range(6, min(len(password), 31)):
                tail = password[-ln:]
                if tail.isascii() and tail.isdigit():
                    continue
                if code_sep_gone(tail[0]) == '' or code_sep_gone(tail[-1]) == '':
                    continue
                t = code_typed(tail)
                if re.fullmatch(r'[0-9]{6,12}', t, re.ASCII) and all(x[0] != t or x[1] != password[:-ln]
                                                                    for x in digits_only + typed):
                    typed.append((t, password[:-ln]))
            # Only these, always (1.0.255): with neither, the tails that are no code at all -
            # "Heslo" + "abcdef" - were tried, and the password cut short went to the directory
            # (a wrong password counted there, the account locked out in the end).
            splits = digits_only + typed
            if not splits:
                d.step('the code', False, 'nothing after the password looks like a code')
                d.otp = SAY_BAD
                return d.refuse('Denied by the token server: ' + SAY_BAD)
            code, ad_password = splits[0]
            if len(splits) > 1:
                # Only when a split of a recovery code's length was among them (1.0.262): a
                # password ending in digits gives several splits of the code's own length.
                guessed = next((rest for c, rest in splits[1:] if len(c) == sd), False) \
                    if (len(password) > sd and sd != digits) else False
                # Which one: the code that is right now, found with a dry
                # check that counts nothing and writes nothing - so one
                # password costs the directory one try, not two.
                reused = None
                for c, rest in splits:
                    ok, _said, _f = self.tokens.check(d.token_name, c, how=how, src=src,
                                                      rid=rid, dry=True, quiet=True)
                    if ok:
                        code, ad_password = c, rest
                        guessed = False
                        break
                    if _said == SAY_REUSED and reused is None:
                        reused = (c, rest)
                else:
                    if reused:
                        # A code used already, sent again (1.0.217): the directory was
                        # given the password with the code's first digits on it - a
                        # wrong password counted by AD, and "refused" said instead of
                        # "used once".
                        code, ad_password = reused
                        guessed = False
        # ---- the directory -----------------------------------------------
        entry = None
        lookup = realm.get('lookup') or ''
        if lookup not in ('upn', 'sam'):
            # No way chosen: by the form of the name. A realm with a directory
            # always asks it - its groups and a switched-off account are never
            # skipped because nobody picked how to look a name up.
            lookup = 'upn' if '@' in d.user else 'sam'
        if (realm.get('groups') or []) and not realm.get('directory'):
            d.step('the groups of %s' % d.user, False, 'the realm names groups and no directory '
                   'to ask them of')
            return d.refuse('account does not pass LDAP group filter(s): the realm %s has no '
                            'directory' % realm['name'])
        if realm.get('directory'):
            ad = self.directory(realm['directory'])
            if not ad:
                d.step('the directory %s' % realm['directory'], False, 'it is not set up')
                return d.refuse('the directory %s is not set up' % realm['directory'])
            t = time.time()
            try:
                entry = self.find_person(ad, d.user, lookup, realm)
            except LdapError as e:
                d.step('look %s up in %s' % (d.user, ad.name), False, str(e), t)
                if isinstance(e, LdapUnreachable):
                    return self.ldap_gone(d, e)
                return d.refuse('the directory could not be asked: %s' % e)
            if not entry:
                d.step('look %s up in %s' % (d.user, ad.name), False,
                       'by %s: there is no such account' % {'upn': 'userPrincipalName',
                                                           'sam': 'sAMAccountName'}.get(lookup,
                                                                                         lookup),
                       t)
                return d.refuse('account does not pass LDAP user filter: %s is not in %s'
                                % (d.user, ad.name))
            d.display = entry.get('display') or ''
            if entry.get('many'):
                # Two accounts answer to the name (1.0.57): which one would
                # be checked is chance, so neither is.
                d.step('look %s up in %s' % (d.user, ad.name), False,
                       'more than one account answers to the name', t)
                return d.refuse('more than one account in %s answers to %s'
                                % (ad.name, d.user))
            d.step('found %s' % entry['dn'], True, entry.get('display') or '', t)
            try:
                clash = self.alias_clash(ad, d.user, d.token_name, entry, raise_gone=True, realm=realm)
            except LdapError as e:
                return self.ldap_gone(d, e)
            if clash:
                d.step('the token %s' % d.token_name, False, clash)
                return d.refuse('the token server: ' + clash)
            if realm.get('check_disabled', 1):
                # Each state as the realm says (1.0.369): as it comes, all of them, as before.
                why = entry_refused_by(entry, realm)
                if why:
                    d.step('the account is in use', False, why)
                    if why == 'it is disabled in the directory':
                        return d.refuse('the account is disabled in the directory')
                    if why.startswith('it expired '):
                        return d.refuse('the account has expired in the directory')
                    return d.refuse('the account may not sign in: %s' % why)
                let = sorted(s for s in realm_states_off(realm) if (
                    entry.get(s) if s not in ('disabled', 'expired') else
                    (entry.get('disabled') or entry.get('uac_unread')) if s == 'disabled' else
                    (entry.get('expires') and entry['expires'] < time.time())))
                if let:
                    # Let through by the realm's choice: said in the log, never silently.
                    d.step('the account is in use', True, 'let through by the realm: %s' % ', '.join(
                        {'disabled': 'switched off', 'expired': 'the account run out', 'locked': 'locked out',
                         'pw_expired': 'the password expired'}[s] for s in let))
            if mode in ('password', 'password_otp') or challenge:
                pw = password if mode == 'password' else ad_password
                if code is not None or challenge:
                    # A token locked out or paused is refused before its
                    # password is tried in the directory (1.0.57).
                    stop = self.tokens.blocked(d.token_name)
                    if stop:
                        d.step('the code for the token %s' % d.token_name, False, stop)
                        return d.refuse('Denied by the token server: ' + stop)
                t = time.time()
                try:
                    ad.password_ok(entry, pw)
                    d.step('the directory password', True, '', t)
                except LdapError as e:
                    d.step('the directory password', False, str(e), t)
                    if guessed and not isinstance(e, LdapUnreachable) and \
                            int((tok or {}).get('scratch_left') or 0) > 0:
                        # No split gave a right code, and the password before
                        # a code from the phone was refused (1.0.101). If the
                        # password was right, what followed it was a wrong
                        # recovery code - nothing counted that before, past
                        # the pause and the lockout. The directory is not asked
                        # twice to find out (a typo would count twice there);
                        # each such request is counted towards the token's
                        # recovery codes instead: past a day's few, they are
                        # not taken for a while. Codes from the app go on.
                        scratch_guard_note(self.store, d.token_name,
                                           getattr(REQUEST_PLACE, 'v', ''))
                    if isinstance(e, LdapUnreachable):
                        return self.ldap_gone(d, e)
                    return d.refuse('the directory refused the password: %s' % e)
            wanted = realm.get('groups') or []
            if wanted:
                t = time.time()
                have = None
                if not hasattr(ad, 'wanted_hit'):
                    try:
                        have = ad.groups_of(entry, bool(realm.get('nested', 1)))
                    except LdapError as e:
                        d.step('the groups of %s' % d.user, False, str(e), t)
                        # Only the directory not reached (1.0.224): its own answer - no rights
                        # to read the groups, say - is refused and answered, as before.
                        if isinstance(e, LdapUnreachable):
                            return self.ldap_gone(d, e)
                        return d.refuse('LDAP server(s) have gone away')
                try:
                    # The realm's groups alone, one by one (1.0.364): the search of the whole
                    # domain for every group took seconds of each sign-in on a large AD.
                    hit = group_matches(wanted, have, ad) if have is not None else \
                        ad.wanted_hit(entry, wanted, bool(realm.get('nested', 1)))
                except LdapError as e:
                    d.step('the group of %s looked up' % d.user, False, str(e), t)
                    if isinstance(e, LdapUnreachable):
                        return self.ldap_gone(d, e)
                    return d.refuse('LDAP server(s) have gone away')
                if not hit:
                    names = ', '.join(cn_of(w.get('group') or '') or w.get('group') or ''
                                      for w in wanted[:6]) + (' …' if len(wanted) > 6 else '')
                    d.step('a member of one of %d group(s)' % len(wanted), False,
                           ('a member of %d group(s)' % len(have) if have is not None else
                            'in none of them')
                           + '%s, none of them one of: %s'
                           % (' (nested counted)' if realm.get('nested', 1) else '', names), t)
                    return d.refuse('account does not pass LDAP group filter(s): %s is in '
                                    'none of %s' % (d.user, names))
                d.step('a member of %s' % hit['group'], True, '', t)
                try:
                    d.reply.extend(reply_lines(hit.get('reply') or ''))
                except RadiusError as e:
                    # Never an Accept without what limits it (1.0.57).
                    d.step('the answer of the group %s' % hit['group'], False, str(e))
                    return d.refuse('the answer for the group cannot be built: %s' % e)
        elif mode in ('password', 'password_otp') or challenge:
            d.step('the directory password', False, 'the realm has no directory to ask')
            return d.refuse('the realm %s has no directory' % realm['name'])
        if challenge:
            try:
                reply = reply_lines(realm.get('reply') or '') + d.reply
            except RadiusError as e:
                d.step('the answer', False, str(e))
                return d.refuse('the answer of the realm cannot be built: %s' % e)
            # Measured before a code is sent (1.0.255), as for a code typed with the password.
            long_by = reply_too_long(reply)
            if long_by:
                d.step('the answer', False, long_by)
                return d.refuse('the answer would be longer than a RADIUS packet may be: too '
                                'many reply attributes in the realm and its groups')
            return self.challenge_start(d, realm, tok, challenge, reply, client, src, rid)
        # The answer, built and measured before the code is used (1.0.255): a realm's reply
        # that cannot be built, or one too long for a packet with the groups', refused after
        # the code was taken - the code used up for nothing, the VPN's retry refused as used.
        try:
            reply = reply_lines(realm.get('reply') or '') + d.reply
        except RadiusError as e:
            d.step('the answer', False, str(e))
            return d.refuse('the answer of the realm cannot be built: %s' % e)
        long_by = reply_too_long(reply)
        if long_by:
            d.step('the answer', False, long_by)
            return d.refuse('the answer would be longer than a RADIUS packet may be: too many '
                            'reply attributes in the realm and its groups')
        # ---- the code, last ----------------------------------------------
        if code is not None:
            t = time.time()
            ok, said, facts = self.tokens.check(d.token_name, code, how=how, src=src, rid=rid)
            d.otp = said
            d.step('the code for the token %s' % d.token_name, ok, said, t)
            if not ok:
                return d.refuse('Denied by the token server: ' + said)
        d.reply = reply
        d.result = 'accept'
        d.step('let in', True, ', '.join('%s = %s' % p for p in d.reply))
        return d


    # ---- the second window (1.0.76) ----------------------------------------------
    def challenge_start(self, d, realm, tok, kind, reply, client, src, rid):
        """The password was right: a code sent (mail, SMS) or asked for (the
        app), and an Access-Challenge to say so."""
        name = d.token_name
        data = {'name': name, 'user': d.user, 'realm': realm['name'],
                'client': (client or {}).get('id'), 'kind': kind,
                'reply': [list(p) for p in reply], 'src': src,
                # What the first request proved (1.0.118), for the second
                # one's decision to show: the account, its password, its group.
                'checked': [str(one.get('what') or '')[:200] for one in d.steps
                            if one.get('ok') and not str(one.get('what') or '').startswith(
                                ('the realm is', 'the name is read', 'the code comes'))][:8],
                'rid': str(rid or '')[:120]}
        if kind in ('mail', 'sms'):
            dest = str(tok.get('dest') or '')
            if not dest:
                d.step('where the code goes', False, 'the token has no address or number')
                return d.refuse('Denied by the token server: the token has nowhere to send '
                                'a code')
            if not code_send_allowed(self.store, name):
                said = ('%d codes were sent in %d min already'
                        % (int(CONFIG.get('code_send_max') or 5),
                           int(CONFIG.get('code_send_window_min') or 15)))
                d.step('a code sent', False, said)
                d.otp = 'Too many codes sent'
                return d.refuse('Denied by the token server: too many codes sent - ' + said)
            code = code_new()
            data['code'] = code_hash(name, code)
            data['dest'] = dest          # the answer checks the token still sends there (1.0.94)
            d.state = chal_new(self.store, data)
            if code_send_later(self.store, kind, dest, code, name, rid) is False:
                # Not taken to be sent (1.0.226: too many waiting): no question for a code that
                # will not come - left unanswered, the VPN asks again or asks the other node.
                chal_drop(self.store, d.state)
                d.state = None
                d.step('a code sent', False, 'too many codes are waiting to be sent')
                d.silent = 'too many codes are waiting to be sent'
                return d.refuse('the code could not be sent now')
            d.message = code_words('ask_' + kind, lang=token_lang(tok), dest=dest_masked(kind, dest))
            d.step('a code sent by %s to %s' % ('mail' if kind == 'mail' else 'SMS',
                                                 dest_masked(kind, dest)), True,
                   'good for %d s' % int(CONFIG.get('code_ttl_s') or 300))
            d.otp = 'Code sent by %s' % ('mail' if kind == 'mail' else 'SMS')
        else:
            d.state = chal_new(self.store, data)
            d.message = code_words('ask_totp', lang=token_lang(tok))
            d.step('the code from the app asked for', True, '')
            d.otp = 'Code asked for'
        d.result = 'challenge'
        d.reason = 'the code is asked for in a second window'
        return d

    def answer(self, user, password, state, client_realm='', src='', rid='', chap=False,
               how='radius', client=None):
        """The second Access-Request: the code typed into the second window,
        with the State of the challenge."""
        d = Decision()
        d.user = self.full_name(user, client_realm or CONFIG.get('default_realm') or '')
        chal, raw = chal_get(self.store, state)
        if not chal:
            d.step('the question this answers', False, 'there is none - it was answered, or '
                   'ran out, or was asked by another server')
            return d.refuse('the code was asked for too long ago: sign in again')
        d.realm = chal.get('realm') or ''
        d.token_name = name = chal.get('name') or ''
        kind = chal.get('kind') or 'totp'
        if fnum(chal.get('exp')) < clock_now('locks'):     # both nodes alike (1.0.225)
            chal_take(self.store, state, raw)
            d.step('the question this answers', False, 'it ran out %s' % stamp(chal.get('exp')))
            d.otp = 'The code ran out'
            return d.refuse('Denied by the token server: the code ran out - sign in again')
        if norm_name(chal.get('user') or '') != norm_name(d.user) or \
                chal.get('client') != (client or {}).get('id'):
            d.step('the question this answers', False, 'it was asked of another name or through '
                   'another client')
            return d.refuse('the answer does not belong to the question it names')
        d.step('the answer to the code asked for: %s' % CODE_KIND_WORDS.get(kind, kind), True,
               'asked %s' % stamp(chal.get('made')))
        if chal.get('checked'):
            # Checked once, with the first request (1.0.118): the second
            # carries the code alone, and is let in on what the first proved.
            d.step('checked with the first request%s' % (
                ' (%s)' % chal['rid'] if chal.get('rid') else ''), True,
                '; '.join(chal['checked']))
        if chap or not password:
            d.step('the code', False, 'nothing came, or not as PAP')
            return d.refuse('the request carries no code (PAP)')
        code = str(password).strip()
        if re.fullmatch(r'[0-9]{4,12}', code_typed(code), re.ASCII):
            code = code_typed(code)     # "821 275" as the mail shows it (1.0.225)
        t = time.time()
        # A try is taken before the code is looked at (1.0.101): written to
        # the question with a conditional update, so of answers that came
        # at the same moment only as many as there are tries are compared -
        # not all of them, each having read "0 tries so far".
        limit = int(CONFIG.get('code_tries') or 3)
        for _round in range(64):
            if int(chal.get('tries') or 0) >= limit:
                chal_take(self.store, state, raw)
                d.step('the code for the token %s' % name, False, 'no tries left', t)
                d.otp = SAY_RATE
                return d.refuse('Denied by the token server: no tries left - sign in again')
            nxt = dict(chal)
            nxt['tries'] = int(chal.get('tries') or 0) + 1
            if chal_put(self.store, state, raw, nxt):
                chal, raw = nxt, json.dumps(nxt)
                break
            chal, raw = chal_get(self.store, state)
            if not chal:
                d.step('the question this answers', False, 'answered meanwhile')
                return d.refuse('the code was asked for too long ago: sign in again')
        else:
            return d.refuse('Denied by the token server: too many answers at once')
        if kind in ('mail', 'sms'):
            stop = self.tokens.blocked(name)
            # The token as it is now (1.0.94): taken away, made anew for the
            # app, or sending elsewhere since - the code sent is nothing then.
            now_tok = self.store.token(name)
            if not stop and (not now_tok or token_kind(now_tok) != kind or (
                    chal.get('dest') and str(now_tok.get('dest') or '') != chal.get('dest'))):
                stop = 'the token changed since the code was sent - sign in again'
            if stop:
                chal_take(self.store, state, raw)
                d.step('the code for the token %s' % name, False, stop, t)
                d.otp = stop
                return d.refuse('Denied by the token server: ' + stop)
            if re.fullmatch(r'[0-9]{4,10}', code, re.ASCII) and \
                    hmac.compare_digest(code_hash(name, code), str(chal.get('code') or '')):
                ok, said = True, 'Code sent by %s accepted' % ('mail' if kind == 'mail' else 'SMS')
                if once_take(self.store, 'chal', name, hashlib.sha256(bytes(state)).hexdigest()):
                    # The code is taken (1.0.255): what is written after it is bookkeeping, and
                    # a database that fails it now no longer leaves the request unanswered -
                    # the VPN's retry was refused as used. once_take keeps it from a second use.
                    chal_done(self.store, state, name)
                    try:
                        self.tokens.used_sent(name, kind)
                    except Exception as e:              # noqa: BLE001
                        log('a code sent to %s was right and is let in; the token could not be '
                            'marked used: %s' % (name, e), 'warn')
                    self.tokens._said(name, True, said, how, src, rid)
                else:
                    ok, said = False, SAY_REUSED
            else:
                # A recovery code - or a wrong code, counted as one from the
                # phone is, towards the lockout.
                ok, said, _f = self.tokens.check(name, code, how=how, src=src, rid=rid)
                if ok:
                    chal_done(self.store, state, name)
        else:
            # The token as it is now (1.0.225), as for a code sent: switched to mail or SMS
            # while this question was open, the app's code counted three wrong tries on the
            # new token and asked again for a code that could not come.
            now_tok = self.store.token(name)
            if now_tok and token_kind(now_tok) in ('mail', 'sms'):
                chal_take(self.store, state, raw)
                stop = 'the token changed since the code was asked for - sign in again'
                d.step('the code for the token %s' % name, False, stop, t)
                d.otp = stop
                return d.refuse('Denied by the token server: ' + stop)
            # The code is taken once by the token itself (its step, once_take):
            # the question is done with, even if a second answer to it counted
            # a try meanwhile - that refused the right code and used it up.
            ok, said, _f = self.tokens.check(name, code, how=how, src=src, rid=rid)
            if ok:
                chal_done(self.store, state, name)
        d.otp = said
        d.step('the code for the token %s' % name, ok, said, t)
        if ok:
            d.reply = [tuple(p) for p in chal.get('reply') or []]
            d.result = 'accept'
            d.step('let in', True, ', '.join('%s = %s' % p for p in d.reply))
            return d
        # This server's own trouble (1.0.262) ends the question too: asked again, the person
        # typed a code that could never pass, and each time counted as a guess.
        if said in (SAY_REUSED, SAY_LOST, SAY_NONE) or chal['tries'] >= limit or \
                self.tokens.blocked(name):
            chal_take(self.store, state, raw)
            return d.refuse('Denied by the token server: ' + said)
        d.state = state
        d.message = code_words('again', lang=token_lang(self.store.token(name)))
        d.result = 'challenge'
        d.reason = 'the code was not right: asked again (%d of %d)' % (
            chal['tries'], limit)
        return d


# ---------------------------------------------------------------------------
# The RADIUS server
# ---------------------------------------------------------------------------
class SentReply(bytes):
    """An answer, and whether it has gone out already."""
    sent = False
    late = False


# Each RADIUS socket's receive buffer (1.0.214): a burst of a few thousand requests held.
RADIUS_RCVBUF = 8 << 20
RCVBUF_SAID = set()             # the sockets whose smaller buffer was written down (1.0.265)

# How long a request may wait in the queue before a worker takes it (1.0.265): 4 s, not 10.
# Only an overloaded or stalled node has requests waiting that long, and a VPN waits 3 to 10 s
# for an answer: the older ones were answered after it had given up - and a code checked for an
# answer nobody reads is used up, so the VPN's next try (here or on the other node) was refused
# as used. Not a setting (radius_stale_s is in no DEFAULTS: config.json and the pages never set
# it); a CONFIG value of it, where one is put in by hand in code, is taken within 1-60 s.
RADIUS_STALE_S = 4
# The worker threads running now (1.0.265): what Directory.held() counts against, not the
# setting - changed on the page, the setting said 64 while 16 ran.
RADIUS_WORKERS_RUNNING = [0]


def radius_stale_s():
    try:
        v = float(CONFIG.get('radius_stale_s') or 0)
    except (TypeError, ValueError):
        v = 0
    return min(60.0, max(1.0, v)) if v > 0 else float(RADIUS_STALE_S)


def radius_fair_key(data, ip):
    """Whose turn a request waits in (1.0.265): the client's address and the realm the
    User-Name names (after its @, or before a backslash) - read off the raw packet, nothing
    parsed or checked yet. Anything that does not read is the address alone."""
    try:
        end = min(len(data), int.from_bytes(data[2:4], 'big'))
        at = 20
        while at + 2 <= end:
            t, ln = data[at], data[at + 1]
            if ln < 2:
                break
            if t == 1:
                name = bytes(data[at + 2:at + ln])
                if b'@' in name:
                    realm = name.rpartition(b'@')[2]
                elif b'\\' in name:
                    realm = name.partition(b'\\')[0]
                else:
                    realm = b''
                return '%s|%s' % (ip, realm[:64].decode('utf-8', 'replace').lower())
            at += ln
    except (IndexError, TypeError, ValueError):
        pass
    return str(ip)


class RadiusQueue(object):
    """The sign-ins waiting for a worker, taken in turn by where they come from (1.0.265):
    one queue of 5000 in arrival order let one client or realm in trouble (a burst, a slow
    directory) hold every other one behind it. Each client address and realm has its own line,
    first in first out; the workers take from each line in turn. One line holds at most half
    of the whole, and past KEYS_MOST lines the rest share one."""

    KEYS_MOST = 256

    def __init__(self, maxsize=5000):
        self.maxsize = int(maxsize)
        self.per_key = max(1, self.maxsize // 2)
        self.lines = collections.OrderedDict()
        self.n = 0
        self.cv = threading.Condition(threading.Lock())

    def qsize(self):
        return self.n

    def empty(self):
        return not self.n

    def full(self):
        return self.n >= self.maxsize

    def put_nowait(self, item, key=''):
        with self.cv:
            if self.n >= self.maxsize:
                raise queue.Full
            line = self.lines.get(key)
            if line is None:
                if len(self.lines) >= self.KEYS_MOST:
                    key = '*'
                    line = self.lines.get(key)
                if line is None:
                    line = self.lines[key] = collections.deque()
            if len(line) >= (self.per_key if key == '*' or self.n - len(line) > 0 else self.maxsize * 9 // 10):
                # Half the queue at most while others wait (1.0.280); alone, a burst of one VPN (a NAS
                # started again, thousands signing in) may use nine tenths of it - the rest kept for
                # the others, and the line of the addresses that are no client always half at most.
                raise queue.Full
            line.append(item)
            self.n += 1
            self.cv.notify()

    def put(self, item, block=True, timeout=None, key=''):
        self.put_nowait(item, key)

    def get(self, block=True, timeout=None):
        with self.cv:
            if not self.n:
                if not block:
                    raise queue.Empty
                self.cv.wait(timeout)
                if not self.n:
                    raise queue.Empty
            key, line = next(iter(self.lines.items()))
            item = line.popleft()
            self.n -= 1
            if line:
                self.lines.move_to_end(key)
            else:
                del self.lines[key]
            return item

    def get_nowait(self):
        return self.get(False)

    def lines_now(self):
        with self.cv:
            return len(self.lines)


class RadiusServer(object):
    """Two UDP sockets - authentication and accounting - read by a thread
    each and answered by a pool of workers."""

    def __init__(self, daemon):
        self.d = daemon
        self.socks = {}
        # Taken in turn by client and realm (1.0.265), not in one line for everybody.
        self.jobs = RadiusQueue(maxsize=5000)
        # Accounting apart (1.0.186): a NAS restarted sends thousands of Stops
        # and Interim-Updates at once; in the same queue and workers they held
        # the sign-ins behind them. Their own workers, on a database lane of their
        # own (radius-acct-N, 1.0.265 - on the main one a page's query held them).
        self.acct_jobs = queue.Queue(maxsize=5000)
        # duplicate key -> (time, reply or None), oldest first, never more
        # than SEEN_MAX: a flood fills it to the brim and no further (1.0.33).
        self.seen = collections.OrderedDict()
        # Accounting's apart (1.0.225): a flood of it pushed the sign-ins' answers out, and a
        # sign-in's repeat was then taken as new - a second code sent, a right code "used".
        self.seen_acct = collections.OrderedDict()
        self.seen_lock = threading.Lock()
        self.unknown_said = {}
        self.unknown_lock = threading.Lock()
        # What is not written down one by one - malformed packets, and more
        # than a few unknown addresses a minute - is counted and summed up
        # once a minute instead (1.0.33): a flood of junk was a row each.
        self.quiet = collections.Counter()
        self.quiet_at = time.time()
        self.drops_this_minute = 0
        # Clients that have sent a right Message-Authenticator (1.0.33).
        self.ma_seen = set()
        self.ma_asked = {}
        # Refusals waiting out radius_reject_delay_ms (1.0.36).
        self.late = []
        self.late_lock = threading.Lock()
        self.late_wake = threading.Event()
        self.late_thread = None
        self.workers = []
        self.auth_workers = []          # (thread, its own stop) of the sign-in workers (1.0.265)
        self.workers_lock = threading.Lock()
        self.rcvbuf = {}
        self.readers = []
        self.stop_flag = False
        self.counts = collections.Counter()
        # Every worker counts (1.0.296): `+= 1` from several threads lost some, and /metrics read
        # the Counter while a new key went in.
        self.counts_lock = threading.Lock()
        self.bound = []
        self.trouble = ''

    # ---- the sockets -------------------------------------------------------------
    def want(self):
        bind = str(CONFIG.get('radius_bind') or '0.0.0.0')
        if bind == '::' and not ipv6_usable():
            # IPv4 and IPv6 asked for, on a machine without IPv6 (1.0.119):
            # IPv4 still, not RADIUS on nothing.
            log_sparing('radius-no-v6', 'radius: IPv6 is not on this machine - listening on '
                        'IPv4 (0.0.0.0) only', 'warn', every=3600)
            bind = '0.0.0.0'
        out = [('auth', bind, int(CONFIG.get('radius_auth_port') or 1812))]
        if int(CONFIG.get('radius_acct_port') or 0):
            out.append(('acct', bind, int(CONFIG.get('radius_acct_port'))))
        return out

    def start(self):
        self.stop_flag = False
        self.open_sockets()
        self.resize_workers()
        for i in range(4):
            # radius-acct-N (1.0.265): the database gives these a lane of their own (Db._pick);
            # named acct-N they ran on the main connection, behind the pages.
            t = threading.Thread(target=self.work, args=(self.acct_jobs,), name='radius-acct-%d' % i,
                                 daemon=True)
            t.start()
            self.workers.append(t)

    def workers_running(self):
        """How many sign-in workers run now."""
        with self.workers_lock:
            return len([1 for t, quit in self.auth_workers if t.is_alive() and not quit.is_set()])

    def resize_workers(self, n=None):
        """As many sign-in workers as radius_workers says (1.0.265): read at the start only
        before - a change on the page did nothing until a restart, while the directories'
        limits already counted with the new number. More are started at once; those beyond
        it finish the request in hand and end."""
        try:
            n = int(n if n is not None else (CONFIG.get('radius_workers') or 16))
        except (TypeError, ValueError):
            n = 16
        n = max(1, min(256, n))
        with self.workers_lock:
            live = [(t, q) for t, q in self.auth_workers if t.is_alive() and not q.is_set()]
            while len(live) > n:
                _t, q = live.pop()
                q.set()
            used = {t.name for t in self.workers if t.is_alive()}
            i = 0
            while len(live) < n:
                while 'radius-%d' % i in used:
                    i += 1
                q = threading.Event()
                t = threading.Thread(target=self.work, kwargs={'quit': q}, name='radius-%d' % i,
                                     daemon=True)
                t.start()
                live.append((t, q))
                used.add(t.name)
                self.workers.append(t)
            self.auth_workers = live
            self.workers = [t for t in self.workers if t.is_alive()]
            RADIUS_WORKERS_RUNNING[0] = len(live)
        return n

    def open_sockets(self):
        self._open_sockets()
        # The number of workers follows the setting on every reload (1.0.265).
        if self.auth_workers and not self.stop_flag:
            try:
                self.resize_workers()
            except RuntimeError as e:           # no thread could be started
                log_sparing('radius-workers', 'radius: the workers could not be changed: %s'
                            % e, 'warn')

    def _open_sockets(self):
        want = self.want()
        if [(k, b, p) for k, (b, p, _s) in sorted(self.socks.items())] == sorted(want):
            return
        # Only what changed is closed and opened again (1.0.67): the auth port
        # changed closed the accounting socket too, and binding it again while
        # its reader was still inside recvfrom failed - accounting stopped.
        keep = {}
        wanted = {(k, b, p) for k, b, p in want}
        old_readers = []
        for kind, (b, p, sock) in list(self.socks.items()):
            if (kind, b, p) in wanted:
                keep[kind] = (b, p, sock)
                continue
            try:
                sock.close()
            except OSError:
                pass
            old_readers += [t for t in self.readers if t.name == 'radius-' + kind]
        self.socks = dict(keep)
        for t in old_readers:
            t.join(2.5)             # out of its recvfrom (1 s timeout) before the port is taken again
        self.readers = [t for t in self.readers if t.is_alive()]
        self.bound = ['%s:%d/%s' % (b, p, k) for k, (b, p, _s) in sorted(keep.items())]
        troubles = []
        for kind, bind, port in want:
            if kind in keep:
                continue
            fam = socket.AF_INET6 if ':' in bind else socket.AF_INET
            try:
                sock = socket.socket(fam, socket.SOCK_DGRAM)
            except OSError as e:
                # IPv6 switched off on the machine (1.0.94): said, as a port in
                # use is - it killed the daemon at start, round and round.
                troubles.append('%s:%d (%s) could not be listened on: %s' % (bind, port, kind, e))
                continue
            # No SO_REUSEADDR: on UDP it lets a second process bind the very same
            # port and take half the packets. A port in use has to say so.
            if fam == socket.AF_INET6:
                try:
                    sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                except OSError:
                    pass
            err = None
            for _try in range(6):
                try:
                    sock.bind((bind, port))
                    err = None
                    break
                except OSError as e:
                    err = e
                    time.sleep(0.5)
            if err is not None:
                troubles.append('%s:%d (%s) could not be listened on: %s' % (bind, port, kind, err))
                sock.close()
                continue
            # A larger receive buffer (1.0.214): the default 208 KB held about 256
            # requests, and a burst of more (a NAS reconnecting its VPN users) was
            # dropped by the kernel before the queue of 5000 ever saw it.
            for opt in (getattr(socket, 'SO_RCVBUFFORCE', None), socket.SO_RCVBUF):
                if opt is None:
                    continue
                try:
                    sock.setsockopt(socket.SOL_SOCKET, opt, RADIUS_RCVBUF)
                    break
                except OSError:
                    continue
            self.rcvbuf_check(kind, sock)
            radius_pktinfo_on(sock, fam, bind)
            sock.settimeout(1.0)
            self.socks[kind] = (bind, port, sock)
            self.bound.append('%s:%d/%s' % (bind, port, kind))
            t = threading.Thread(target=self.read, args=(kind, sock), name='radius-' + kind,
                                 daemon=True)
            t.start()
            self.readers.append(t)
        self.trouble = '; '.join(troubles)
        if troubles:
            self.d.store.add_event('radius', self.trouble, 'bad')
        else:
            log('RADIUS listening on %s' % ', '.join(self.bound))

    def rcvbuf_check(self, kind, sock):
        """The buffer the kernel gave, read back (1.0.265): as the otp account SO_RCVBUFFORCE
        is refused and SO_RCVBUF is cut to net.core.rmem_max (208 KB unless raised) without a
        word - the 8 MB were never there. Written down once a socket kind."""
        try:
            got = int(sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF))
        except (OSError, ValueError):
            return None
        self.rcvbuf[kind] = got
        # Linux keeps (and reports) twice what was asked for, for its own bookkeeping.
        want = RADIUS_RCVBUF * (2 if sys.platform.startswith('linux') else 1)
        if got < want and kind not in RCVBUF_SAID:
            RCVBUF_SAID.add(kind)
            try:
                most = open('/proc/sys/net/core/rmem_max').read().strip()
            except OSError:
                most = '?'
            log('radius: the receive buffer of the %s socket is %d KB, not the %d KB asked for '
                '(net.core.rmem_max is %s) - a burst of requests larger than it is dropped by the '
                'kernel. install.sh sets net.core.rmem_max in /etc/sysctl.d/90-otp.conf; '
                '"sysctl --system" applies it, then restart otp'
                % (kind, got // 1024, want // 1024, most), 'warn')
        return got

    def stop(self):
        self.stop_flag = True
        # The requests in hand answered first (1.0.224): the sockets closed at once, a worker
        # half way through used the code up and could not send its answer - the VPN's retry,
        # to this node restarted or to the other, was refused as used. Up to 3 s; what still
        # waits in the queue was never looked at, and its retry goes through.
        until = time.monotonic() + 3.0
        for t in list(getattr(self, 'workers', []) or []):
            left = until - time.monotonic()
            if left <= 0:
                break
            if t is not threading.current_thread():
                t.join(left)
        for _b, _p, sock in self.socks.values():
            try:
                sock.close()
            except OSError:
                pass

    def read(self, kind, sock):
        while not self.stop_flag:
            try:
                data, via, peer = radius_recv(sock)
            except socket.timeout:
                continue
            except OSError:
                if self.socks.get(kind, (None, None, None))[2] is not sock:
                    return
                time.sleep(0.2)
                continue
            if self.socks.get(kind, (None, None, None))[2] is not sock:
                return
            try:
                if kind == 'acct':
                    self.acct_jobs.put_nowait((kind, via, data, peer, time.time()))
                else:
                    self.jobs.put_nowait((kind, via, data, peer, time.time()),
                                         key=radius_fair_key(data, peer[0]) if self.fair_known(peer[0]) else '*')
            except queue.Full:
                self.count('overflow')

    def fair_known(self, ip):
        """Whether a packet's address is one of the clients, for its line in the queue (1.0.280): an
        address that is none shares the one line '*' - from addresses no secret was given to, anybody
        took the 256 lines of their own with realm names made up, and a real NAS was left in '*'.
        Only from the clients kept in memory: the reading thread never waits on the database."""
        rows = getattr(self.d.store, '_clients', None)
        if rows is None:
            return True
        try:
            addr = ipaddress.ip_address(ip)
            addr = getattr(addr, 'ipv4_mapped', None) or addr      # ::ffff:a.b.c.d is a.b.c.d (1.0.287)
            return any(r.get('_net') is not None and addr.version == r['_net'].version and addr in r['_net']
                       for r in rows)
        except (ValueError, TypeError, KeyError):
            return True

    def work(self, jobs=None, quit=None):
        jobs = jobs if jobs is not None else self.jobs
        while not self.stop_flag and not (quit is not None and quit.is_set()):
            try:
                kind, sock, data, peer, arrived = jobs.get(timeout=1.0)
            except queue.Empty:
                continue
            # Older than any NAS waits (1.0.57): after a stall the queue held
            # minutes of requests whose NAS had long given up, each with its
            # directory binds and its code used up, ahead of the new ones.
            # 10 s (1.0.149): past what a VPN waits for an answer before it asks
            # again or asks the other node - 15 s worked on requests long given
            # up behind a slow directory, each using its code up. 4 s (1.0.265):
            # see RADIUS_STALE_S.
            if time.time() - arrived > radius_stale_s():
                self.count('stale')
                with self.unknown_lock:
                    self.quiet['too old to answer'] += 1
                continue
            # The checks of a code written down after the answer went (1.0.186),
            # not before it: kept by Tokens._said, written below.
            OTP_LOG_LATER.rows = []
            OTP_LOG_LATER.sparse = False
            try:
                self.handle(kind, sock, data, peer, arrived)
            except DbError as e:
                # Not answered, as any request while the database is away.
                self.count('no_database')
                DB_TROUBLE_SEEN.update(at=time.time(), said=str(e).split('\n')[0][:200])
                log_sparing('radius-db', 'RADIUS requests go unanswered: %s'
                            % str(e).split('\n')[0][:200], 'error')
            except Exception as e:
                # Sparingly (1.0.59): a packet that breaks it once breaks it
                # every time it is sent, by anybody using the NAS's address.
                log_sparing('radius-broke:%s:%s' % (type(e).__name__, str(e)[:60]),
                            'a RADIUS request from %s broke: %s\n%s'
                            % (peer[0], e, traceback.format_exc()), 'error', every=300)
            finally:
                rows, OTP_LOG_LATER.rows = OTP_LOG_LATER.rows, None
                for row in rows or ():
                    try:
                        self.d.store.otp_add(row)
                    except Exception as e:              # noqa: BLE001
                        log_sparing('otp-log', 'the check of a code could not be written down: '
                                    '%s' % e, 'warn')

    @staticmethod
    def draining():
        """Maintenance asked for, the VIP address still on this node (1.0.186):
        answered on until keepalived has moved it - 20 s at most - so the VPN
        asking the VIP address is not left without an answer meanwhile. Never
        while this node is rebuilt or a backup is put back."""
        if HA_REBUILDING.is_set() or RESTORE_RUNNING.is_set() or not VIP_HEALTH.get('here'):
            return False
        since = VIP_HEALTH.setdefault('drain_since', time.time())
        return time.time() - since < 20

    # ---- one packet -----------------------------------------------------------
    def handle(self, kind, sock, data, peer, arrived):
        ip, port = peer[0], peer[1]
        if ip.startswith('::ffff:'):
            ip = ip[7:]
        self.count('packets')
        self.sum_up()
        # In maintenance nothing is answered (1.0.37): the VPN takes this
        # node for down and asks the other, as it would any node that is.
        m = maintenance_now(self.d.store)
        # Stepped aside for the nodes apart or its clock (1.0.227): silent at once, never
        # answered on while the VIP address moves - a code was let in here and again on the
        # other node, and a right code refused by a clock that is off.
        if m.get('on') and (m.get('split') or m.get('clock') or not self.draining()):
            self.count('maintenance')
            return
        client = self.d.store.client_for(ip)
        try:
            pkt = Packet.parse(data)
        except RadiusError as e:
            self.count('malformed')
            # Only from a client is one written down, and then sparingly:
            # anybody can send junk to the port, from any address.
            if client:
                self.drop(ip, port, '', 'not a RADIUS packet: %s' % e, client=client, sparing=True)
            else:
                with self.unknown_lock:
                    self.quiet['malformed from %s' % ip if len(self.quiet) < 1000
                               else 'malformed, from other addresses'] += 1
            return
        if not client:
            self.count('unknown')
            self.drop(ip, port, pkt.text(1), 'the address %s is not one of the clients' % ip,
                      pkt=pkt, unknown=True)
            return
        secret = (client.get('_secret') or '').encode('utf-8')
        if not secret:
            self.drop(ip, port, pkt.text(1), 'the secret of the client %s cannot be opened '
                      'on this machine' % client['name'], pkt=pkt, client=client)
            return
        # The whole packet in the key (1.0.57), as FreeRADIUS compares it: a
        # made-up packet with the same ident and authenticator from the NAS's
        # address can no longer stand in for the real one.
        key = (ip, port, pkt.ident, pkt.authenticator, kind, hashlib.sha256(data).digest()[:16])
        window = int(CONFIG.get('radius_dup_window_s') or 0)
        seen = self.seen_acct if kind == 'acct' else self.seen
        if window:
            with self.seen_lock:
                got = seen.get(key)
                if got and arrived - got[0] < window:
                    self.count('repeated')
                    # A refusal sent late is given to a repeat once it went
                    # (1.0.136) - before, the NAS's repeats got nothing and it
                    # took the server for dead.
                    again = got[1] if got[1] and time.time() >= (got[2] if len(got) > 2 else 0) \
                        else None
                    hit = True
                else:
                    hit = False
                    seen[key] = (arrived, None)
                    seen.move_to_end(key)
                    # Old ones go from the front; past the limit the oldest go
                    # whatever their age - never a rebuild of the whole table.
                    cut = arrived - window
                    while seen:
                        k0, v0 = next(iter(seen.items()))
                        if v0[0] >= cut and len(seen) <= self.SEEN_MAX:
                            break
                        seen.popitem(last=False)
            if hit:
                # Sent outside the lock (1.0.186): a full send buffer held every
                # packet's look for repeats behind it.
                if again:
                    try:
                        sock.sendto(again, peer)
                    except OSError:
                        pass
                return
        try:
            if kind == 'acct':
                reply = self.accounting(pkt, client, ip, port, secret, arrived)
            elif pkt.code == STATUS_SERVER:
                reply = self.status(pkt, client, ip, port, secret)
            elif pkt.code == ACCESS_REQUEST:
                remember = None
                if window:
                    def remember(b, until=0, key=key):
                        # The answer kept for a repeat the moment it is sent
                        # (1.0.101), not after it is written down: a repeat
                        # coming meanwhile got nothing.
                        with self.seen_lock:
                            if key in seen:
                                seen[key] = (arrived, b, until)
                reply = self.access(pkt, client, ip, port, secret, arrived, sock, peer, remember)
            else:
                # Not proven to come from the client: written down sparingly
                # (1.0.57) - anybody can send it from the NAS's address.
                self.drop(ip, port, pkt.text(1), 'a %s is not something this port answers'
                          % CODE_WORDS.get(pkt.code, 'code %d' % pkt.code), pkt=pkt,
                          client=client, sparing=True)
                reply = None
        except BaseException:
            # Nothing answered: a repeat of it is not swallowed as "repeated"
            # for the whole window (1.0.57).
            if window:
                with self.seen_lock:
                    seen.pop(key, None)
            raise
        # Kept for a repeat before it is sent (1.0.355), not after: a repeat coming in between found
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
        try:
            self.d.store.client_seen(client['id'])
        except Exception as e:                          # noqa: BLE001
            log_sparing('radius-client-seen', 'the client %s could not be marked as seen: %s'
                        % (client['name'], str(e).split('\n')[0][:200]), 'warn')

    SEEN_MAX = 20000

    def sum_up(self):
        """Once a minute, what was only counted, in one line."""
        t = time.time()
        if t - self.quiet_at < 60:
            return
        with self.unknown_lock:
            if t - self.quiet_at < 60:
                return
            said, self.quiet = self.quiet, collections.Counter()
            self.quiet_at = t
            self.drops_this_minute = 0
        if said:
            top = ', '.join('%s: %d' % kv for kv in said.most_common(8))
            try:
                self.d.store.add_event('radius', 'not answered and not written down one by one '
                                       'in the last minute: %d packet(s) - %s'
                                       % (sum(said.values()), top), 'warn')
            except Exception as e:                      # noqa: BLE001
                log('could not write the minute\'s summary: %s' % e, 'warn')

    def drop(self, ip, port, user, reason, pkt=None, client=None, unknown=False,
             sparing=False):
        """A packet that is not answered: written down - for an unknown
        address only once a minute, so a VPN pointed here before it was
        added does not fill the log, and never more than 30 a minute in
        all, so a flood from made-up addresses does not either (1.0.33)."""
        self.count('dropped')
        if unknown or sparing:
            if unknown and not CONFIG.get('radius_unknown_log', 1):
                return
            with self.unknown_lock:
                t = time.time()
                last = self.unknown_said.get(ip, 0)
                if t - last < 60 or self.drops_this_minute >= 30:
                    # Bounded (1.0.57): a flood from made-up addresses made
                    # one key each until the minute was up.
                    self.quiet[(('unknown address %s' if unknown else 'dropped from %s') % ip)
                               if len(self.quiet) < 1000 else 'from other addresses'] += 1
                    return
                self.unknown_said[ip] = t
                self.drops_this_minute += 1
                if len(self.unknown_said) > 4000:
                    # Kept to the newest addresses, so a scan of the port
                    # cannot grow this table without end.
                    newest = sorted(self.unknown_said.items(), key=lambda kv: kv[1])[-2000:]
                    self.unknown_said = dict(newest)
        self.d.store.radius_add({
            'ts': time.time(), 'client': (client or {}).get('name') or '', 'nas_ip': ip,
            'src': '%s:%d' % (ip, port), 'packet': CODE_WORDS.get(pkt.code, '?') if pkt else '?',
            'username': str(user or '')[:190], 'realm': '', 'calling': '', 'called': '',
            'result': 'drop', 'reason': reason[:500], 'otp': '', 'rid': '', 'took_ms': 0,
            'attrs': json.dumps(pkt.words() if pkt else []), 'reply': '[]',
            'steps': json.dumps([{'what': 'answered', 'ok': False, 'said': reason}]),
            'device': '', 'tunnel': ''})
        if unknown:
            self.d.store.add_event('radius', 'a request from %s, which is not a client, was '
                                   'not answered' % ip, 'warn')

    def ma_check(self, pkt, client, secret, ip, port):
        """Whether the Message-Authenticator lets this one through."""
        got = pkt.message_authenticator_ok(secret)
        if got is False:
            self.drop(ip, port, pkt.text(1), 'the Message-Authenticator is wrong: the shared '
                      'secret is not the same as on the client', pkt=pkt, client=client,
                      sparing=True)
            return False
        if got is True:
            # Per address of the client (1.0.57): one device of a range that
            # sends it no longer made it required of all the others. Only an
            # Access-Request's makes it required (1.0.59): a Status-Server
            # always carries one, and a monitor asking that from the NAS's
            # address had every plain PAP request after it dropped.
            if pkt.code == ACCESS_REQUEST and (client['id'], ip) not in self.ma_seen:
                self.ma_seen.add((client['id'], ip))
                # Kept in the database too (1.0.101): a restart, or the other
                # node, no longer forgets that this NAS signs its requests.
                try:
                    # Under this node's name (1.0.101): one key written by
                    # both nodes at once stopped replication on the second.
                    self.d.store.set_meta('maseen:%s:%s:%s' % (node_name(), client['id'], ip),
                                          '1')
                except Exception:                       # noqa: BLE001
                    pass
            return True
        # None: there is none. A client that has sent one before must go on
        # sending one (1.0.33) - what is stripped off on the way, as
        # BlastRADIUS does, is refused.
        sticky = CONFIG.get('radius_ma_sticky', 1) and self.ma_known(client['id'], ip)
        # Proxy-State and no Message-Authenticator: the shape BlastRADIUS
        # needs (CVE-2024-3596), refused as FreeRADIUS's limit_proxy_state
        # does (1.0.57).
        if pkt.code == ACCESS_REQUEST and pkt.all(33):
            self.drop(ip, port, pkt.text(1), 'Proxy-State without a Message-Authenticator '
                      '(the shape of a BlastRADIUS forgery)', pkt=pkt, client=client,
                      sparing=True)
            return False
        # EAP-Message and no Message-Authenticator (1.0.317): RFC 3579 3.2 - silently discarded,
        # not refused (EAP is not taken here either way).
        if pkt.code == ACCESS_REQUEST and pkt.all(79):
            self.drop(ip, port, pkt.text(1), 'EAP-Message without a Message-Authenticator '
                      '(RFC 3579: discarded)', pkt=pkt, client=client, sparing=True)
            return False
        if client.get('require_ma') or pkt.code == STATUS_SERVER or sticky:
            self.drop(ip, port, pkt.text(1), 'there is no Message-Authenticator, and this '
                      'client must send one%s' % (' - it has sent one before' if sticky and
                                                  not client.get('require_ma') else ''),
                      pkt=pkt, client=client, sparing=True)
            return False
        return True

    def ma_known(self, cid, ip):
        """Whether this address of the client has signed a request before -
        here, or on the other node, or before a restart (1.0.101). Looked up
        at most once a minute for an address that has not."""
        if (cid, ip) in self.ma_seen:
            return True
        t = time.time()
        if self.ma_asked.get((cid, ip), 0) > t - 60:
            return False
        if len(self.ma_asked) > 20000:
            self.ma_asked.clear()
        self.ma_asked[(cid, ip)] = t
        try:
            # Each known node's own key looked up by itself (1.0.265), not every maseen: row
            # read with LIKE for each unsigned request of a new address.
            keys = ['maseen:%s:%s:%s' % (n, cid, ip) for n in self.ma_nodes()]
            for r in self.d.store.db.rows('SELECT k FROM meta WHERE k IN (%s)'
                                          % ', '.join('?' for _ in keys), keys):
                if r['k'] in keys:
                    self.ma_seen.add((cid, ip))
                    return True
        except Exception as e:                          # noqa: BLE001
            # Not known is not "it never signed" (1.0.149): the database not
            # answering let an unsigned request past the rule that a client
            # which signs must always sign. Asked again next time, and this
            # request is not answered.
            self.ma_asked.pop((cid, ip), None)
            raise DbError('whether %s signs its requests could not be read: %s' % (ip, e))
        return False

    MA_NODES_S = 60             # the nodes' names read again after this
    MA_NODES_ALL_S = 600        # and the names in the maseen: keys themselves after this

    def ma_nodes(self):
        """The names of the nodes a maseen: key may be under (1.0.265): this node's, those
        with a heartbeat, and - read every 10 min - every name the keys carry (a node renamed
        or gone keeps its keys). Raises where the database cannot say."""
        t = time.time()
        got = getattr(self, '_ma_nodes', None)
        if got is None or t - got[0] > self.MA_NODES_S:
            names = {node_name()}
            names.update(str(n.get('name') or '') for n in ha_nodes(self.d.store))
            every_at, every = (got[2], got[3]) if got else (0.0, set())
            if t - every_at > self.MA_NODES_ALL_S:
                every = set()
                for r in self.d.store.db.rows("SELECT k FROM meta WHERE k LIKE 'maseen:%'"):
                    parts = str(r['k']).split(':', 3)
                    if len(parts) == 4:
                        every.add(parts[1])
                every_at = t
            names.update(every)
            names.discard('')
            got = (t, sorted(names)[:200], every_at, every)
            self._ma_nodes = got
        return got[1]

    def status(self, pkt, client, ip, port, secret):
        if not CONFIG.get('radius_status_server', 1):
            return None
        if not self.ma_check(pkt, client, secret, ip, port):
            return None
        if not self.status_db_ok():
            return None
        self.count('status')
        return build_reply(pkt, ACCESS_ACCEPT, [attr_bytes('Reply-Message', 'otp is alive')],
                           secret, True)

    def status_db_ok(self):
        """Alive only with the database there (1.0.348): without it no sign-in is answered, and a
        balancer asking Status-Server sent them all here. Asked at most every 5 s."""
        now = time.time()
        if now - float(DB_TROUBLE_SEEN.get('at') or 0) < 15:
            return False
        got = getattr(self, '_status_db', None)
        if got and now - got[0] < 5:
            return got[1]
        # The RADIUS server reaches the store through its daemon (1.0.349): self.store is not
        # there, and the AttributeError was taken for a database gone - no Status-Server answered.
        store = getattr(getattr(self, 'd', None), 'store', None)
        if store is None:
            return True
        try:
            store.db.value('SELECT 1')
            good = True
        except Exception:                               # noqa: BLE001
            good = False
        self._status_db = (now, good)
        return good

    def access(self, pkt, client, ip, port, secret, arrived, sock=None, peer=None,
               remember=None):
        if not self.ma_check(pkt, client, secret, ip, port):
            return None
        rid = '%s:%d' % (ip, port)
        user = pkt.text(1)
        try:
            password = pkt.password(secret)
        except RadiusError:
            password = None
        chap = pkt.get(3) is not None
        # Another secret leaves control characters in what comes out (random
        # bytes); a password in another encoding than UTF-8 (cp1250, say)
        # does not, and is refused as before - not left unanswered.
        unreadable = pkt.get(2) is not None and (
            password is None or re.search(r'[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]', password) is not None)
        # Refused all the same, but written down once a minute a client
        # (1.0.186): unsigned, with no password to read (none, CHAP) or one that
        # decodes to U+FFFD - anyone can send such from a NAS's address, and each
        # was a row in the database, uncounted by the sign-in protection.
        OTP_LOG_LATER.sparse = pkt.get(80) is None and (
            pkt.get(2) is None or (password is not None and '\ufffd' in password))
        if unreadable and not chap and pkt.get(80) is None:
            # A password that does not come out (another secret) and nothing
            # proving the packet is the client's: not written down one row a
            # packet (1.0.136) - anyone can send such from the NAS's address,
            # thousands a second. The NAS, had it sent it, could not have
            # read a refusal made with this secret either.
            self.drop(ip, port, user, 'the password cannot be read with this client\'s shared '
                      'secret (and there is no Message-Authenticator)', pkt=pkt,
                      client=client, sparing=True)
            return None
        words = pkt.words()
        w = dict(words)
        state = pkt.get(24)
        # Sign-in protection (1.0.137): a place blocked for guessing is
        # refused at once - nothing of it checked, nothing counted against a
        # token.
        # Never in the way of an answer: whatever goes wrong in it, the
        # request is decided as it would be without it.
        try:
            src = guard_source(w) if guard_on() else ''
            if src and guard_trusted(src):
                src = ''
            blocked = guard_blocked(self.d, src) if src else None
        except Exception as e:                          # noqa: BLE001
            log_sparing('radius-guard', 'the sign-in protection: %s' % e, 'warn')
            src, blocked = '', None
        # Where the person is, for the recovery codes' guard (1.0.149).
        try:
            REQUEST_PLACE.v = guard_source(w)
        except Exception:                               # noqa: BLE001
            REQUEST_PLACE.v = ''
        RADIUS_PROXY_STATE.size = sum(len(ps) + 2 for ps in pkt.all(33))
        try:
            if blocked:
                d = Decision()
                d.user = str(user or '')[:190]
                d.step('sign-in protection', False, '%s is blocked for %s more: %s' % (
                    src, guard_left(blocked[0]), blocked[1]))
                d.refuse('Denied by the token server: too many wrong sign-ins from %s - '
                         'blocked for a while' % src)
            elif state is not None and bytes(state).startswith(CHAL_PREFIX):
                # The code from the second window (1.0.76).
                d = self.d.auth.answer(user, password, bytes(state), client.get('realm') or '',
                                       src=ip, rid=rid, chap=chap, client=client)
            else:
                d = self.d.auth.decide(user, password, client.get('realm') or '', src=ip,
                                       rid=rid, chap=chap, client=client)
        except DbError as e:
            # The database gone (1.0.59): no answer, as a node in maintenance
            # gives none - the VPN asks the other node, where a refusal would
            # have refused everybody until the database was back.
            self.count('no_database')
            # Told to the alerts too (1.0.207): only a DbError out of handle() was,
            # and the common case went unanswered with no word to anybody.
            DB_TROUBLE_SEEN.update(at=time.time(), said=str(e).split('\n')[0][:200])
            log_sparing('radius-db', 'RADIUS requests go unanswered: the database cannot be '
                        'reached (%s)' % str(e).split('\n')[0][:200], 'error')
            return None
        except Exception as e:
            if db_trouble(e):
                # The database there but not answering - locked, full, a
                # statement or a lock that ran out (1.0.149): as when it is
                # gone, no answer. A refusal refused everybody with a right
                # code, and the VPN never asked the other node.
                self.count('no_database')
                DB_TROUBLE_SEEN.update(at=time.time(), said=str(e).split('\n')[0][:200])
                log_sparing('radius-db', 'RADIUS requests go unanswered: the database is not '
                            'answering (%s)' % str(e).split('\n')[0][:200], 'error')
                return None
            # Whatever went wrong inside, the VPN gets an answer - a refusal
            # with the reason written down - rather than silence and a retry.
            log_sparing('radius-decide:%s' % type(e).__name__,
                        'a request for %s could not be decided: %s' % (user, e), 'error')
            d = Decision()
            d.user = str(user or '')
            d.step('the decision', False, 'it could not be made: %s' % e)
            d.refuse('the token server could not decide: %s' % str(e)[:120])
        if getattr(d, 'silent', ''):
            self.count('no_directory')
            log_sparing('radius-nodir', 'RADIUS requests left to the other node: %s' % d.silent, 'warn')
            # Written down as every other (1.0.224): "why was I not let in" answered by its row.
            try:
                self.d.store.radius_add({
                    'ts': arrived, 'client': client['name'], 'nas_ip': ip, 'src': rid,
                    'packet': 'Access-Request', 'username': (d.user or str(user or ''))[:190],
                    'realm': d.realm, 'calling': '', 'called': '', 'result': 'drop',
                    'reason': ('not answered: ' + d.silent)[:1000], 'otp': '', 'rid': rid,
                    'took_ms': int((time.time() - arrived) * 1000), 'attrs': '[]', 'reply': '[]',
                    'steps': json.dumps(d.steps), 'device': '', 'tunnel': ''})
            except Exception:                           # noqa: BLE001
                pass
            return None
        if src and not blocked and guard_is_guess(d):
            try:
                guard_count(self.d, src, d.user or user)
            except Exception as e:                      # noqa: BLE001
                log_sparing('radius-guard', 'the sign-in protection: %s' % e, 'warn')
        pairs = []
        for name, value in d.reply:
            try:
                pairs.append(attr_bytes(name, value))
            except RadiusError as e:
                d.step('the answer', False, str(e))
                # Never an Accept without what limits it (1.0.101): one
                # attribute that cannot be built refuses, not drops.
                if d.result == 'accept':
                    d.refuse('the answer cannot be built whole: %s' % e)
        if d.result == 'accept':
            code = ACCESS_ACCEPT
        elif d.result == 'challenge' and d.state:
            # The second window (1.0.76): the State the VPN sends back with
            # the code, and the words it shows. Nothing that lets in.
            code = ACCESS_CHALLENGE
            pairs = [attr_bytes('State', '0x' + bytes(d.state).hex())]
            said = (d.message or '').encode('utf-8')[:253].decode('utf-8', 'ignore')
            if said:
                pairs.append(attr_bytes('Reply-Message', said))
        else:
            code = ACCESS_REJECT
            # The reason is cut by bytes, not characters, so a reason full of
            # accented letters still fits the attribute; and if the attribute
            # cannot be built for whatever reason the reject still goes out
            # without it rather than the request going unanswered and unlogged.
            pairs = []
            # The reason stays here unless asked for (1.0.33): sent back, a
            # VPN may show it to whoever is signing in - whether the name has
            # a token, whether the code was right and the password not.
            if CONFIG.get('radius_reject_reason'):
                try:
                    said = (d.reason or '').encode('utf-8')[:253].decode('utf-8', 'ignore')
                    if said:
                        pairs = [attr_bytes('Reply-Message', said)]
                except (RadiusError, ValueError) as e:
                    d.step('the answer', False, 'the reason could not be sent along: %s' % e)
                    pairs = []
        try:
            reply = build_reply(pkt, code, pairs, secret, bool(CONFIG.get('radius_reply_ma', 1)))
        except RadiusError as e:
            # Too long with what the realm and the groups add (1.0.44): a
            # refusal still goes out and is written down - never an Accept
            # without the attributes that limit what it lets in to.
            d.step('the answer', False, '%s - refused, since it cannot be sent whole' % e)
            if code == ACCESS_ACCEPT:
                d.refuse('the answer would be longer than a RADIUS packet may be: too many '
                         'reply attributes in the realm and its groups')
                code = ACCESS_REJECT
            reply = build_reply(pkt, code, [], secret, bool(CONFIG.get('radius_reply_ma', 1)))
        # Counted once, as it goes out (1.0.296): an Accept too long to send was counted and
        # taken back, and a counter of /metrics went down - a reset to Prometheus.
        self.count({ACCESS_ACCEPT: 'accept', ACCESS_CHALLENGE: 'challenge'}.get(code, 'reject'))
        took = int((time.time() - arrived) * 1000)
        # The answer goes out before anything is written down (1.0.33): a
        # database that is slow or locked delays the log, not the person -
        # and never leaves a request that was let in without its answer.
        reply = SentReply(reply)
        delay = int(CONFIG.get('radius_reject_delay_ms') or 0) if code == ACCESS_REJECT else 0
        # To the address the request came from, as it came (1.0.36): on a
        # socket listening on :: an IPv4 client is ::ffff:a.b.c.d there, and
        # the bare a.b.c.d could not be sent to - every answer was lost.
        sock = sock or self.socks.get('auth', (None, None, None))[2]
        peer = peer or (ip, port)
        if delay:
            # Waited out by one thread for all of them, not a thread each
            # (1.0.36), and not in a worker: a flood of wrong codes cannot
            # tie up the workers sleeping.
            reply.late = True
            reply.late_until = time.time() + min(delay, 10000) / 1000.0
            # Kept for a repeat now, with when it may go (1.0.306): kept only after it was written
            # down, a repeat coming once the late refusal went - the database slower than the
            # delay - found nothing and was swallowed as "repeated": the NAS got no answer.
            if remember is not None:
                remember(bytes(reply), reply.late_until)
            self.later(min(delay, 10000) / 1000.0, sock, bytes(reply), peer)
        else:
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
        reply.sent = True
        try:
            self.write_down(pkt, client, ip, port, rid, arrived, d, code, reply, took, words, w)
        except Exception as e:                          # noqa: BLE001
            log_sparing('radius-write', 'the request from %s for %s could not be written down: %s'
                        % (ip, d.user, str(e).split('\n')[0][:200]), 'error')
        return reply

    def later(self, wait, sock, data, peer):
        """An answer sent after `wait` seconds, by the one thread that sends
        the late ones. Past 10 000 waiting the newest are sent at once rather
        than kept."""
        with self.late_lock:
            if len(self.late) >= 10000:
                # Dropped, not sent at once (1.0.57): sent at once, a flood
                # of wrong guesses went round the delay. The NAS asks again.
                self.count('late_dropped')
                return
            heapq.heappush(self.late, (time.monotonic() + wait, id(data), sock, data, peer))
            if self.late_thread is None or not self.late_thread.is_alive():
                self.late_thread = threading.Thread(target=self.send_lates, name='radius-late',
                                                    daemon=True)
                self.late_thread.start()
        self.late_wake.set()

    def send_lates(self):
        while not self.stop_flag:
            # Cleared before the queue is looked at, not after the wait: one
            # put in between would otherwise sleep a whole second.
            self.late_wake.clear()
            with self.late_lock:
                due = []
                now = time.monotonic()      # a clock stepped back no longer holds them (1.0.207)
                while self.late and self.late[0][0] <= now:
                    due.append(heapq.heappop(self.late))
                wait = (self.late[0][0] - now) if self.late else 1.0
            for _t, _i, sock, data, peer in due:
                self.send_late(sock, data, peer)
            self.late_wake.wait(max(0.005, min(wait, 1.0)))

    @staticmethod
    def send_late(sock, data, peer):
        try:
            if sock is not None:
                sock.sendto(data, peer)
        except OSError:
            pass

    SPARSE = {}

    def write_down(self, pkt, client, ip, port, rid, arrived, d, code, reply, took, words, w):
        if getattr(OTP_LOG_LATER, 'sparse', False) and d.result != 'accept':
            k = ((client or {}).get('name') or ip, d.reason[:60])
            now = time.time()
            if now - self.SPARSE.get(k, 0) < 60:
                self.count('not_written')
                return
            if len(self.SPARSE) > 5000:
                self.SPARSE.clear()
            self.SPARSE[k] = now
        if d.result == 'accept' and d.token_name:
            self.d.tokens.mark_from(d.token_name, w.get('Calling-Station-Id') or ip,
                                    (client or {}).get('name') or '')
        av = {}
        for name, value in words:
            if name == 'Cisco-AVPair' and '=' in value:
                k, _, v = value.partition('=')
                if k == 'mdm-tlv':
                    k, _, v = v.partition('=')
                av[k] = v
        tunnel = ''
        for name, value in words:
            if name == 'Vendor-3076-Attr-146' and value.startswith('0x'):
                try:
                    tunnel = bytes.fromhex(value[2:]).decode('ascii', 'ignore').strip('\x00')
                except ValueError:
                    pass
        reply_words = [(n, v) for n, v in Packet.parse(bytes(reply)).words()
                       if n != 'Message-Authenticator']
        self.d.store.radius_add({
            'ts': arrived, 'client': client['name'], 'nas_ip': w.get('NAS-IP-Address') or ip,
            'src': rid, 'packet': 'Access-Request',
            'username': d.user[:190] or (pkt.text(1) or '')[:190],
            'realm': d.realm, 'calling': (w.get('Calling-Station-Id') or '')[:190],
            'called': (w.get('Called-Station-Id') or '')[:190], 'result': d.result,
            'reason': d.reason[:1000], 'otp': d.otp[:190], 'rid': rid, 'took_ms': took,
            'attrs': json.dumps(words), 'reply': json.dumps(reply_words),
            'steps': json.dumps(d.steps), 'device': (av.get('computer-name') or '')[:190],
            'tunnel': tunnel[:190]})
        self.ship(pkt, words, reply_words, code, ip, port, rid, arrived)

    def accounting(self, pkt, client, ip, port, secret, arrived):
        if pkt.code == STATUS_SERVER:
            # Asked on the accounting port, answered with an
            # Accounting-Response (RFC 5997 4; 1.0.44).
            if not CONFIG.get('radius_status_server', 1):
                return None
            if not self.ma_check(pkt, client, secret, ip, port):
                return None
            if not self.status_db_ok():
                return None
            self.count('status')
            return build_reply(pkt, ACCOUNTING_RESPONSE, [], secret, True)
        # Sparingly, as on the other port (1.0.59): neither is proven to come
        # from the client, and each one was a row in the database.
        if pkt.code != ACCOUNTING_REQUEST:
            self.drop(ip, port, pkt.text(1), 'only Accounting-Request is answered on this port',
                      pkt=pkt, client=client, sparing=True)
            return None
        if not pkt.accounting_ok(secret):
            self.drop(ip, port, pkt.text(1), 'the authenticator of the accounting request is '
                      'wrong: the shared secret is not the same as on the client', pkt=pkt,
                      client=client, sparing=True)
            return None
        # A Message-Authenticator, where there is one, has to be right too
        # (1.0.59) - over the packet with the authenticator as noughts.
        if pkt.message_authenticator_ok(secret, zero_authenticator=True) is False and \
                pkt.message_authenticator_ok(secret) is not True:
            self.drop(ip, port, pkt.text(1), 'the Message-Authenticator of the accounting '
                      'request is wrong', pkt=pkt, client=client, sparing=True)
            return None
        self.count('accounting')
        words = pkt.words()
        w = dict(words)
        self.d.store.radius_add({
            'ts': arrived, 'client': client['name'], 'nas_ip': w.get('NAS-IP-Address') or ip,
            'src': '%s:%d' % (ip, port), 'packet': 'Accounting-Request',
            'username': (w.get('User-Name') or '')[:190], 'realm': '',
            'calling': (w.get('Calling-Station-Id') or '')[:190],
            'called': (w.get('Called-Station-Id') or '')[:190], 'result': 'acct',
            'reason': (w.get('Acct-Status-Type') or '')[:100], 'otp': '', 'rid': '',
            'took_ms': int((time.time() - arrived) * 1000), 'attrs': json.dumps(words),
            'reply': '[]', 'steps': '[]', 'device': '', 'tunnel': ''})
        if self.d.shipper:
            self.d.shipper.detail_line(ip, 'detail', arrived, self.header(
                'Accounting-Request', ip, port, port_here=self.port_of('acct')) + words)
        return build_reply(pkt, ACCOUNTING_RESPONSE, [], secret, with_ma=False)

    def port_of(self, kind):
        got = self.socks.get(kind)
        return got[1] if got else 0

    @staticmethod
    def header(packet, ip, port, port_here, reply=False):
        """What FreeRADIUS writes first in a detail record under
        `log_packet_header = yes`."""
        if reply:
            return [('Packet-Type', packet), ('Packet-Dst-IP-Address', ip),
                    ('Packet-Dst-IP-Port', str(port))]
        return [('Packet-Type', packet), ('Packet-Src-IP-Address', ip),
                ('Packet-Src-IP-Port', str(port)), ('Packet-Dst-IP-Port', str(port_here))]

    def ship(self, pkt, words, reply_words, code, ip, port, rid, arrived):
        sh = self.d.shipper
        if not sh:
            return
        here = self.port_of('auth')
        ask = self.header('Access-Request', ip, port, here) + words + [('Totp-Request-Id', rid)]
        sh.detail_line(ip, 'auth-detail', arrived, ask)
        answer = self.header(CODE_WORDS[code], ip, port, here, reply=True) + reply_words + [
            ('Totp-Request-Id', rid)]
        sh.detail_line(ip, 'reply-detail', time.time(), answer)

    def count(self, k, n=1):
        with self.counts_lock:
            self.counts[k] += n

    def state(self):
        with self.counts_lock:
            counts = dict(self.counts)
        return {'listening': self.bound, 'trouble': self.trouble, 'counts': counts,
                'queued': self.jobs.qsize() + self.acct_jobs.qsize(),
                'workers': RADIUS_WORKERS_RUNNING[0], 'rcvbuf': dict(self.rcvbuf)}
