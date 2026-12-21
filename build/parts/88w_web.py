

# ---------------------------------------------------------------------------
# The web side (1.0.47): TLS of each node and of the cluster's VIP address,
# and that address itself (VIP, active/standby, held by keepalived).
#
# Everything is kept in the database, so both nodes know all of it:
#   web:vip          the address, its name, the VRRP id, the node it is meant
#                    to be on, each node's interface
#   web:tls:NODE     a node's own certificate, chain, root and TLS settings
#   web:tls:vip      the same for the VIP address's own name
# Keys are sealed with the tokens' key. Each node then asks root for its own
# part of it (otp_web.py, through /var/lib/otp/web/request.json) and keeps
# /run/otp/vip-state up to date for keepalived: whether this node is healthy
# enough to hold the address - its own pages answering /healthz end to end
# (nginx, PHP, the daemon, the database), RADIUS listening, not in
# maintenance, not being upgraded or rebuilt - and whether it is the one the
# address is meant to be on.
# ---------------------------------------------------------------------------
WEB_DIR = STATE_DIR / 'web'
VIP_STATE = RUN_DIR / 'vip-state'
VIP_ROLE = RUN_DIR / 'vip-role'
VIP_HERE_BY_ROLE = bool(os.environ.get('OTP_VIP_HERE_BY_ROLE'))
WEB_HELPER = Path(__file__).parent / 'otp_web.py'
VIP_FAILS_BEFORE = 2
VIP_HEALTH_URL = os.environ.get('OTP_VIP_HEALTH_URL', 'https://127.0.0.1/healthz')                    # checks in a row before it is said unhealthy
TLS_PRESETS = {
    # The ciphers otp has always used: ECDHE only, AEAD only.
    'standard': {'protocols': ['TLSv1.2', 'TLSv1.3'], 'ciphers': (
        'ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:'
        'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:'
        'ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305')},
    # Mozilla's "intermediate": the same and the DHE ones (DH parameters).
    'intermediate': {'protocols': ['TLSv1.2', 'TLSv1.3'], 'ciphers': (
        'ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:'
        'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:'
        'ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:'
        'DHE-RSA-AES128-GCM-SHA256:DHE-RSA-AES256-GCM-SHA384:DHE-RSA-CHACHA20-POLY1305')},
    # Mozilla's "modern": TLS 1.3 alone - its ciphers are not chosen.
    'modern': {'protocols': ['TLSv1.3'], 'ciphers': ''},
}
DH_WORDS = {'none': 'none (ECDHE only needs none)',
            'ffdhe2048': 'RFC 7919 ffdhe2048', 'ffdhe3072': 'RFC 7919 ffdhe3072',
            'ffdhe4096': 'RFC 7919 ffdhe4096', 'gen2048': 'made here, 2048 bits',
            'gen3072': 'made here, 3072 bits (a minute or so)',
            'gen4096': 'made here, 4096 bits (several minutes)'}
WEB_LOCK = threading.Lock()
VIP_HEALTH = {'ok': None, 'why': '', 'fails': 0, 'at': 0.0}


def _json_meta(store, k):
    try:
        got = json.loads(store.get_meta(k) or 'null')
        return got if isinstance(got, dict) else None
    except ValueError:
        return None


def vip_conf(store):
    return _json_meta(store, 'web:vip') or {'on': False}


def tls_profile(store, target):
    return _json_meta(store, 'web:tls:' + target)


def vip_auth():
    """The VRRP password: the same on every node, from the tokens' key."""
    key = sealing_key() or b''
    raw = hmac.new(key, b'otp-vip-vrrp', hashlib.sha256).digest()
    abc = string.ascii_letters + string.digits
    return ''.join(abc[b % len(abc)] for b in raw[:8])


VIP_MOVE_S = 60          # a move asked for by hand, in 'stays' mode, is wanted this long


VIP_MOVE_SEEN = {'key': None, 'mono': 0.0}


def vip_moving(conf):
    """The node a move by hand is going to, while it is still under way - for a minute from when
    this node first saw it (1.0.248): by the clock of the node whose page asked, a node whose
    clock was a minute ahead never saw the move, one behind preferred itself for longer. A move
    of more than five minutes ago by that clock (a row left from before a restart) is none."""
    to = str(conf.get('move_to') or '')
    try:
        at = fnum(conf.get('move_at'))
    except (TypeError, ValueError):
        at = 0.0
    if not to or abs(time.time() - at) > VIP_MOVE_S + 300:
        return ''
    if VIP_MOVE_SEEN['key'] != (to, at):
        VIP_MOVE_SEEN.update(key=(to, at), mono=time.monotonic())
    if time.monotonic() - VIP_MOVE_SEEN['mono'] < VIP_MOVE_S:
        return to
    return ''


def vip_prefer_me(store, conf=None):
    """Is this node the one the address should be on - asked every 3 s.

    'back' (the default): the chosen node, always; the address goes back to it
    as soon as it is healthy. 'stays' (1.0.52): no preference - the node that
    holds it keeps it (keepalived's own state says which: MASTER), until it is
    unhealthy or gone, or until it is moved by hand."""
    conf = conf or vip_conf(store)
    me = node_name()
    if conf.get('mode') != 'stays':
        return vip_prefer(store, conf) == me
    moving = vip_moving(conf)
    if moving:
        return moving == me
    try:
        role = VIP_ROLE.read_text().split()[0]
    except (OSError, IndexError):
        role = ''
    return role == 'MASTER' or (role == '' and vip_here(conf.get('address')))


def vip_prefer(store, conf=None):
    conf = conf or vip_conf(store)
    if conf.get('mode') == 'stays':
        # Whoever holds it now (or is getting it).
        moving = vip_moving(conf)
        if moving:
            return moving
        for n in ha_nodes(store):
            w = web_state(store) if n['me'] else odict(n.get('web'))
            if w.get('vip_here'):
                return n['name']
        return ''
    want = str(conf.get('prefer') or '')
    if want:
        return want
    # Nobody chosen: the first node of the cluster by name - the same answer
    # on both nodes (1.0.59); "this one if it is slot 1" let both pick
    # themselves where the other's name sorted first.
    names = sorted(n['name'] for n in ha_nodes(store))
    return names[0] if names else node_name()


# ---- certificates: read, taken apart, made -----------------------------------
def _openssl(args, data=None, env=None, what='openssl', secret=None):
    """openssl run; a passphrase (`secret`) handed over on a pipe of its own
    (1.0.205), named 'fd:@' in args - never on the command line nor in the
    environment, where /proc keeps it; stdin stays for the data."""
    e = dict(os.environ)
    e.update(env or {})
    fds = ()
    rd = wr = None
    if secret is not None:
        rd, wr = os.pipe()
        args = ['fd:%d' % rd if a == 'fd:@' else a for a in args]
        fds = (rd,)
        os.write(wr, (str(secret) + '\n').encode('utf-8'))
        os.close(wr)
    try:
        # A backup locked or opened (enc) takes as long as the database is large (1.0.234): cut off
        # at two minutes, a large one could not be locked - nor opened to be put back.
        got = subprocess.run(['openssl'] + args, input=data, capture_output=True, env=e,
                             timeout=3600 if args[:1] == ['enc'] else 120, pass_fds=fds)
    finally:
        if rd is not None:
            os.close(rd)
    if got.returncode != 0:
        said = (got.stderr or got.stdout or b'').decode('utf-8', 'replace').strip()
        raise ValueError('%s: %s' % (what, (said.splitlines() or ['openssl said no'])[-1][:200]))
    return got.stdout


TLS_EXPORT_KINDS = {
    # kind: (what it is, its file's ending, the private key in it)
    'pem': ('the certificate, PEM', '.crt', False),
    'fullchain': ('the certificate and its chain, PEM', '-fullchain.pem', False),
    'der': ('the certificate, DER', '.cer', False),
    'p7b': ('the certificate and its chain, PKCS#7', '.p7b', False),
    'pfx': ('the certificate, its chain and its private key, PKCS#12', '.pfx', True),
    'pemkey': ('the certificate, its chain and its private key, PEM (the key locked)', '-with-key.pem', True),
}


def tls_export(prof, kind, passphrase='', legacy=False, which='rsa'):
    """One certificate as a file to download (1.0.191): (bytes, ending). A private
    key in it is always locked with the passphrase - given to openssl on its
    stdin, never on a command line; its file only in a folder of 0700, gone after.
    `which` (1.0.240): the main certificate ('rsa'), the second one beside it ('ec'), or both
    ('both': a .zip of the two, each as asked)."""
    if kind not in TLS_EXPORT_KINDS:
        raise ValueError('pem, fullchain, der, p7b, pfx or pemkey')
    if which in ('ec', 'both'):
        alt = tls_alt(prof)
        if not alt:
            raise ValueError('there is no second (ECDSA) certificate beside this one')
        second = dict(alt, root=prof.get('root') or '')
        if which == 'ec':
            return tls_export(second, kind, passphrase, legacy)
        import zipfile
        a, ending = tls_export(prof, kind, passphrase, legacy)
        b2, _ = tls_export(second, kind, passphrase, legacy)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('rsa' + ending, a)
            z.writestr('ecdsa' + ending, b2)
        return buf.getvalue(), '.zip'
    if which != 'rsa':
        raise ValueError('rsa, ec or both')
    cert = str(prof.get('cert') or '').strip()
    if not cert:
        raise ValueError('no certificate is kept for it')
    chain = '\n'.join(x.strip() for x in (prof.get('chain') or '', prof.get('root') or '') if x and x.strip())
    _what, ending, with_key = TLS_EXPORT_KINDS[kind]
    if kind == 'pem':
        return (cert + '\n').encode(), ending
    if kind == 'fullchain':
        return (cert + '\n' + (chain + '\n' if chain else '')).encode(), ending
    if kind == 'der':
        return _openssl(['x509', '-outform', 'DER'], cert.encode(), what='the certificate'), ending
    with tempfile.TemporaryDirectory(prefix='otp-tlsx-') as t:
        os.chmod(t, 0o700)
        cf = os.path.join(t, 'cert.pem')
        with open(cf, 'w') as f:
            f.write(cert + '\n' + (chain + '\n' if chain else ''))
        if kind == 'p7b':
            return _openssl(['crl2pkcs7', '-nocrl', '-certfile', cf, '-outform', 'DER'],
                            what='the PKCS#7 bundle'), ending
        if len(passphrase) < 10:
            raise ValueError('a passphrase of 10 characters at least locks the private key')
        key = unseal_secret(prof.get('key') or '', 'web:tls') if prof.get('key') else ''
        if not key:
            raise ValueError('the private key is not kept here (made elsewhere, or let go)')
        kf = os.path.join(t, 'key.pem')
        fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(key)
        try:
            if kind == 'pfx':
                args = ['pkcs12', '-export', '-inkey', kf, '-in', cf, '-passout', 'stdin',
                        '-name', (cert_info(cert).get('cn') or 'otp')[:64]]
                if legacy:
                    # Windows before 10 1709 / Server 2016 open no AES PKCS#12.
                    args += ['-keypbe', 'PBE-SHA1-3DES', '-certpbe', 'PBE-SHA1-3DES', '-macalg', 'sha1']
                return _openssl(args, (passphrase + '\n').encode(), what='the PKCS#12 file'), ending
            locked = _openssl(['pkey', '-in', kf, '-aes256', '-passout', 'stdin'],
                              (passphrase + '\n').encode(), what='locking the key').decode()
            return (cert + '\n' + (chain + '\n' if chain else '') + locked).encode(), ending
        finally:
            try:
                with open(kf, 'w') as f:
                    f.write('\0' * len(key))
            except OSError:
                pass


PEM_CERT = re.compile(r'-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+?-----END CERTIFICATE-----')
PEM_KEY = re.compile(r'-----BEGIN ((?:RSA |EC |ENCRYPTED )?PRIVATE KEY)-----[A-Za-z0-9+/=\s:,-]+?'
                     r'-----END \1-----')


def cert_info(pem):
    """What a certificate says of itself, for the pages."""
    out = _openssl(['x509', '-noout', '-subject', '-issuer', '-startdate', '-enddate',
                    '-fingerprint', '-sha256', '-ext', 'subjectAltName', '-nameopt',
                    'RFC2253'], pem.encode(), what='the certificate').decode()
    info = {'san': []}
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if line.startswith('subject='):
            info['subject'] = line[8:].strip()
        elif line.startswith('issuer='):
            info['issuer'] = line[7:].strip()
        elif line.startswith('notBefore='):
            info['not_before'] = _cert_time(line[10:])
        elif line.startswith('notAfter='):
            info['not_after'] = _cert_time(line[9:])
        elif 'Fingerprint=' in line:
            info['fingerprint'] = line.split('=', 1)[1].strip()
        elif 'Subject Alternative Name' in line and i + 1 < len(lines):
            info['san'] = [x.strip().split(':', 1)[-1] for x in lines[i + 1].split(',')
                           if x.strip()]
    info['self_signed'] = info.get('subject') == info.get('issuer')
    cn = re.search(r'(?:^|,)CN=([^,]+)', info.get('subject') or '')
    info['cn'] = cn.group(1) if cn else ''
    try:
        pub = _openssl(['x509', '-noout', '-pubkey'], pem.encode()).decode()
        txt = _openssl(['pkey', '-pubin', '-noout', '-text'], pub.encode()).decode()
        m = re.search(r'\((\d+) bit\)', txt)
        info['key'] = ('%s %s bit' % ('EC' if 'ASN1 OID' in txt or 'NIST' in txt else 'RSA',
                                      m.group(1))) if m else ''
    except ValueError:
        info['key'] = ''
    return info


def _cert_time(text):
    try:
        return datetime.strptime(text.strip().replace('  ', ' '),
                                 '%b %d %H:%M:%S %Y %Z').replace(
            tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def _pub_of_cert(pem):
    return _openssl(['x509', '-noout', '-pubkey'], pem.encode(), what='the certificate')


def _pub_of_key(pem):
    return _openssl(['pkey', '-pubout'], pem.encode(), what='the key')


def key_plain(pem, password=''):
    """A private key without its passphrase, as PEM."""
    return _openssl(['pkey', '-passin', 'fd:@'], pem.encode(), secret=password or '',
                    what='the key (a wrong or missing password?)').decode()


# ---- the whole chain (1.0.269) ----------------------------------------------------------------
# nginx must send the certificate with every authority between it and a root - never the root.
# Browsers fetch a missing intermediate themselves (Authority Information Access - CA Issuers) and
# say nothing; curl, Python, Java, Go, rsyslog, a VPN client, monitoring and the other applications
# do not, and refuse the connection ("unable to get local issuer certificate"). So whatever comes -
# an upload, a PFX, a request signed elsewhere, ACME, acme push - is checked against the system's
# roots, and a chain that does not reach one is completed as browsers do it: the authority fetched
# from its CA Issuers address, four steps at most. What is fetched is only a link to a root of the
# system; a root is never put in the chain.
CHAIN_CA_FILES = ('/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem', '/etc/pki/tls/certs/ca-bundle.crt',
                  '/etc/ssl/certs/ca-certificates.crt')
CHAIN_FETCHED = {}
CHAIN_FETCH_MOST = 262144


def chain_ca_file():
    for f in (os.environ.get('OTP_CHAIN_CA'),) + CHAIN_CA_FILES:
        if f and os.path.isfile(f):
            return f
    return None


def chain_verify(leaf, chain, roots=''):
    """(True, '') when the certificate and the chain lead to a root of the system (or to `roots`,
    a private authority's root given with it); else (False, what openssl said)."""
    ca = chain_ca_file()
    with tempfile.TemporaryDirectory(prefix='otp-chain-') as t:
        def put(name, text):
            p = os.path.join(t, name)
            with open(p, 'w') as f:
                f.write(text)
            return p
        bundle = ''
        if ca:
            try:
                with open(ca) as f:
                    bundle = f.read()
            except OSError:
                bundle = ''
        bundle += '\n' + (roots or '')
        if '-----BEGIN CERTIFICATE-----' not in bundle:
            return False, 'the system has no list of root authorities to check against'
        args = ['verify', '-CAfile', put('ca.pem', bundle)]
        if chain.strip():
            args += ['-untrusted', put('chain.pem', chain)]
        args.append(put('leaf.pem', leaf))
        try:
            _openssl(args, what='the chain')
            return True, ''
        except ValueError as e:
            return False, re.sub(r'(error )?\S*otp-chain-\S*:\s*', '', str(e))[:300]


def aia_issuer_url(pem):
    """The CA Issuers address of a certificate."""
    try:
        out = _openssl(['x509', '-noout', '-ext', 'authorityInfoAccess'], pem.encode(),
                       what='the certificate').decode('utf-8', 'replace')
    except ValueError:
        return ''
    m = re.search(r'CA Issuers\s*-\s*URI:(https?://\S+)', out)
    return m.group(1) if m else ''


# The cloud's metadata services not on a link-local address (1.0.271): AWS's IPv6 one. Private
# addresses stay allowed - an AD CS publishes its CA Issuers on the inside.
AIA_METADATA = frozenset(('fd00:ec2::254',))
AIA_NAT64 = ipaddress.ip_network('64:ff9b::/96')


def aia_url_ok(url):
    """A CA Issuers address otp asks (1.0.270): http or https on their own ports, never this
    machine, a link-local address (the cloud's metadata service) or a broadcast one - the address
    comes from a certificate that was sent, and an acme push key's holder makes those."""
    u = urllib.parse.urlsplit(str(url or ''))
    if u.scheme not in ('http', 'https') or not u.hostname:
        raise ValueError('not an http(s) address')
    if os.environ.get('OTP_AIA_LOCAL') == '1':
        return              # the tests: an authority served on this machine, on a port of its own
    try:
        port = u.port
    except ValueError:
        raise ValueError('not an address')
    if port not in (None, 80, 443):
        raise ValueError('a CA Issuers address on port %d - only 80 and 443 are asked' % port)
    try:
        addrs = {a[4][0] for a in socket.getaddrinfo(u.hostname, port or 80, proto=socket.IPPROTO_TCP)}
    except (OSError, UnicodeError):
        return              # not found here: through the proxy, or not at all
    for a in addrs:
        try:
            ip = ipaddress.ip_address(a.split('%')[0])
        except ValueError:
            continue
        if getattr(ip, 'ipv4_mapped', None):
            ip = ip.ipv4_mapped
        elif ip.version == 6 and ip in AIA_NAT64:
            # An IPv4 address in NAT64's form (1.0.271): 64:ff9b::a9fe:a9fe is 169.254.169.254.
            ip = ipaddress.ip_address(int(ip) & 0xffffffff)
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or \
                (ip.version == 4 and ip.is_reserved) or str(ip) in AIA_METADATA:
            raise ValueError('%s is %s - not asked' % (u.hostname, a))


def aia_fetch(url):
    """The certificates at a CA Issuers address - DER, PEM or PKCS#7 - as PEM (kept a day; an
    answer of none kept ten minutes)."""
    got = CHAIN_FETCHED.get(url)
    if got and time.time() - got[0] < (86400 if got[1] else 600):
        return got[1]
    if not re.match(r'^https?://[A-Za-z0-9.\[\]:-]+(:\d+)?/\S*\Z', url):
        return []
    # Fifteen seconds for each step and thirty in all: a server that sends a byte now and then
    # never holds an upload, an ACME renewal or an acme push.
    until = time.time() + 30
    raw = b''
    with url_open(urllib.request.Request(url, headers={'User-Agent': 'otp/%s' % __version__}),
                  timeout=15, purpose='acme', check=aia_url_ok) as r:
        while len(raw) <= CHAIN_FETCH_MOST:
            part = r.read(16384)
            if not part:
                break
            raw += part
            if time.time() > until:
                raise ValueError('it took more than 30 seconds')
    if len(raw) > CHAIN_FETCH_MOST:
        return []
    pems = []
    if b'-----BEGIN' in raw:
        text = raw.decode('ascii', 'replace')
        if '-----BEGIN PKCS7-----' in text:
            try:
                text = _openssl(['pkcs7', '-print_certs'], raw, what='PKCS#7').decode('ascii', 'replace')
            except ValueError:
                text = ''
        pems = [m.group(0) for m in PEM_CERT.finditer(text)]
    else:
        for args in (['x509', '-inform', 'DER'], ['pkcs7', '-inform', 'DER', '-print_certs']):
            try:
                text = _openssl(args, raw, what='the authority').decode('ascii', 'replace')
            except ValueError:
                continue
            pems = [m.group(0) for m in PEM_CERT.finditer(text)]
            if pems:
                break
    if len(CHAIN_FETCHED) > 100:
        CHAIN_FETCHED.clear()
    CHAIN_FETCHED[url] = (time.time(), pems[:6])
    return pems[:6]


def _cn_of(dn):
    m = re.search(r'(?:^|,)\s*CN\s*=\s*([^,]+)', str(dn or ''))
    return (m.group(1) if m else str(dn or '?')).strip()[:200]


def chain_order(leaf, certs):
    """(the chain from the certificate up - each the issuer of the one before it -, the rest)."""
    infos = {c: cert_info(c) for c in certs}
    rest, out, at = list(certs), [], cert_info(leaf)
    while rest:
        nxt = next((c for c in rest if infos[c].get('subject') == at.get('issuer')
                    and not infos[c].get('self_signed')), None)
        if not nxt:
            break
        out.append(nxt)
        rest.remove(nxt)
        at = infos[nxt]
    return out, rest


def chain_complete(leaf, chain_out, roots=''):
    """The chain checked against the system's roots and, where it does not reach one, completed
    from the CA Issuers addresses: (the chain, its state - {'ok': True|False|None, 'words',
    'fetched', 'missing', 'private_root'}). Never raises (1.0.270): an upload, an ACME renewal and
    an acme push go on with the chain as it came, and the state says it was not checked."""
    try:
        return _chain_complete(leaf, chain_out, roots)
    except Exception as e:                              # noqa: BLE001
        return chain_out, {'ok': None, 'fetched': [],
                           'words': 'the chain could not be checked: %s' % (str(e)[:200] or e.__class__.__name__)}


def _chain_complete(leaf, chain_out, roots=''):
    leaf = leaf.strip() + '\n'
    leaf_info = cert_info(leaf)
    if leaf_info.get('self_signed'):
        return chain_out, {'ok': None, 'fetched': [],
                           'words': 'self-signed - no chain; whoever connects must trust this certificate itself'}
    # The walk goes on from the top of the chain that leads up from the certificate (1.0.270): an
    # authority sent beside it that is not of its chain (the other key's, an old one) was taken
    # for the top, and a public chain was told to be a private CA's.
    ordered, extra = chain_order(leaf, [c for c in chain_out if c.strip()])
    joined = lambda xs: ''.join(c.strip() + '\n' for c in xs)
    ok, why = chain_verify(leaf, joined(ordered + extra), roots)
    fetched, chain = [], list(ordered)
    tried, root_seen, root_pem = 0, '', ''
    while not ok and tried < 4:
        tried += 1
        last = chain[-1] if chain else leaf
        info = cert_info(last)
        if info.get('self_signed'):
            break
        url = aia_issuer_url(last)
        if not url:
            why = '%s names no CA Issuers address to fetch it from' % (info.get('cn') or 'the certificate')
            break
        try:
            got = aia_fetch(url)
            got_infos = [(c, cert_info(c)) for c in got]
        except Exception as e:                          # noqa: BLE001
            why = 'the authority %s could not be fetched from %s: %s' % (_cn_of(info.get('issuer')), url,
                                                                         str(e)[:120])
            break
        hit = next(((c, i) for c, i in got_infos if i.get('subject') == info.get('issuer')), None)
        if not hit:
            why = '%s does not hold the authority %s' % (url, _cn_of(info.get('issuer')))
            break
        nxt, ni = hit
        if ni.get('self_signed'):
            root_seen, root_pem = ni.get('cn') or ni.get('subject'), nxt
            break                       # a root: never sent - it has to be the system's own
        chain.append(nxt)
        fetched.append(ni.get('cn') or ni.get('subject'))
        ok, why = chain_verify(leaf, joined(chain + extra), roots)
    out = chain + extra
    n = len(chain)
    if ok:
        top = cert_info(chain[-1] if chain else leaf).get('issuer')
        words = 'complete - %d certificate%s up to %s' % (n + 1, '' if n == 0 else 's', _cn_of(top))
        if fetched:
            words += ' (fetched: %s - it was not sent with the certificate)' % ', '.join(fetched)
        if roots and not chain_verify(leaf, joined(out))[0]:
            words += ' - a private root: only clients that trust it take it'
        return out, {'ok': True, 'words': words, 'fetched': fetched}
    if root_seen:
        # The root reached: a private one only when the chain checks with it trusted - else what
        # openssl said is the reason (an authority out of date, a list of roots missing).
        ok2, why2 = chain_verify(leaf, joined(out), (roots or '') + '\n' + root_pem)
        known = False
        try:
            ca = chain_ca_file()
            if ca:
                with open(ca, 'rb') as f:
                    flat = re.sub(rb'\s+', b'', f.read(64 * 1048576))
                body = re.sub(r'-----[A-Z ]+-----|\s+', '', root_pem).encode('ascii', 'replace')
                known = bool(body) and body in flat
        except OSError:
            known = False
        if ok2 and not known:
            return out, {'ok': False, 'fetched': fetched, 'missing': '', 'private_root': root_seen,
                         'words': 'it leads to %s, a root the system does not trust (a private CA?) - the chain is '
                                  'complete; the clients (curl, a VPN client, monitoring) must trust that root, '
                                  'or upload its root here' % root_seen}
        return out, {'ok': False, 'fetched': fetched, 'missing': '',
                     'words': 'the chain up to %s does not check: %s' % (root_seen, (why2 if not ok2 else why)[:200])}
    last = cert_info(chain[-1] if chain else leaf)
    return (out if fetched else chain_out), {
        'ok': False, 'fetched': fetched, 'missing': _cn_of(last.get('issuer')),
        'words': 'incomplete - the authority %s is not sent and could not be completed (%s); curl, Python, '
                 'a VPN client and other clients refuse it - only browsers fetch it themselves; upload the '
                 'certificate with its chain, or the missing authority' % (_cn_of(last.get('issuer')), why[:200])}


def web_self_check(prof, port=443, host='127.0.0.1'):
    """After nginx took it (1.0.269): connected to as a client that fetches nothing (curl, a VPN
    client) - the system's roots, and the root kept with a private certificate - whether what it
    sends is enough."""
    info = prof.get('info') or {}
    if not prof.get('cert') or info.get('self_signed'):
        return None
    name = next((n for n in info.get('san') or [] if n and '*' not in n), '') or info.get('cn') or ''
    ctx = ssl.create_default_context()
    ca = chain_ca_file()
    if ca:
        ctx.load_verify_locations(cafile=ca)
    if prof.get('root'):
        try:
            ctx.load_verify_locations(cadata=prof['root'])
        except (ssl.SSLError, ValueError):
            pass
    ctx.check_hostname = False
    try:
        with socket.create_connection((host, port), timeout=8) as raw:
            with ctx.wrap_socket(raw, server_hostname=name or None):
                pass
        return {'ok': True, 'at': time.time(),
                'words': 'checked as a client that fetches nothing: the whole chain is sent'}
    except ssl.SSLCertVerificationError as e:
        return {'ok': False, 'at': time.time(),
                'words': 'a client that fetches nothing (curl, a VPN client) refuses what nginx sends: %s'
                         % str(e.verify_message or e)[:200]}
    except (OSError, ssl.SSLError) as e:
        return {'ok': None, 'at': time.time(), 'words': 'what nginx sends could not be checked: %s' % str(e)[:200]}


WEB_SELF = {'at': None, 'busy': False, 'vip': None}


def web_self_tick(store, st):
    """Once after each time root put this node's part in: nginx checked as a client that fetches
    nothing - this node's own certificate on its own name, and the VIP's on the VIP address by the
    node that holds it (also when it comes over to this node); a refusal is an event (and stays on
    the card) - never silence."""
    if WEB_SELF['busy'] or st.get('state') != 'done':
        return
    v = vip_conf(store)
    vaddr = str(v.get('address') or '').split('/')[0]
    here = bool(v.get('on') and vaddr and vip_here(v.get('address')))
    vip_key = (st.get('at'), here, vaddr) if here else None
    todo = []
    if WEB_SELF['at'] != st.get('at'):
        WEB_SELF['at'] = st.get('at')
        prof = tls_profile(store, node_name()) or {}
        if prof.get('cert') and not odict(prof.get('info')).get('self_signed'):
            todo.append(('web:selfcheck:' + node_name(), prof, '127.0.0.1', node_name()))
    if vip_key != WEB_SELF['vip']:
        WEB_SELF['vip'] = vip_key
        vprof = tls_profile(store, 'vip') or {}
        if here and vprof.get('cert') and not odict(vprof.get('info')).get('self_signed'):
            todo.append(('web:selfcheck:vip', vprof, vaddr, 'the VIP address (%s, on %s)' % (vaddr, node_name())))
    if not todo:
        return
    WEB_SELF['busy'] = True

    def go():
        try:
            for k, prof, host, who in todo:
                got = web_self_check(prof, host=host)
                if got is None:
                    continue
                got['node'] = node_name()
                old = _json_meta(store, k) or {}
                store.set_meta(k, json.dumps(got))
                if got.get('ok') is False and old.get('words') != got['words']:
                    store.add_event('settings', '%s: %s' % (who, got['words']), 'warn')
                    log('%s: %s' % (who, got['words']), 'warn')
        except Exception as e:                          # noqa: BLE001
            log_sparing('web-self', 'checking what nginx sends: %s' % e, 'warn', every=3600)
        finally:
            WEB_SELF['busy'] = False
    threading.Thread(target=go, name='otp-web-self', daemon=True).start()


def cert_bundle(cert='', key='', chain='', root='', pfx=b'', password='', pending_key=''):
    """Whatever was sent - one PEM with everything in it, separate parts, or
    a PFX / PKCS#12 with or without a password - as the parts nginx needs:
    the certificate, its key, the chain up from it, the root. The key is the
    certificate's own or nothing is taken."""
    certs, keys = [], []
    if pfx:
        got = None
        for extra in ([], ['-legacy']):
            try:
                got = _openssl(['pkcs12', '-nodes', '-passin', 'fd:@'] + extra, pfx,
                               secret=password or '', what='the PFX / PKCS#12 file')
                break
            except ValueError as e:
                last = e
        if got is None:
            raise ValueError('%s - is the password right?' % last)
        text = got.decode('utf-8', 'replace')
        certs += [m.group(0) for m in PEM_CERT.finditer(text)]
        keys += [m.group(0) for m in PEM_KEY.finditer(text)]
    for part in (cert, chain, root, key):
        part = str(part or '')
        certs += [m.group(0) for m in PEM_CERT.finditer(part)]
        keys += [m.group(0) for m in PEM_KEY.finditer(part)]
    if not certs:
        raise ValueError('no certificate was found in what was sent (PEM, or a PFX / PKCS#12 '
                         'file)')
    if len(keys) > 1:
        raise ValueError('more than one private key was sent')
    if keys:
        key_pem = key_plain(keys[0], password)
    elif pending_key:
        key_pem = pending_key
    else:
        raise ValueError('no private key came with it: send the key too (or the PFX), or make '
                         'the request here first so the key is waiting')
    want = _pub_of_key(key_pem)
    leaf = next((c for c in certs if _pub_of_cert(c) == want), None)
    if not leaf:
        raise ValueError('none of the certificates is the one of this key')
    others = [c for c in certs if c != leaf]
    infos = {c: cert_info(c) for c in others}
    roots = [c for c in others if infos[c]['self_signed']]
    roots += [m.group(0) for m in PEM_CERT.finditer(str(root or '')) if m.group(0) not in roots]
    inter = [c for c in others if c not in roots]
    # The chain in order: each the issuer of the one before it.
    chain_out, at = [], cert_info(leaf)
    while inter:
        nxt = next((c for c in inter if infos[c].get('subject') == at.get('issuer')), None)
        if not nxt:
            chain_out += inter
            break
        chain_out.append(nxt)
        inter.remove(nxt)
        at = infos[nxt]
    info = cert_info(leaf)
    # Checked against the system's roots (and the root given) and completed from the CA Issuers
    # addresses (1.0.269): sent without its intermediate, every client but a browser refused it.
    chain_out, state = chain_complete(leaf, chain_out, ''.join(c + '\n' for c in roots))
    verify = 'ok' if state.get('ok') else ('' if state.get('ok') is None else state.get('words') or '')
    return {'cert': leaf + '\n', 'chain': ''.join(c.strip() + '\n' for c in chain_out),
            'root': ''.join(c + '\n' for c in roots), 'key': key_pem, 'info': info,
            'chain_info': [cert_info(c) for c in chain_out],
            'root_info': [cert_info(c) for c in roots], 'verify': verify, 'chain_state': state}


def cert_bundles(cert='', key='', chain='', root='', pfx=b'', password='', pending_key='',
                 pfx2=b'', password2=''):
    """As cert_bundle - and, when two keys came (1.0.240: an RSA and an ECDSA certificate of the
    same names, in the PEM or as two PFX files), both: (the RSA one, the ECDSA one as a second
    certificate beside it) - as ACME's "both" keeps them. One key: (the bundle, None), as until
    now."""
    texts = []
    for blob, pw in ((pfx, password), (pfx2, password2 or password)):
        if not blob:
            continue
        got = None
        for extra in ([], ['-legacy']):
            try:
                got = _openssl(['pkcs12', '-nodes', '-passin', 'fd:@'] + extra, blob,
                               secret=pw or '', what='the PFX / PKCS#12 file')
                break
            except ValueError as e:
                last = e
        if got is None:
            raise ValueError('%s - is the password right?' % last)
        texts.append(got.decode('utf-8', 'replace'))
    keys = []
    for part in texts + [str(cert or ''), str(chain or ''), str(root or ''), str(key or '')]:
        keys += [m.group(0) for m in PEM_KEY.finditer(part)]
    if len(keys) <= 1 and not pfx2:
        return cert_bundle(cert, key, chain, root, pfx, password, pending_key), None
    if len(keys) != 2:
        raise ValueError('two certificates come with two keys - one RSA, one ECDSA (%d key(s) '
                         'came)' % len(keys))
    certs = []
    for part in texts + [str(cert or ''), str(chain or ''), str(root or '')]:
        certs += [m.group(0) for m in PEM_CERT.finditer(part) if m.group(0) not in certs]
    plain = [key_plain(k, password) for k in keys]
    leaves = []
    for k in plain:
        want = _pub_of_key(k)
        leaf = next((c for c in certs if _pub_of_cert(c) == want), None)
        if not leaf:
            raise ValueError('one of the two keys has no certificate of its own among those sent')
        leaves.append(leaf)
    got = []
    for i, k in enumerate(plain):
        rest = [c for c in certs if c != leaves[1 - i]]
        got.append(cert_bundle(cert='\n'.join(rest), key=k))
    kinds = [str(g['info'].get('key') or '').split(' ')[0] for g in got]
    if sorted(kinds) != ['EC', 'RSA']:
        raise ValueError('two certificates: one with an RSA key and one with an ECDSA key '
                         '(these are %s)' % ' and '.join(kinds))
    main, alt = (got[0], got[1]) if kinds[0] == 'RSA' else (got[1], got[0])
    names = lambda g: sorted(set([g['info'].get('cn') or ''] + list(g['info'].get('san') or [])) - {''})
    if names(main) != names(alt):
        raise ValueError('the two certificates are not of the same names (%s / %s)'
                         % (', '.join(names(main)), ', '.join(names(alt))))
    return main, alt


def _san_ext(names):
    out = []
    for n in names:
        n = str(n).strip()
        if not n:
            continue
        try:
            plain_ip(n, 'address')
            out.append('IP:' + n)
        except ValueError:
            if not re.match(r'^(\*\.)?[A-Za-z0-9.-]{1,253}\Z', n):
                raise ValueError('%r is not a name or an address' % n)
            out.append('DNS:' + n)
    return ','.join(out)


def _subject(cn, org='', unit='', country='', city=''):
    def esc(v):
        return re.sub(r'([/\\=+,])', r'\\\1', str(v).strip())
    if not cn or not re.match(r'^[A-Za-z0-9*.-]{1,64}\Z', cn):
        raise ValueError('the common name is a host name')
    s = '/CN=' + esc(cn)
    if org:
        s += '/O=' + esc(org)
    if unit:
        s += '/OU=' + esc(unit)
    if city:
        s += '/L=' + esc(city)
    if country:
        if not re.match(r'^[A-Za-z]{2}\Z', country):
            raise ValueError('the country is two letters (CZ)')
        s += '/C=' + country.upper()
    return s


def new_key(kind):
    # ECDSA P-256 or P-384, RSA 2048, 3072 or 4096 (1.0.196): what Let's Encrypt
    # takes for a certificate.
    curve = {'ec': 'P-256', 'ec256': 'P-256', 'ec384': 'P-384'}.get(kind)
    if curve:
        return _openssl(['genpkey', '-algorithm', 'EC', '-pkeyopt',
                         'ec_paramgen_curve:%s' % curve]).decode()
    bits = {'rsa2048': 2048, 'rsa3072': 3072, 'rsa4096': 4096}.get(kind)
    if not bits:
        raise ValueError('the key is ec (P-256), ec384, rsa2048, rsa3072 or rsa4096')
    return _openssl(['genpkey', '-algorithm', 'RSA', '-pkeyopt',
                     'rsa_keygen_bits:%d' % bits]).decode()


def make_csr(cn, names, kind='rsa2048', **subject):
    key = new_key(kind)
    with tempfile.TemporaryDirectory(prefix='otp-csr-') as t:
        kf = os.path.join(t, 'k.pem')
        with open(kf, 'w') as f:
            f.write(key)
        # A name longer than a CN may be (64) goes in the names alone (1.0.205), as
        # Let's Encrypt takes it - refused here, after the CA had been asked.
        long_ = len(cn or '') > 64 and re.match(r'^[A-Za-z0-9*.-]{1,253}\Z', cn or '')
        csr = _openssl(['req', '-new', '-key', kf, '-subj', '/' if long_ else _subject(cn, **subject),
                        '-addext', 'subjectAltName=' + _san_ext([cn] + list(names))],
                       what='the request').decode()
    return key, csr


def make_selfsigned(cn, names, days=825, kind='rsa2048', **subject):
    key = new_key(kind)
    with tempfile.TemporaryDirectory(prefix='otp-crt-') as t:
        kf = os.path.join(t, 'k.pem')
        with open(kf, 'w') as f:
            f.write(key)
        crt = _openssl(['req', '-new', '-x509', '-key', kf, '-days', str(int(days)), '-subj',
                        _subject(cn, **subject), '-addext',
                        'subjectAltName=' + _san_ext([cn] + list(names))],
                       what='the certificate').decode()
    return key, crt


# ---- the TLS of a target, kept ---------------------------------------------------------
def tls_targets(store):
    names = sorted(set([node_name()] + [n['name'] for n in ha_nodes(store)]))
    return names + ['vip']


def tls_save(store, target, prof, by):
    prof = dict(prof)
    prof['at'] = time.time()
    prof['by'] = by
    store.set_meta('web:tls:' + target, json.dumps(prof))


def tls_view(prof):
    """A profile as the pages may see it: no key."""
    if not prof:
        return None
    out = {k: v for k, v in prof.items() if k not in ('key', 'pending_key', 'alt')}
    out['has_key'] = bool(prof.get('key'))
    alt = tls_alt(prof)
    if alt:
        # The second certificate (1.0.196): what it is, never its key.
        out['alt'] = {'info': alt.get('info') or {}, 'chain_state': alt.get('chain_state') or None}
    out['pending'] = bool(prof.get('pending_key'))
    return out


def tls_policy_checked(b):
    preset = str(b.get('preset') or 'standard')
    if preset not in list(TLS_PRESETS) + ['custom']:
        raise ValueError('the TLS settings are standard, intermediate, modern or custom')
    out = {'preset': preset}
    if preset == 'custom':
        prot = b.get('protocols') or []
        if not isinstance(prot, list) or not prot or \
                any(p not in ('TLSv1.2', 'TLSv1.3') for p in prot):
            raise ValueError('the protocols are TLSv1.2 and/or TLSv1.3')
        out['protocols'] = [p for p in ('TLSv1.2', 'TLSv1.3') if p in prot]
        ciphers = str(b.get('ciphers') or '').strip()
        if ciphers:
            if not re.match(r'^[A-Za-z0-9_+!@=:.-]{1,2000}\Z', ciphers):
                raise ValueError('the ciphers are an OpenSSL cipher list')
            _openssl(['ciphers', ciphers], what='OpenSSL does not know that cipher list')
        out['ciphers'] = ciphers
    dh = str(b.get('dh') or 'none')
    if dh not in DH_WORDS:
        raise ValueError('the DH parameters are one of %s' % ', '.join(DH_WORDS))
    out['dh'] = dh
    out['prefer'] = bool(b.get('prefer'))
    try:
        # Not said is the two years nginx is shipped with (1.0.94), not none:
        # the first TLS change on the pages dropped HSTS without a word.
        hv = b.get('hsts')
        out['hsts'] = max(0, min(63072000, int(hv) if hv not in (None, '') else 63072000))
    except (TypeError, ValueError):
        raise ValueError('HSTS is a number of seconds')
    hisec_tls(out)                          # 1.0.168
    return out


def tls_alt_for(cert):
    """What ties the ECDSA certificate to its RSA one (1.0.196): a certificate put
    in another way - uploaded, self-signed - leaves the second one out."""
    first = PEM_CERT.search(str(cert or ''))
    return hashlib.sha256((first.group(0) if first else str(cert or '')).strip().encode()).hexdigest()[:32]


def tls_alt(prof):
    a = (prof or {}).get('alt') or {}
    if a.get('cert') and a.get('key') and (prof or {}).get('cert') and \
            a.get('for') == tls_alt_for(prof['cert']):
        return a
    return None


def tls_alt_ran_out(alt, now=None):
    """Whether the second certificate has run out (1.0.332)."""
    info = (alt or {}).get('info') or {}
    end = info.get('not_after')
    if not end:
        try:
            end = (cert_info(PEM_CERT.search(alt.get('cert') or '').group(0)) or {}).get('not_after')
        except (AttributeError, ValueError, TypeError):
            end = None
    try:
        return bool(end) and float(end) < (time.time() if now is None else now)
    except (TypeError, ValueError):
        return False


def tls_resolved(prof):
    """What root is handed for a profile: the parts and the lines."""
    if not prof:
        return None
    preset = prof.get('preset') or 'standard'
    p = TLS_PRESETS.get(preset) or {'protocols': prof.get('protocols') or ['TLSv1.2', 'TLSv1.3'],
                                    'ciphers': prof.get('ciphers') or ''}
    out = {'protocols': p['protocols'], 'ciphers': p['ciphers'], 'prefer': bool(prof.get('prefer')),
           'dh': prof.get('dh') or 'none',
           'hsts': int(prof['hsts']) if prof.get('hsts') not in (None, '') else 63072000}
    if prof.get('cert') and prof.get('key'):
        out.update(cert=prof['cert'], chain=prof.get('chain') or '', root=prof.get('root') or '',
                   key=unseal_secret(prof['key'], 'web:tls'))
        # A second certificate of the same names (1.0.196, ACME's "both"): ECDSA
        # beside the RSA one - nginx gives each client the one it takes.
        alt = tls_alt(prof)
        if alt and tls_alt_ran_out(alt):
            # Not given to nginx once run out (1.0.332): it went on offering it to every client
            # that takes ECDSA - most browsers - while the RSA one was good.
            alt = None
        if alt:
            out['alt'] = {'cert': alt['cert'], 'chain': alt.get('chain') or '',
                          'key': unseal_secret(alt['key'], 'web:tls')}
    return out


# ---- what this node asks of root, and how it went -------------------------------------
def vip_plain(addr, like=''):
    """An address as keepalived takes it: itself, or a host name's first address
    of the VIP's family (1.0.209); '' when there is none."""
    addr = str(addr or '').strip()
    if not addr:
        return ''
    try:
        return str(ipaddress.ip_address(addr))
    except ValueError:
        pass
    want = (_fam(like) if like else 0) or 4
    for a in addresses_cached(addr):
        try:
            if ipaddress.ip_address(a.split('%')[0]).version == want:
                return a.split('%')[0]
        except ValueError:
            continue
    return ''


def vip_of_family(addr, vip_address):
    """Whether addr is a plain address of the VIP address's family (1.0.262)."""
    try:
        return ipaddress.ip_address(str(addr or '')).version == \
            ipaddress.ip_interface(str(vip_address or '')).version
    except ValueError:
        return False


def vip_pick(cands, vip_address, skip=()):
    """The first of cands of the VIP address's family - one in its network first - or ''."""
    try:
        net = ipaddress.ip_interface(str(vip_address or ''))
    except ValueError:
        return ''
    good = []
    for c in cands:
        try:
            a = ipaddress.ip_address(str(c or '').split('/')[0].split('%')[0])
        except ValueError:
            continue
        if a.version != net.version or a.is_loopback or a.is_link_local or a.is_unspecified or \
                str(a) in skip or a == net.ip or str(a) in good:
            continue
        good.append(str(a))
    for a in good:
        if ipaddress.ip_address(a) in net.network:
            return a
    return good[0] if good else ''


def vip_family_fix(store, vip):
    """This node's and the other node's address told keepalived of the VIP address's family
    (1.0.262): a cluster on IPv6 with an IPv4 VIP address (or the other way round) sent root a
    pair of the other family - refused whole, at every turn: no certificate, keepalived or
    firewall rule reached this node again. Another address of the family taken - this machine's
    own, the other node's from its heartbeat or what it says its network is; none, '' (the VIP
    address waits, said so)."""
    addr = vip.get('address')
    skip = set()
    for x in (addr, vip.get('address6')):
        try:
            skip.add(str(ipaddress.ip_interface(str(x)).ip))
        except ValueError:
            pass
    if vip.get('own') and not vip_of_family(vip['own'], addr):
        try:
            mine = sorted(local_addresses())
        except Exception:                               # noqa: BLE001
            mine = []
        vip['own'] = vip_pick([node_address()] + mine, addr, skip)
    if vip.get('peer') and not vip_of_family(vip['peer'], addr):
        me = node_name()
        cands = [vip_plain((ha_peer_node() if 'ha_peer_node' in globals() else CONFIG.get('ha_peer')), addr), vip_plain(vip_peer_seen(store), addr)]
        for n in ha_nodes(store):
            if n['name'] == me:
                continue
            live = odict(odict((_meta_json(store, 'net:now:' + n['name']) or {}).get('data')).get('live'))
            cands += [odict(a).get('addr') for a in (live.get('addrs4') or []) + (live.get('addrs6') or [])]
        vip['peer'] = vip_pick(cands, addr, skip | {vip.get('own') or ''})
    return vip


def vip_peer_seen(store):
    """The other node's address as its heartbeat says, when ha_peer is not set
    (a cluster of one shared database)."""
    me = node_name()
    for n in ha_nodes(store):
        if n['name'] != me and n.get('address') and dbguard_node_ok(store, n['name']):
            return n['address']
    return ''


def vip_peer_published(store, like='', most=600):
    """The other node's ha_address as it publishes it itself (its 'net:now' row, 1.0.262), from
    a row of the last ten minutes only (written when the pages read the network, a job or a
    trial - an old one names an address it had), and of the VIP address's family - '' else."""
    me = node_name()
    for n in ha_nodes(store):
        if n['name'] == me or not dbguard_node_ok(store, n['name']):
            continue
        row = _meta_json(store, 'net:now:' + n['name']) or {}
        got = str(row.get('ha_address') or '').strip()
        if not got or abs(time.time() - fnum(row.get('at'))) > most:
            continue
        if like:
            got = vip_plain(got, like)          # a host name by its address of that family
            if not vip_of_family(got, like):
                continue
        return got
    return ''


def vip_peer_want(store, like=''):
    """The other node's address told keepalived. A cluster of one shared database (1.0.262):
    the ha_address the other node publishes, fresh and of the VIP's family, where it differs
    from ha_peer - written once, at the join, ha_peer stayed on the old address after the other
    node's was changed, and keepalived looked for it there (both held the VIP address). Its
    heartbeat's address is not taken: that is the source of its default route, on a pair with
    two networks not the one VRRP goes over. Else ha_peer, as before. Replicating: ha_peer, as
    before - it is moved with the address (ha_readdress)."""
    peer = str((ha_peer_node() if 'ha_peer_node' in globals() else CONFIG.get('ha_peer')) or '')         # layout B (1.0.290): the other otp node
    if CONFIG.get('ha_mode') == 'shared':
        said = vip_peer_published(store, like)
        if said and _cert_name_key(said) != _cert_name_key(peer):
            return said
    return peer or vip_peer_seen(store)


VIP_LAST_FILE = STATE_DIR / 'vip-last.json'


def vip_last(address):
    """This node's and the other node's address as last told keepalived for this VIP address."""
    try:
        got = json.loads(VIP_LAST_FILE.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(got, dict) and got.get('address') == address and got.get('own') and got.get('peer'):
        return got
    return None


def vip_last_keep(address, own, peer):
    was = vip_last(address)
    if was and was.get('own') == own and was.get('peer') == peer:
        return
    try:
        write_replacing(VIP_LAST_FILE, json.dumps({'address': address, 'own': own, 'peer': peer,
                                                   'at': time.time()}), 0o640)
    except OSError:
        pass


SAVED_KEYS = {'at': 0.0, 'keys': frozenset()}


def saved_keys(store):
    """The names of the settings saved in the database - read at most every 30 s (1.0.239): the
    web state is worked out every few seconds, and "was it ever switched on" (behind a balancer,
    signed in by it) asked the database each time, twice."""
    t = time.time()
    if t - SAVED_KEYS['at'] > 30 or t < SAVED_KEYS['at']:
        SAVED_KEYS['keys'] = frozenset(store.settings_saved())
        SAVED_KEYS['at'] = t
    return SAVED_KEYS['keys']


def realip_desired(store):
    """{'from': [...], 'header', 'recursive'} for nginx - empty 'from' takes otp's own out again;
    None where it was never switched on (nginx left as it is)."""
    if CONFIG.get('web_proxy'):
        nets = []
        for w in re.split(r'[\s,;]+', str(CONFIG.get('web_proxy_from') or '')):
            if w:
                try:
                    nets.append(str(plain_net(w)))     # no scope id (1.0.287)
                except ValueError:
                    continue
        head = str(CONFIG.get('web_proxy_header') or 'X-Forwarded-For')
        if nets and head == 'proxy_protocol':
            # The PROXY protocol (1.0.259) only on the balancer's own port (lbport_desired): 443
            # believes nobody's header - otp's own lines there taken out.
            return {'from': [], 'header': '', 'recursive': False}
        if nets:
            return {'from': nets, 'header': head,
                    'recursive': bool(CONFIG.get('web_proxy_recursive', 1))}
    try:
        # Switched off: the row kept off (1.0.238) - or, switched off before that, the balancers
        # named are still there.
        if any(k.split('@', 1)[0].startswith('web_proxy') for k in saved_keys(store)):
            return {'from': [], 'header': '', 'recursive': False}
    except Exception:                                   # noqa: BLE001
        pass
    return None


def web_proxy_nets():
    nets = []
    for w in re.split(r'[\s,;]+', str(CONFIG.get('web_proxy_from') or '')):
        if w:
            try:
                nets.append(str(plain_net(w)))         # no scope id (1.0.287)
            except ValueError:
                continue
    return nets


def lbport_desired(store):
    """The balancer's own port on this node (1.0.259): {'port', 'from', 'header', 'recursive'} -
    a server of its own with the enrolment pages only; {'port': 0} takes it away again; None where
    it was never set (nginx left as it is)."""
    port = int(CONFIG.get('web_proxy_port') or 0)
    nets = web_proxy_nets() if CONFIG.get('web_proxy') else []
    if port and nets:
        return {'port': port, 'from': nets,
                'header': str(CONFIG.get('web_proxy_header') or 'X-Forwarded-For'),
                'recursive': bool(CONFIG.get('web_proxy_recursive', 1))
                if str(CONFIG.get('web_proxy_header') or '') != 'proxy_protocol' else False}
    try:
        if any(k.split('@', 1)[0] == 'web_proxy_port' for k in saved_keys(store)):
            return {'port': 0}
    except Exception:                                   # noqa: BLE001
        pass
    return None


def certlogin_desired(store):
    """The certificate's own port (1.0.275): {'port', 'ca'} - a server of its own on this node
    (and the VIP address's name) that asks the browser for a certificate of these authorities and
    serves only the sign-in with it; {'port': 0} takes it away again; None where it was never
    switched on (nginx left as it is)."""
    if CONFIG.get('admin_cert') and CONFIG.get('admin_directory'):
        pems = cert_cas(store)
        if pems:
            out = {'port': int(CONFIG.get('admin_cert_port') or 8443),
                   'ca': ''.join(p.strip() + '\n' for p in pems)}
            # The card watched (1.0.285): the port keeps no TLS session and no connection then. Only
            # while it is on - off, the request (and nginx) stay as they were.
            if card_mode() != 'off':
                out['card'] = 1
            return out
    try:
        if any(k.split('@', 1)[0] == 'admin_cert' for k in saved_keys(store)):
            return {'port': 0}
    except Exception:                                   # noqa: BLE001
        pass
    return None


def sso_peer_desired(store):
    """True: nginx tells the enrolment page which machine a request came from (OTP_PEER); False:
    no longer; None where the sign-in by the balancer was never switched on (nginx as it is)."""
    if CONFIG.get('portal_sso'):
        return True
    try:
        if any(k.split('@', 1)[0].startswith('portal_sso') for k in saved_keys(store)):
            return False
    except Exception:                                   # noqa: BLE001
        pass
    return None


def web_desired(store):
    me = node_name()
    v = vip_conf(store)
    vip = {'on': False}
    many = bool(CONFIG.get('ha_mode'))
    if v.get('on') and many:
        vip = {'on': True, 'address': v.get('address'), 'fqdn': v.get('fqdn') or '',
               'address6': v.get('address6') or '',
               'vrid': int(v.get('vrid') or 51), 'auth': vip_auth(),
               # this node itself - not its database server in layout B (1.0.290)
               'own': vip_plain((ha_own_node() if 'ha_own_node' in globals() else (CONFIG.get('ha_address') or node_address())), v.get('address')),
               'peer': vip_plain(vip_peer_want(store, v.get('address')), v.get('address')),
               'iface': odict(v.get('ifaces')).get(me, '')}
        vip_family_fix(store, vip)
        last = vip_last(v.get('address'))
        if last and not (vip_of_family(last.get('own'), vip['address']) and
                         vip_of_family(last.get('peer'), vip['address'])):
            last = None                 # one of another family is never told root (1.0.262)
        if vip['own'] and vip['peer']:
            vip_last_keep(v.get('address'), vip['own'], vip['peer'])
        elif last:
            # The addresses last known kept (1.0.234): a name not answered for a moment (DNS
            # away, or the other node's) switched the VIP address off on this node - keepalived
            # stopped, its file and nginx's server for it taken away.
            log_sparing('vip-addr', 'the VIP address goes on with the addresses last known: %s '
                        'cannot be told now (ha_address / ha_peer)' % (
                            'this node\'s' if not vip['own'] else 'the other node\'s'), 'warn',
                        every=3600)
            vip['own'] = vip['own'] or last['own']
            vip['peer'] = vip['peer'] or last['peer']
        if not vip['own'] or not vip['peer']:
            # Root takes addresses only (1.0.209): a host name - or no other node
            # named - refused the whole request, and no certificate, firewall rule
            # or access list reached nginx on this node again. The VIP waits.
            log_sparing('vip-addr', 'the VIP address waits: %s is not an address this node '
                        'can tell keepalived (ha_address / ha_peer)' % (
                            'this node' if not vip['own'] else 'the other node'), 'warn',
                        every=3600)
            vip = {'on': False}
    vip_tls = tls_profile(store, 'vip') if vip['on'] else None
    if vip_tls and vip_tls.get('cert') and not vip['fqdn']:
        # A certificate of the VIP address's own, its name taken away since (1.0.242): root
        # refused the whole request for it, and no change of nginx, keepalived or the
        # firewall reached this node again - the VIP address stayed away. The node's
        # certificate serves the address until a name is given again.
        log_sparing('vip-noname', 'the VIP address has a certificate of its own but no name: '
                    'the node\'s certificate serves it until the name is given again (Settings - '
                    'TLS and the VIP address)', 'warn', every=3600)
        vip_tls = None
    tls = {'node': tls_resolved(tls_profile(store, me)), 'vip': tls_resolved(vip_tls)}
    out = {'node': me, 'vip': vip, 'tls': tls}
    # Asked only once set on the pages (1.0.52): a request from before had
    # neither, and its hash stays what it was.
    fw, access = fw_desired(store), access_desired(store)
    # Behind a balancer (1.0.237): asked only once switched on, or switched off again after - a
    # request from before had none, and its hash stays what it was.
    rp = realip_desired(store)
    if rp is not None:
        out['realip'] = rp
    # Signed in by the balancer (1.0.239): the same - asked once switched on, or off after.
    sp = sso_peer_desired(store)
    if sp is not None:
        out['sso_peer'] = sp
    # The balancer's own port (1.0.259): the same - asked once set, or taken away after.
    lp = lbport_desired(store)
    if lp is not None:
        out['lbport'] = lp
    cl = certlogin_desired(store)
    if cl is not None:
        out['certlogin'] = cl
    if fw is not None:
        out['fw'] = fw
    if access is not None:
        out['access'] = access
    # ACME (1.0.169): port 80 answers the CA for the names ordered - the web
    # address's on every node, wherever it is now.
    # Off (1.0.328): the names it had put on port 80 taken back - none, said as none. Root's
    # helper leaves a port 80 it never put names on as it is.
    out['acme'] = acme_http_names(store) if CONFIG.get('acme') else []
    return out


def web_hash(desired):
    return hashlib.sha256(json.dumps(desired, sort_keys=True).encode()).hexdigest()


def web_status():
    try:
        fd = os.open(str(WEB_DIR / 'status.json'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            got = json.loads(f.read(1 << 20).decode('utf-8'))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


WEB_RETRY_S = int(os.environ.get('OTP_WEB_RETRY_S') or 900)


def web_tick(store):
    """Asks root for this node's part when what is wanted has changed."""
    if HA_REBUILDING.is_set() or not WEB_DIR.is_dir():
        return
    desired = web_desired(store)
    # Nothing ever asked and nothing to ask: no request at all.
    st = web_status()
    if not st and not desired['vip']['on'] and not desired['tls']['node'] and \
            'fw' not in desired and 'access' not in desired and 'acme' not in desired and \
            'lbport' not in desired and 'certlogin' not in desired and \
            'realip' not in desired and 'sso_peer' not in desired:
        # The balancer's address and its sign-in too (1.0.318): switched on alone, on a node never
        # asked anything before, they never reached nginx.
        return
    h = web_hash(desired)
    drifted = False
    if st.get('hash') == h:
        try:
            web_self_tick(store, st)            # 1.0.269
        except Exception as e:                  # noqa: BLE001
            log_sparing('web-self-x', 'checking what nginx sends: %s' % e, 'warn', every=3600)
        if st.get('state') == 'done':
            # Done, by root's last word - and nginx really has it (1.0.104):
            # a machine put back from its own backup, nginx set up again or
            # a file changed by hand is given what the database says again.
            drift = web_drift(desired)
            if not drift or time.time() - WEB_DRIFT['at'] < 1800:
                return
            WEB_DRIFT['at'] = time.time()
            log('the web certificate in place is not the one wanted (%s): asked again' % drift,
                'warn')
            store.add_event('settings', 'the certificate nginx has on %s is not the one saved '
                            '(%s): put in again' % (node_name(), drift), 'warn')
            drifted = True
        # Failed with exactly this: asked again only when somebody says so.
        # Or once after a restart (1.0.120): it may have failed on what the
        # machine did not have yet - its new address, say.
        # And every 15 minutes (1.0.187): a failure on something passing - a
        # mirror that did not answer while keepalived was installed - left the
        # VIP address and the certificates as they were until somebody looked.
        # Past the gate when it drifted (1.0.271): "put in again" was said, and nothing was asked -
        # nginx kept the wrong (or a run-out) certificate for good.
        if not drifted and \
                float(store.get_meta('web:retry:' + node_name()) or 0) <= fnum(st.get('at')):
            if st.get('state') != 'failed':
                return
            rebooted = not WEB_DRIFT.get('boot_retried') and boot_time() > fnum(st.get('at'))
            if not rebooted and time.time() - fnum(st.get('at')) < WEB_RETRY_S:
                return
            if rebooted:
                WEB_DRIFT['boot_retried'] = True
            log_sparing('web-retry', 'the web part failed (%s): asked again' % '; '.join(
                st.get('said') or [])[:200], 'warn', every=3000)
    # Root at work on it (1.0.59): while it holds request.taken the status
    # still has the old hash, and the same request was written again - every
    # change applied twice.
    taken = WEB_DIR / 'request.taken'
    if (taken.exists() and time.time() - taken.stat().st_mtime < 600) or (
            WEB_ASKED.get('hash') == h and time.time() - fnum(WEB_ASKED.get('at')) < 600
            and fnum(st.get('at')) < fnum(WEB_ASKED.get('at'))):
        return
    req = WEB_DIR / 'request.json'
    if req.exists() and time.time() - req.stat().st_mtime < 600:
        # Waiting for root: left as it is when it asks for this very thing,
        # replaced when what is wanted changed meanwhile.
        try:
            if (json_obj(req.read_text()) or {}).get('hash') == h:
                return
        except (OSError, ValueError):
            return
    body = dict(desired, id=secrets.token_hex(8), hash=h)
    tmp = WEB_DIR / 'request.part'
    try:
        tmp.unlink()
    except OSError:
        pass
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(body, f)
    os.replace(str(tmp), str(req))
    WEB_ASKED['hash'] = h
    WEB_ASKED['at'] = time.time()


WEB_ASKED = {'hash': '', 'at': 0.0}
WEB_DRIFT = {'at': 0.0}
# Where root puts them - the same OTP_VIP_CERT_DIR as otp_web.py reads (1.0.261): two nodes on one
# test machine looked at the machine's own nginx and said after every certificate made again that
# nginx held another one. /etc/nginx/certs unless set, as before.
_NGINX_CERT_DIR = os.environ.get('OTP_VIP_CERT_DIR') or '/etc/nginx/certs'
# The second (ECDSA) ones too (1.0.332): what root writes beside them.
NGINX_ALT_FILES = {'node': os.path.join(_NGINX_CERT_DIR, 'otp-ecdsa.pem'),
                   'vip': os.path.join(_NGINX_CERT_DIR, 'otp-vip-ecdsa.pem')}
NGINX_CERT_FILES = {'node': os.path.join(_NGINX_CERT_DIR, 'otp.pem'),
                    'vip': os.path.join(_NGINX_CERT_DIR, 'otp-vip.pem')}


def _first_pem(text):
    m = PEM_CERT.search(text or '')
    return re.sub(r'\s+', '', m.group(0)) if m else ''


def web_drift(desired):
    """Why the certificates nginx has are not the ones wanted - '' when they
    are, or when that cannot be told (a file not readable here)."""
    for target in ('node', 'vip'):
        t = odict(desired.get('tls')).get(target)
        if not t or not t.get('cert'):
            continue
        path = NGINX_CERT_FILES[target]
        try:
            with open(path) as f:
                have = _first_pem(f.read(200000))
        except FileNotFoundError:
            return '%s is not there' % path
        except OSError:
            continue
        if have and have != _first_pem(t['cert']):
            return '%s holds another certificate' % path
    return ''


def web_progress():
    """What root is doing now, if anything (1.0.50)."""
    try:
        fd = os.open(str(WEB_DIR / 'progress.json'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            got = json.loads(f.read(65536).decode('utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(got, dict) or time.time() - fnum(got.get('at')) > 3 * 3600:
        return None
    got['now'] = time.time()
    return got


def web_state(store):
    """This node's web side, for its heartbeat: what root said last, whether
    that is what is wanted now, and the address."""
    st = web_status()
    desired_hash = ''
    try:
        desired_hash = web_hash(web_desired(store))
    except Exception:                                   # noqa: BLE001
        pass
    role = ''
    try:
        role = VIP_ROLE.read_text().split()[0]
    except (OSError, IndexError):
        pass
    v = vip_conf(store)
    # Where root writes them (1.0.262): the fixed paths read nothing on a machine whose nginx
    # keeps its certificates elsewhere (OTP_VIP_CERT_DIR).
    # The root kept with a private certificate checked with it (1.0.270): without it, a private
    # authority's certificate was "incomplete" on the card for good.
    def _root(target):
        try:
            return str((tls_profile(store, target) or {}).get('root') or '')
        except Exception:                               # noqa: BLE001
            return ''
    # The second certificate, where the profile has one (1.0.332): the file stays when it is
    # taken away, so read only while it is the profile's.
    def _alt(target):
        try:
            prof = tls_profile(store, target) or {}
            if not tls_alt(prof):
                return None
            return cert_now(NGINX_ALT_FILES[target if target == 'vip' else 'node'], _root(target))
        except Exception:                               # noqa: BLE001
            return None
    return {'alt_cert_now': _alt(node_name()), 'vip_alt_cert_now': _alt('vip'),
            'cert_now': cert_now(NGINX_CERT_FILES['node'], _root(node_name())),
            'vip_cert_now': cert_now(NGINX_CERT_FILES['vip'], _root('vip')),
            'self_check': _json_meta(store, 'web:selfcheck:' + node_name()),
            'self_check_vip': _json_meta(store, 'web:selfcheck:vip'),
            'state': st.get('state') or '', 'said': (st.get('said') or [])[-6:],
            'at': st.get('at'), 'current': bool(st) and st.get('hash') == desired_hash,
            'waiting': (WEB_DIR / 'request.json').exists(),
            'progress': web_progress(),
            'iface': odict(st.get('applied')).get('iface') or '',
            'vip_here': vip_here(v.get('address')) if v.get('on') else False,
            'role': role, 'health': dict(VIP_HEALTH),
            'fw': dict(st.get('fw') or {}, **fw_now_read()), 'access': st.get('access') or {},
            'ifaces': sorted(os.listdir('/sys/class/net')) if os.path.isdir('/sys/class/net')
            else []}


def fw_now_read():
    """The whole firewall as root last read it (1.0.67): {'full': {4, 6},
    'full_at'}."""
    try:
        fd = os.open(str(WEB_DIR / 'fwnow.json'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            got = json.loads(f.read(4 << 20).decode('utf-8'))
        full = got.get('full') or {}
        return {'full': {str(k): [str(x)[:400] for x in (v or [])][:1500] for k, v in full.items()},
                'full_at': got.get('at'), 'full_backend': got.get('backend')}
    except (OSError, ValueError, AttributeError):
        return {}


def fw_now_ask(wait=6.0):
    """Root asked to read the firewall again, and waited for (1.0.67)."""
    if not WEB_DIR.is_dir():
        return False
    t0 = time.time()
    try:
        (WEB_DIR / 'fw.ask').write_text(json.dumps({'at': t0}))
    except OSError:
        return False
    while time.time() - t0 < wait:
        if float(fw_now_read().get('full_at') or 0) >= t0:
            return True
        time.sleep(0.3)
    return False


CERT_NOW = {}


def cert_now(path, roots=''):
    """What the certificate nginx has in `path` says - read again only
    when the file changes (or the root kept with it)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    had = CERT_NOW.get(path)
    rh = hashlib.sha256(roots.encode('utf-8', 'replace')).hexdigest()[:16] if roots else ''
    if had and had[0] == (st.st_mtime, st.st_size, rh):
        return had[1]
    try:
        with open(path) as f:
            text = f.read(200000)
        m = PEM_CERT.search(text)
        info = cert_info(m.group(0)) if m else None
        if info:
            all_ = PEM_CERT.findall(text)
            info['chain'] = max(0, len(all_) - 1)
            # What nginx sends, checked as curl and a VPN client check it (1.0.269): the system's
            # roots, nothing fetched.
            if not info.get('self_signed'):
                ok, why = chain_verify(all_[0] + '\n', ''.join(c + '\n' for c in all_[1:]), roots)
                info['chain_ok'] = ok
                info['chain_why'] = '' if ok else why[:200]
    except (OSError, ValueError):
        return None             # not kept: read again next time (1.0.57)
    CERT_NOW[path] = ((st.st_mtime, st.st_size, rh), info)
    return info


def local_addresses():
    """Every address on this machine's interfaces, read from the kernel.

    Not by binding to it (1.0.55): with net.ipv4.ip_nonlocal_bind on - which
    the VIP address turns on since 1.0.51, so nginx can listen on it - a bind
    succeeds for an address the machine does not hold, and both nodes said
    they had the VIP address."""
    out = set()
    try:
        # IPv4: the local table of the FIB, "/32 host LOCAL" under each address.
        last = None
        with open('/proc/net/fib_trie') as f:
            for line in f:
                m = re.match(r'^\s*\|--\s+([0-9.]+)\s*\Z', line)
                if m:
                    last = m.group(1)
                elif last and '/32 host LOCAL' in line:
                    out.add(last)
    except OSError:
        pass
    try:
        with open('/proc/net/if_inet6') as f:
            for line in f:
                h = line.split()[0]
                if len(h) == 32:
                    out.add(str(ipaddress.IPv6Address(int(h, 16))))     # ::1 too (1.0.59)
    except (OSError, ValueError, IndexError):
        pass
    if not out and shutil.which('ip'):
        got = subprocess.run(['ip', '-o', 'addr', 'show'], capture_output=True, text=True)
        for m in re.finditer(r'\binet6?\s+([0-9a-fA-F:.]+)/', got.stdout or ''):
            out.add(str(ipaddress.ip_address(m.group(1))))
    return out


def vip_here(address):
    """Does this machine hold the address now? Its interfaces say so."""
    if VIP_HERE_BY_ROLE:
        # Tests (1.0.187): two nodes on one machine both see the address on lo;
        # keepalived's own word says which holds it.
        try:
            return VIP_ROLE.read_text().split()[0] == 'MASTER'
        except (OSError, IndexError):
            return False
    try:
        ip = ipaddress.ip_interface(str(address or '')).ip
    except ValueError:
        return False
    return str(ip) in local_addresses()


# ---- may this node hold the address? ---------------------------------------------------
def vip_health_check(daemon):
    """One look at everything the pages need, from outside the daemon: its
    own /healthz through nginx and PHP to the daemon and the database - and
    RADIUS listening, and no maintenance, upgrade or rebuild. A node that is
    not healthy lets the address go to the other."""
    store = daemon.store
    why = ''
    if HA_REBUILDING.is_set():
        why = 'being rebuilt from the other node'
    elif maintenance_now(store).get('on'):
        why = 'in maintenance'
    elif not getattr(getattr(daemon, 'radius', None), 'bound', None):
        why = 'RADIUS is not listening'
    elif VIP_HEALTH_URL == 'none':
        pass                            # a test bed whose nginx is another node's
    else:
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(VIP_HEALTH_URL,
                                         headers={'User-Agent': 'otp-vip-check'})
            with url_open(req, timeout=4, context=ctx) as r:     # straight, never a proxy
                body = r.read(200).decode('utf-8', 'replace')
                if r.status != 200 or not body.startswith('ok'):
                    why = 'its pages say: %s' % body.strip()[:80]
        except urllib.error.HTTPError as e:
            try:
                why = 'its pages say %d: %s' % (e.code, e.read(200).decode('utf-8',
                                                                           'replace').strip()[:80])
            except Exception:                           # noqa: BLE001
                why = 'its pages say %d' % e.code
        except Exception as e:                          # noqa: BLE001
            why = 'its pages do not answer (%s)' % str(e)[:80]
    return why


def vip_watch(daemon):
    """Every three seconds: /run/otp/vip-state for keepalived."""
    while not daemon.stop_flag.wait(3):
        try:
            store = daemon.store
            v = vip_conf(store)
            if not v.get('on') or not CONFIG.get('ha_mode'):
                VIP_HEALTH['here'] = False
                try:
                    VIP_STATE.unlink()
                except OSError:
                    pass
                continue
            why = vip_health_check(daemon)
            if why:
                VIP_HEALTH['fails'] += 1
            else:
                VIP_HEALTH['fails'] = 0
            # Maintenance asked for (1.0.186): said at once, not after two looks -
            # RADIUS of this node stops answering, and the VIP address went
            # silent for seconds before keepalived moved it. Meanwhile, while the
            # address is still here, RADIUS goes on answering (handle()).
            m = maintenance_now(store)
            planned = m.get('on')
            if planned:
                VIP_HEALTH['fails'] = max(VIP_HEALTH['fails'], VIP_FAILS_BEFORE)
                if m.get('split') or m.get('clock'):
                    VIP_HEALTH.pop('drain_since', None)     # silent at once (1.0.227)
                else:
                    VIP_HEALTH.setdefault('drain_since', time.time())
                why = why or 'in maintenance'
            else:
                VIP_HEALTH.pop('drain_since', None)
            VIP_HEALTH['here'] = vip_here(v.get('address'))
            ok = VIP_HEALTH['fails'] < VIP_FAILS_BEFORE
            if not why or not ok or VIP_HEALTH['ok'] is None:
                VIP_HEALTH.update(ok=ok, why=why if not ok else '')
            VIP_HEALTH['at'] = time.time()
            prefer = vip_prefer_me(store, v)
            line = ('ok prefer' if prefer else 'ok') if ok else 'fail ' + (why or '?')
            tmp = RUN_DIR / '.vip-state'
            tmp.write_text(line + '\n')
            os.chmod(str(tmp), 0o640)
            os.replace(str(tmp), str(VIP_STATE))
        except Exception as e:                          # noqa: BLE001
            log_sparing('vip-watch:' + str(e)[:80], 'the VIP address: %s' % e, 'warn', 600)
            if isinstance(e, DbError) and CONFIG.get('ha_mode') and VIP_STATE.exists():
                # Its database gone (1.0.227): RADIUS here is silent, and the file was left to
                # go stale - the VIP address went unanswered 14 s before it moved. Said at once.
                try:
                    VIP_HEALTH.update(ok=False, why='the database cannot be reached', at=time.time())
                    tmp = RUN_DIR / '.vip-state'
                    tmp.write_text('fail the database cannot be reached\n')
                    os.chmod(str(tmp), 0o640)
                    os.replace(str(tmp), str(VIP_STATE))
                except OSError:
                    pass
                daemon.stop_flag.wait(2)
                continue
            daemon.stop_flag.wait(10)


# ---- what the pages and the command line change ----------------------------------------
def vip_checked(b, store):
    try:
        net = plain_ip(b.get('address'), 'interface')
    except ValueError:
        raise ValueError('the VIP address is an address with its prefix, e.g. 192.0.2.10/24')
    if '/' not in str(b.get('address') or ''):
        raise ValueError('give the prefix with the address, e.g. 192.0.2.10/24')
    if net.ip.is_loopback or net.ip.is_multicast or net.ip.is_unspecified:
        raise ValueError('%s cannot be the VIP address' % net.ip)
    nodes = [n for n in ha_nodes(store)]
    for n in nodes:
        if str(n.get('address') or '') == str(net.ip):
            raise ValueError('%s is the address of %s: the VIP address is a third one'
                             % (net.ip, n['name']))
    fqdn = str(b.get('fqdn') or '').strip().lower().rstrip('.')
    if fqdn and not re.match(r'^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
                             r'(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$', fqdn):
        raise ValueError('%r is not a host name' % fqdn)
    try:
        vrid = int(b.get('vrid') or 51)
    except (TypeError, ValueError):
        raise ValueError('the VRRP id is a number')
    if not 1 <= vrid <= 255:
        raise ValueError('the VRRP id is 1 to 255 - one no other VRRP on that network uses')
    ifaces = {}
    for k, val in odict(b.get('ifaces')).items():
        val = str(val or '').strip()
        # As root takes it (1.0.318): one it refused (-x, a dot alone) held back the node's whole part.
        if val and not re.match(r'^(?!\.+\Z)[A-Za-z0-9_][A-Za-z0-9_.:-]{0,14}\Z', val):
            raise ValueError('%r is not the name of a network interface' % val)
        if val:
            ifaces[str(k)] = val
    a6 = str(b.get('address6') or '').strip()
    if a6:
        if '/' not in a6:
            raise ValueError('give the prefix with the IPv6 VIP address, e.g. 2001:db8::10/64')
        try:
            n6 = plain_ip(a6, 'interface')
        except ValueError:
            raise ValueError('the IPv6 VIP address is an address with its prefix, e.g. '
                             '2001:db8::10/64')
        if n6.version != 6 or n6.ip.is_link_local or n6.ip.is_loopback:
            raise ValueError('the IPv6 VIP address is a global IPv6 address')
        a6 = str(n6)
    return {'address': str(net), 'fqdn': fqdn, 'vrid': vrid, 'ifaces': ifaces, 'address6': a6}


def vip_set(store, by, **changes):
    v = vip_conf(store)
    v.update(changes)
    v['at'] = time.time()
    v['by'] = by
    store.set_meta('web:vip', json.dumps(v))
    return v


# ---- a node renamed (1.0.48) ---------------------------------------------------------
NODE_NAME_FILE = STATE_DIR / 'node-name'


def node_carry(store, old, new, by='the daemon'):
    """What belongs to a node by its name, carried to its new name: its own
    settings (key@node), its maintenance, its TLS, its place as the web
    address's preferred node and its interface - and the old name off the
    list of nodes. Nothing the new name has already is overwritten."""
    if not old or old == new:
        return []
    said = []
    for r in store.db.rows('SELECT k, v FROM settings'):
        k = str(r['k'])
        if k.endswith('@' + old):
            want = k[:-len(old)] + new
            if store.db.value('SELECT 1 FROM settings WHERE k = ?', (want,)) is None:
                store.db.run('UPDATE settings SET k = ? WHERE k = ?', (want, k))
                said.append('its own setting %s' % k.split('@')[0])
            else:
                store.db.run('DELETE FROM settings WHERE k = ?', (k,))
    old_maint = _json_meta(store, 'maint:' + old)
    if old_maint and old_maint.get('on') and not (maintenance_row(store, new) or {}).get('on'):
        maintenance_set(store, True, old_maint.get('why') or 'carried over from %s' % old,
                        old_maint.get('by') or '', name=new)
        said.append('its maintenance')
    prof = store.get_meta('web:tls:' + old)
    if prof and store.get_meta('web:tls:' + new) is None:
        store.set_meta('web:tls:' + new, prof)
        said.append('its certificate and TLS settings')
    # Its database's certificate too (1.0.271): left under the old name, it was never renewed
    # and its end never alerted - and once it ran out the database connection lost TLS, or under
    # high security the database itself.
    for pre in ('dbtls:server:', 'dbtls:rescued:'):
        got = store.get_meta(pre + old)
        if got and store.get_meta(pre + new) is None:
            store.set_meta(pre + new, got)
            if pre == 'dbtls:server:':
                said.append('its database\'s certificate')
        if got is not None:
            store.drop_meta(pre + old)
    v = vip_conf(store)
    changed = False
    if v.get('prefer') == old:
        v['prefer'] = new
        changed = True
    ifaces = v.get('ifaces') or {}
    if old in ifaces and new not in ifaces:
        ifaces[new] = ifaces.pop(old)
        v['ifaces'] = ifaces
        changed = True
    if changed:
        store.set_meta('web:vip', json.dumps(v))
        said.append('its place in the VIP address')
    # The preferred node of a split by its new name (1.0.248): left on the old one, neither node
    # was preferred - and with the other one away, nobody answered RADIUS.
    for k in ('split_prefer', 'split_prefer@*'):
        raw = store.db.value('SELECT v FROM settings WHERE k = ?', (k,))
        try:
            if raw is not None and str(json.loads(raw) or '').strip() == old:
                store.save_setting(k, new, by)
                said.append('its place as the preferred node of a split')
        except (TypeError, ValueError):
            pass
    for k in ('node:', 'maint:', 'upgrade:node:', 'web:tls:', 'web:retry:', 'db_job:', 'fw:now:',
              'db_sizes:', 'hatls:node:', 'split:state:', 'clock:state:'):
        store.drop_meta(k + old)
    store.add_event('settings', 'the node %s is called %s now; carried over: %s' % (
        old, new, ', '.join(said) or 'nothing (it had nothing of its own)'), 'warn', who=by)
    dbguard_resign(store, 'the node %s is called %s now' % (old, new))      # 1.0.231
    return said


def node_name_check(store):
    """At the start: was this node called something else last time?"""
    me = node_name()
    try:
        before = NODE_NAME_FILE.read_text().strip()
    except OSError:
        before = ''
    if before and before != me:
        # The new name is another machine's, answering now (1.0.110): carried
        # over, this node's own settings would land on that one - and with the
        # name put back, that one's on this one. Nothing is carried.
        try:
            taken = [n for n in ha_nodes(store) if n['name'] == me and n.get('alive') and
                     n.get('mid') and n['mid'] != machine_id()]
        except Exception:                               # noqa: BLE001
            taken = []
        if taken:
            log('this node was %s and is called %s now - but %s (%s) is %s and answering: '
                'nothing carried over; give this node its own name (otp --set node_name=%s, '
                'then systemctl restart otp)' % (before, me, taken[0].get('address') or '?',
                                                 taken[0].get('host') or '?', me, before), 'error')
            return
        try:
            said = node_carry(store, before, me)
            log('this node was %s and is %s now; carried over: %s'
                % (before, me, ', '.join(said) or 'nothing'), 'warn')
        except Exception as e:                          # noqa: BLE001
            log('carrying %s over to %s: %s' % (before, me, e), 'warn')
            return
    if before != me:
        try:
            NODE_NAME_FILE.write_text(me + '\n')
        except OSError:
            pass


# ---- the local firewall and who may reach which pages (1.0.52) -------------------------
# Kept for the whole cluster in meta, put in by each node's root helper with
# the rest of the web side (one request, one status). What otp's functions
# need is worked out here from what is set up; the rules somebody adds by
# hand come first, so a DROP or REJECT of theirs wins over what otp opens.
FW_AUTO_OPTIONAL = ('ssh', 'icmp', 'dhcpv6', 'web', 'radius', 'ntp')
ACCESS_WORDS = {'portal': 'the enrolment pages', 'admin': 'the administration pages',
                'health': 'the health check (/healthz)'}


def fw_conf(store):
    c = _json_meta(store, 'fw:conf') or {}
    c.setdefault('on', False)
    c.setdefault('off', [])
    c.setdefault('rules', [])
    return c


def access_conf(store):
    return _json_meta(store, 'web:access') or {}


def cluster_addresses(store, node):
    """The other nodes' addresses, seen from `node`: what must always get in."""
    me = node_name()
    out = set()
    for n in ha_nodes(store):
        if n['name'] != node and n.get('address') and dbguard_node_ok(store, n['name']):
            out.add(n['address'])
    if CONFIG.get('ha_mode'):
        # The other otp node / this one (layout B, 1.0.290: not their database servers).
        other = (ha_peer_node() if 'ha_peer_node' in globals() else CONFIG.get('ha_peer'))
        if node == me and other:
            out.add(other)
        if node != me:
            out.add((ha_own_node() if 'ha_own_node' in globals() else (CONFIG.get('ha_address') or node_address())))
    v = vip_conf(store)
    if v.get('on') and v.get('address'):
        out.add(str(v['address']).split('/')[0])
    if node == me:
        # The node a cluster is being made with (1.0.213): let in before the join -
        # replication goes both ways from its first row.
        joining = ha_joining()
        # Until it has joined (1.0.252): once it answers as a node of the cluster, its address
        # is let in as one - a mistyped one beside it stayed let in for the rest of the day.
        try:
            if joining and any(n.get('alive') and not n.get('me') and n.get('address') in joining
                               for n in ha_nodes(store)):
                ha_joining_done()
                joining = []
        except Exception:                               # noqa: BLE001
            pass
        out.update(joining)
    good = set()
    for a in out:
        try:
            good.add(str(plain_ip(a, 'address')))
        except ValueError:
            # A host name (ha_peer may be one, 1.0.59): its addresses, not
            # left out of the rules and the lists.
            for ip in addresses_cached(str(a)):
                try:
                    good.add(str(plain_ip(ip, 'address')))
                except ValueError:
                    pass
    return sorted(good)


ADDR_CACHE = {}                   # name: (when, [addresses], asking)


def addresses_cached(name):
    """A host name's addresses (1.0.207): asked of DNS once, then again every ten
    minutes in a thread of its own - asked in the main loop on every turn, a DNS
    that did not answer held it 20 s and more, and the heartbeat with it. The
    first time it is waited for: the firewall's rules are not made without it."""
    def ask():
        got = []
        try:
            got = [info[4][0] for info in
                   socket.getaddrinfo(name, None, 0, socket.SOCK_STREAM)[:4]]
        except (OSError, ValueError, UnicodeError):
            got = ADDR_CACHE.get(name, (0, [], False))[1]
        # Nothing known yet: asked again in half a minute, not in ten (1.0.234).
        ADDR_CACHE[name] = (time.monotonic() - (570 if not got else 0), got, False)
        return got
    was = ADDR_CACHE.get(name)
    if was is None:
        return ask()
    if time.monotonic() - was[0] > 600 and not was[2]:
        ADDR_CACHE[name] = (was[0], was[1], True)
        threading.Thread(target=ask, name='otp-resolve', daemon=True).start()
    return list(was[1])


def _fam(addr):
    try:
        return ipaddress.ip_network(addr, strict=False).version
    except ValueError:
        return 0


def access_desired(store, node=None):
    """The three lists as nginx gets them: what was set, the cluster added."""
    a = access_conf(store)
    if not a:
        return None
    inner = cluster_addresses(store, node or node_name())
    out = {}
    for k in ACCESS_WORDS:
        one = a.get(k) or {'any': True, 'from': []}
        nets = list(one.get('from') or [])
        if not one.get('any'):
            # The cluster first (1.0.59): a list cut at its length cut the
            # other node and the VIP address off, not one of somebody's.
            nets = list(inner) + [x for x in nets if x not in inner]
        out[k] = {'any': bool(one.get('any')), 'from': nets}
    return out


def fw_auto(store, node):
    """What otp's functions need on `node`: [{key, title, why, fixed, rules}]."""
    peers = cluster_addresses(store, node)
    v = vip_conf(store)
    out = [{'key': 'ssh', 'title': 'SSH', 'why': 'to manage the machine - turned off, '
            'take care to keep a rule of your own for it',
            # The port Settings - SSH server says, and while a change is on
            # trial the one before as well (1.0.163).
            'rules': [{'family': f, 'proto': 'tcp', 'port': str(p), 'source': ''}
                      for p in sshd_ports_open(store) for f in (4, 6)]},
           {'key': 'icmp', 'title': 'ICMP / ICMPv6', 'why': 'ping, and IPv6 cannot work without '
            'ICMPv6 (neighbour discovery)',
            'rules': [{'family': f, 'proto': 'icmp', 'port': '', 'source': ''} for f in (4, 6)]},
           {'key': 'dhcpv6', 'title': 'DHCPv6 client', 'why': 'answers of a DHCPv6 server, for '
            'an address given that way', 'rules': [{'family': 6, 'proto': 'udp', 'port': '546',
                                                     'source': 'fe80::/10'}]}]
    # The pages: from everybody when one of the three is for everybody, else
    # from the networks of the three lists (nginx then says who sees which).
    a = access_conf(store)
    srcs = ['']
    if a and not any((a.get(k) or {}).get('any') for k in ACCESS_WORDS):
        srcs = []
        for k in ACCESS_WORDS:
            for n in (a.get(k) or {}).get('from') or []:
                if n not in srcs:
                    srcs.append(n)
        # The balancers in front (1.0.248): nginx checks its lists against the client's address
        # they forward, but the firewall sees theirs - the pages were dropped behind them.
        lb = []
        try:
            lb = list((realip_desired(store) or {}).get('from') or [])
        except Exception:                               # noqa: BLE001
            lb = []
        if CONFIG.get('portal_sso'):
            lb += [str(n) for n in sso_nets()]
        for n in lb:
            if n not in srcs:
                srcs.append(n)
    web = []
    for s in srcs:
        for f in ((4, 6) if not s else (_fam(s),)):
            web.append({'family': f, 'proto': 'tcp', 'port': '80,443', 'source': s})
    if '' not in srcs and CONFIG.get('acme') and \
            (CONFIG.get('acme_challenge') or 'http-01') == 'http-01':
        # The CA asks from the internet (1.0.209): with the pages kept to some
        # networks, port 80 was too - and no certificate was renewed. Port 80
        # answers the CA's question and sends everything else to HTTPS.
        for f in (4, 6):
            web.append({'family': f, 'proto': 'tcp', 'port': '80', 'source': ''})
    # The balancer's own port (1.0.259): from the balancers alone, whoever else the pages are for.
    lp = lbport_desired(store) or {}
    if lp.get('port'):
        for n in lp.get('from') or []:
            web.append({'family': _fam(n.split('/')[0]), 'proto': 'tcp', 'port': str(lp['port']),
                        'source': n, 'note': 'the balancer\'s own port'})
    # The certificate's own port (1.0.275): from wherever the administration may be reached.
    cl = certlogin_desired(store) or {}
    if cl.get('port'):
        adm = (a or {}).get('admin') or {'any': True}
        csrcs = [''] if (not a or adm.get('any')) else list(adm.get('from') or [])
        for s in csrcs:
            for f in ((4, 6) if not s else (_fam(s),)):
                web.append({'family': f, 'proto': 'tcp', 'port': str(cl['port']), 'source': s,
                            'note': 'signing in with a certificate'})
    out.append({'key': 'web', 'title': 'HTTP / HTTPS', 'why': 'the enrolment and '
                'administration pages and the health check; who sees which is under '
                '"Who may reach the pages"', 'rules': web})
    ports = str(int(CONFIG.get('radius_auth_port') or 1812))
    if int(CONFIG.get('radius_acct_port') or 0):
        ports += ',%d' % int(CONFIG.get('radius_acct_port'))
    rad = []
    for c in store.clients():
        if not c.get('enabled'):
            continue
        try:
            net = address_net(c['address'])
        except (ValueError, KeyError):
            continue
        if net is None:
            continue
        rad.append({'family': net.version, 'proto': 'udp', 'port': ports, 'source': str(net),
                    'note': 'RADIUS %s' % c.get('name', '')})
    out.append({'key': 'radius', 'title': 'RADIUS', 'why': 'from each RADIUS client set up '
                '(Clients), and only from them', 'rules': rad})
    # Time served to the networks set in Settings → Time (1.0.120).
    nc = _meta_json(store, 'ntp:conf') or {}
    if nc.get('manage') and nc.get('allow'):
        out.append({'key': 'ntp', 'title': 'NTP (time served)', 'why': 'this node serves the '
                    'time to the networks set under Settings → Time',
                    'rules': [{'family': _fam(a.split('/')[0]), 'proto': 'udp', 'port': '123',
                               'source': a} for a in nc['allow']]})
    # SNMPv3 (1.0.182): from the networks set, or from everywhere.
    if CONFIG.get('snmp'):
        nets = []
        for w in re.split(r'[\s,;]+', str(CONFIG.get('snmp_from') or '')):
            try:
                nets.append(str(plain_net(w))) if w else None     # no scope id (1.0.287)
            except ValueError:
                continue
        if not nets and str(CONFIG.get('snmp_from') or '').strip():
            nets = ['127.0.0.1/32']     # every one left out: closed, never opened to everybody
        port = str(int(CONFIG.get('snmp_port') or 161))
        out.append({'key': 'snmp', 'title': 'SNMPv3', 'why': 'the monitoring asks each node '
                    '(Settings → Monitoring); from the networks set there only',
                    'rules': [{'family': _fam(n.split('/')[0]), 'proto': 'udp', 'port': port,
                               'source': n} for n in nets] or
                    [{'family': f, 'proto': 'udp', 'port': port, 'source': ''} for f in (4, 6)]})
    # Inside the cluster: always, never turned off.
    if peers and (in_cluster(store) or ha_joining()):   # shared too (1.0.211), joining (1.0.213)
        nodes_only = [p for p in peers if p != str(v.get('address') or '').split('/')[0]]
        joining = ha_joining_info() if not in_cluster(store) else {}
        out.append({'key': 'cluster', 'title': 'The other node', 'fixed': True,
                    'why': ('the node a cluster is being made with (%s): let in for the join, '
                            'until %s at most' % (', '.join(joining.get('addrs') or []),
                                                  time.strftime('%d.%m. %H:%M', time.localtime(
                                                      fnum(joining.get('until'))))))
                    if joining else 'replication (PostgreSQL), its pages and the health check - '
                    'inside the cluster everything has to work',
                    # Everything from it (1.0.59): its answers to this node's
                    # own asking came from other ports and were dropped.
                    'rules': [{'family': _fam(p), 'proto': 'any', 'port': '',
                               'source': p} for p in nodes_only]})
        if v.get('on'):
            out.append({'key': 'vrrp', 'title': 'VRRP (the VIP address)', 'fixed': True,
                        'why': 'keepalived of the other node says it is there',
                        'rules': [{'family': _fam(p), 'proto': 'vrrp', 'port': '', 'source': p}
                                  for p in nodes_only]})
    off = set(fw_conf(store).get('off') or [])
    for item in out:
        item['fixed'] = bool(item.get('fixed'))
        item['on'] = item['fixed'] or item['key'] not in off
        for r in item['rules']:
            r.setdefault('note', item['title'])
            r['action'] = 'accept'
    return out


def fw_rules_for(store, node):
    """Everything the chain of `node` holds, in order."""
    c = fw_conf(store)
    auto = fw_auto(store, node)
    # The cluster first (1.0.52): nothing of anybody's can shut the other
    # node out; then the rules of your own; then the rest otp needs.
    rules = [r for item in auto if item['fixed'] for r in item['rules']]
    for r in c.get('rules') or []:
        if r.get('scope', 'all') not in ('all', node) or r.get('disabled'):
            continue
        for f in ((4, 6) if not r.get('family') else (int(r['family']),)):
            if r.get('source') and _fam(r['source']) != f:
                continue
            rules.append({'family': f, 'proto': r.get('proto') or 'any',
                          'port': r.get('port') or '', 'source': r.get('source') or '',
                          'action': r.get('action') or 'accept', 'note': r.get('note') or 'manual'})
    for item in auto:
        if item['on'] and not item['fixed']:
            rules += item['rules']
    return rules


def fw_desired(store):
    c = fw_conf(store)
    if not c.get('set'):
        return None
    return {'on': bool(c.get('on')), 'rules': fw_rules_for(store, node_name()) if c.get('on')
            else []}


FW_PROTOS = ('tcp', 'udp', 'icmp', 'vrrp', 'any')


def fw_rule_checked(b, store):
    """A rule somebody adds by hand, as it is kept."""
    fam = int(b.get('family') or 0)
    if fam not in (0, 4, 6):
        raise ApiError(400, 'IPv4, IPv6 or both')
    proto = str(b.get('proto') or 'any')
    if proto not in FW_PROTOS:
        raise ApiError(400, 'the protocol is one of %s' % ', '.join(FW_PROTOS))
    port = str(b.get('port') or '').replace(' ', '')
    if port:
        if proto not in ('tcp', 'udp'):
            raise ApiError(400, 'a port is for TCP or UDP')
        for p in port.split(','):
            m = re.fullmatch(r'([0-9]{1,5})(?:-([0-9]{1,5}))?', p)    # ASCII only (1.0.61)
            if not m or not 1 <= int(m.group(1)) <= 65535 or \
                    (m.group(2) and not int(m.group(1)) <= int(m.group(2)) <= 65535):
                raise ApiError(400, '%s is not a port or a range (80, 1812-1813, 80,443)' % p)
        if sum(2 if '-' in p else 1 for p in port.split(',')) > 15:
            raise ApiError(400, 'fifteen ports at most in one rule (a range counts as two)')
    src = str(b.get('source') or '').strip()
    if src:
        try:
            net = plain_ip(src, 'network')
        except ValueError:
            raise ApiError(400, '%s is not an address or a network' % src[:60])
        if fam and net.version != fam:
            raise ApiError(400, '%s is not an IPv%d address' % (src, fam))
        src, fam = str(net), net.version
    action = str(b.get('action') or 'accept')
    if action not in ('accept', 'drop', 'reject'):
        raise ApiError(400, 'accept, drop or reject')
    scope = str(b.get('scope') or 'all')
    if scope != 'all' and scope not in {n['name'] for n in ha_nodes(store)} | {node_name()}:
        raise ApiError(400, 'there is no node called %s' % scope)
    note = re.sub(r'[^A-Za-z0-9 ._:/@()+,-]', '', str(b.get('note') or ''))[:80]
    return {'family': fam, 'proto': proto, 'port': port, 'source': src, 'action': action,
            'scope': scope, 'note': note, 'disabled': bool(b.get('disabled'))}


def fw_set(store, by, **changes):
    # On trial (1.0.137): what is there now kept, to come back unless kept.
    try:
        fw_trial_begin(store, by)
    except Exception as e:                              # noqa: BLE001
        log('the firewall change could not be put on trial: %s' % e, 'warn')
    c = fw_conf(store)
    c.update(changes)
    c.update(set=True, at=time.time(), by=by)
    store.set_meta('fw:conf', json.dumps(c))
    return c


def access_checked_api(b):
    out = {}
    for k, words in ACCESS_WORDS.items():
        one = b.get(k) or {}
        nets = []
        raw = one.get('from') or []
        if isinstance(raw, str):
            raw = re.split(r'[\s,;]+', raw)
        for x in raw[:200]:
            x = str(x).strip()
            if not x:
                continue
            try:
                n = str(plain_ip(x, 'network'))
            except ValueError:
                raise ApiError(400, '%s: %s is not an address or a network' % (words, x[:60]))
            if n not in nets:
                nets.append(n)
        if not one.get('any') and not nets:
            raise ApiError(400, '%s would be for nobody: give a network, or let everybody in'
                           % words)
        out[k] = {'any': bool(one.get('any')), 'from': nets}
    try:
        hisec_access(out)                   # 1.0.168
    except ValueError as e:
        raise ApiError(400, str(e))
    return out


# ---- what happened to the cluster, written down (1.0.52) -------------------------------
# Every five seconds this node looks at what it can see - the VIP address
# here or not, its own health, the other node, replication both ways - and
# writes an event (kind 'ha') whenever one of them changes. Settings -
# High availability - History shows them, with what was changed by hand.
HA_SEEN = {}
PGLOG_ASK = 'pglog.ask'
PGLOG_FILE = 'pglog.json'


def _ha_change(store, key, now, words, level='warn'):
    """An event when `key` was something else before; nothing the first time."""
    was = HA_SEEN.get(key, '__first__')
    HA_SEEN[key] = now
    if was == '__first__' or was == now:
        return False
    store.add_event('ha', words, level)
    return True


def ha_planned_away(store):
    """{node: why} of the other nodes away on purpose now (1.0.261): a new network being put in
    (told the new address before it has it, then restarting), or a restart asked for. Their
    silence, and replication from them stopping meanwhile, is said as expected ('warn') - it was
    'bad', mailed as a failure, at every change of a node's address from the pages."""
    out = {}
    try:
        me = node_name()
        plan = power_plan(store)
        for n in ha_nodes(store):
            name = n['name']
            if name == me:
                continue
            if net_job_active(_meta_json(store, 'net:job:' + name)):
                out[name] = '%s is changing its network' % name
                continue
            row = _meta_json(store, 'power:node:' + name) or {}
            if plan and row.get('id') == plan.get('id') and row.get('state') == 'going' and \
                    time.time() - fnum(row.get('moved')) < 900:
                out[name] = '%s is restarting' % name
    except Exception:                                   # noqa: BLE001
        return {}
    return out


REPL_ERR_EVENT_EVERY_S = int(os.environ.get('OTP_REPL_ERR_EVENT_EVERY_S') or 1800)


def ha_watch_tick(store):
    me = node_name()
    if not CONFIG.get('ha_mode'):
        return
    v = vip_conf(store)
    if v.get('on'):
        try:
            role = VIP_ROLE.read_text().split()[0]
        except (OSError, IndexError):
            role = ''
        held = vip_here(v.get('address')) if role else False
        why = VIP_HEALTH.get('why') or ''
        _ha_change(store, 'vip', 'here' if held else 'not',
                   ('the VIP address %s came to %s%s' % (v.get('address'), me,
                                                           ' (%s)' % role if role else '')) if held
                   else ('the VIP address %s left %s%s' % (
                       v.get('address'), me, ' - %s' % why if why else
                       (' (%s)' % role if role else ''))))
        ok = VIP_HEALTH.get('ok')
        if ok is not None:
            # Maintenance asked for is no failure (1.0.261): a node's new network, a restart, an
            # upgrade put it on - each said 'bad' (and mailed) that the node was not healthy.
            _ha_change(store, 'health', 'ok' if ok else 'bad',
                       ('%s is healthy again: the VIP address may come back to it' % me) if ok
                       else ('%s is not healthy - %s: the VIP address leaves it' % (me, why or '?')),
                       'info' if ok else ('warn' if why == 'in maintenance' else 'bad'))
    else:
        HA_SEEN.pop('vip', None)
        HA_SEEN.pop('health', None)
    planned = ha_planned_away(store)
    for n in ha_nodes(store):
        if n['me']:
            continue
        _ha_change(store, 'node:' + n['name'], 'alive' if n.get('alive') else 'gone',
                   ('%s answers again (seen from %s)' % (n['name'], me)) if n.get('alive')
                   else ('%s stopped answering (seen from %s, last heard %d s ago)%s'
                         % (n['name'], me, int(n.get('age') or 0),
                            (' - expected: %s' % planned[n['name']]) if n['name'] in planned
                            else '')),
                   'info' if n.get('alive') else ('warn' if n['name'] in planned else 'bad'))
        m = bool((n.get('maintenance')))
        _ha_change(store, 'maint:' + n['name'], 'on' if m else 'off',
                   '%s %s maintenance' % (n['name'], 'went into' if m else 'came out of'), 'info')
    if CONFIG.get('ha_mode') != 'replicated':
        return
    r = ha_repl_state(store)
    if r.get('trouble'):
        return
    for x in r.get('incoming') or []:
        name = x.get('name')
        state = 'running' if x.get('running') else ('paused' if not x.get('enabled') else 'stopped')
        why_planned = '; '.join(planned.values())
        _ha_change(store, 'in:' + name, state,
                   'replication coming in (%s): %s' % (name, {
                       'running': 'running again', 'paused': 'paused',
                       'stopped': ('stopped - expected while %s; it starts again by itself once '
                                   'that is over' % why_planned) if why_planned else
                                  ('stopped - the other node or its PostgreSQL is not reached, '
                                   'or an error stops it')}[state]),
                   {'running': 'info', 'paused': 'warn'}.get(state, 'warn' if why_planned
                                                             else 'bad'))
        errs = int(x.get('apply_errors') or 0) + int(x.get('sync_errors') or 0)
        was = HA_SEEN.get('err:' + name)
        HA_SEEN['err:' + name] = errs
        if was is not None and errs > was:
            # Said at once, then at most every 30 min with what came meanwhile (1.0.370): an error
            # that comes back every 5 s wrote 17 000 lines in a day and hid everything else.
            HA_SEEN['errnew:' + name] = HA_SEEN.get('errnew:' + name, 0) + errs - was
        # ...and what came last said too, once its 30 min are over (1.0.373): a burst that then
        # stopped was said as "1 new error" and the rest never.
        if HA_SEEN.get('errnew:' + name):
            if time.time() - fnum(HA_SEEN.get('errsaid:' + name)) >= REPL_ERR_EVENT_EVERY_S:
                new = HA_SEEN.pop('errnew:' + name, 0)
                HA_SEEN['errsaid:' + name] = time.time()
                br = x.get('broken') or {}
                store.add_event('ha', 'replication coming in (%s): %d new error(s), %d in all%s - '
                                      'Settings - High availability - the errors say what'
                                      % (name, new, errs, ('; it is broken: %s - rebuild this node from '
                                                           'the other' % str(br.get('why') or '')[:200])
                                         if br else (' (said again in 30 min at most while it goes on)'
                                                     if new == 1 else '')), 'bad')
    for x in r.get('outgoing') or []:
        _ha_change(store, 'out:' + x['name'], x.get('wal_status') or '',
                   'replication going out (%s): %s' % (x['name'], {
                       'lost': 'LOST - the other node waited too long and has to be rebuilt',
                       'unreserved': 'about to be lost - the other node is far behind',
                       'extended': 'the other node is behind', 'reserved': 'caught up'}.get(
                           x.get('wal_status'), x.get('wal_status') or '?')),
                   'bad' if x.get('wal_status') in ('lost', 'unreserved') else 'info')


def ha_history(store, limit=300, since=0, until=0):
    """The cluster's story: what this watch saw and what was done by hand."""
    span, args = '', []
    cleared = float(store.get_meta('ha:history_cleared') or 0)
    since = max(float(since or 0), cleared)
    if since:
        span += ' AND ts >= ?'
        args.append(float(since))
    if until:
        span += ' AND ts < ?'
        args.append(float(until))
    rows = store.db.rows(
        "SELECT ts, kind, node, level, who, words FROM events WHERE (kind = 'ha' OR "
        "(kind = 'settings' AND (words LIKE '%VIP address%' OR words LIKE '%replication%' OR "
        "words LIKE '%maintenance%' OR words LIKE '%rebuilt%' OR words LIKE '%cluster%' OR "
        "words LIKE '%upgrade%') AND words NOT LIKE '%certificate%' AND "
        "words NOT LIKE '%TLS%'))" + span +
        " ORDER BY ts DESC LIMIT " + str(int(limit)), args)
    for r in rows:
        w = (r.get('words') or '').lower()
        r['what'] = ('vip' if 'VIP address' in w else 'replication' if 'replication' in w
                     or 'rebuilt' in w else 'maintenance' if 'maintenance' in w or 'upgrade' in w
                     else 'node')
    return rows


# ---- replication's errors: counted since cleared, read from PostgreSQL's log -----------
def repl_errors(store, ask_log=True):
    """The errors of each subscription since they were last cleared, and what
    PostgreSQL's log says about them (root reads it: the log is postgres's)."""
    r = ha_repl_state(store)
    base = _json_meta(store, 'ha:errbase:' + node_name()) or {}
    subs = []
    for x in r.get('incoming') or []:
        b = base.get(x['name']) or {}
        subs.append({'name': x['name'], 'running': x.get('running'), 'enabled': x.get('enabled'),
                     'apply': int(x.get('apply_errors') or 0),
                     'sync': int(x.get('sync_errors') or 0),
                     'apply_new': max(0, int(x.get('apply_errors') or 0) - int(b.get('apply') or 0)),
                     'sync_new': max(0, int(x.get('sync_errors') or 0) - int(b.get('sync') or 0)),
                     'cleared': base.get('at'), 'cleared_by': base.get('by')})
    got = {}
    if ask_log and db_agent_here():
        got = db_agent_pglog()          # the log is on the database server (1.0.289)
    elif ask_log and WEB_DIR.is_dir():
        ask = WEB_DIR / PGLOG_ASK
        t0 = time.time()
        try:
            ask.write_text(json.dumps({'at': t0, 'port': int(CONFIG.get('db_port') or 5432)}))
        except OSError:
            pass
        while time.time() - t0 < 8:
            got = _pglog_read()
            if fnum(got.get('at')) >= t0:
                break
            time.sleep(0.4)
    else:
        got = _pglog_read()
    since = fnum(base.get('at'))
    lines = [e for e in got.get('entries') or [] if fnum(e.get('ts')) >= since or
             not e.get('ts')]
    return {'subs': subs, 'log': lines[-60:], 'log_at': got.get('at'),
            'log_file': got.get('file') or '', 'log_said': got.get('said') or '',
            'fresh': fnum(got.get('at')) >= time.time() - 15}


def _pglog_read():
    try:
        fd = os.open(str(WEB_DIR / PGLOG_FILE), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            got = json.loads(f.read(1 << 20).decode('utf-8', 'replace'))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def repl_errors_clear(store, by):
    r = ha_repl_state(store)
    base = {'at': time.time(), 'by': by}
    for x in r.get('incoming') or []:
        base[x['name']] = {'apply': int(x.get('apply_errors') or 0),
                           'sync': int(x.get('sync_errors') or 0)}
    store.set_meta('ha:errbase:' + node_name(), json.dumps(base))
    return base
