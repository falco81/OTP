

# ---- the practice copy of the pages (1.0.353) -----------------------------------------------------
# Settings - Roles - "Open as this role": the administration as an account of that role sees it, in a
# window over the page. The window holds the real pages; what they show comes from a practice copy:
# a process of its own, started from this program with a database of its own in a temporary folder,
# filled with a made-up firm. The real database, settings, files and services are never asked by it:
#  - the window's page may reach nothing over the network (its own Content-Security-Policy:
#    connect-src 'none') and is sandboxed (no cookies, no storage of the real pages);
#  - what it asks goes through the page around it to /api/preview, and from there only to the copy;
#  - in the copy only what is written in its own database is done - anything that would leave it
#    (mail, the directory, the server itself) is answered "not done in the practice copy".
PREVIEW_TTL_S = 3 * 3600            # a window opened is good for that long
PREVIEW_IDLE_S = 900                # the copy ends itself after that long with nothing asked
PREVIEW_WAIT_S = 20.0               # one answer of the copy at most
PREVIEW_FIRM = 'corp.example'
PREVIEW_OTHER = 'partner.example'
# What the pages ask for (admin/index.php's reads), and where.
PREVIEW_READS = {
    'status': '/api/status', 'dashboard': '/api/dashboard', 'radius': '/api/radius',
    'radius-row': '/api/radius/row', 'otp': '/api/otp', 'tokens': '/api/tokens',
    'tokens-picks': '/api/tokens/picks', 'tokens-trash': '/api/tokens/trash', 'activity': '/api/activity',
    'token': '/api/token', 'clients': '/api/clients', 'realms': '/api/realms',
    'directories': '/api/directories', 'settings': '/api/settings', 'users': '/api/users',
    'sessions': '/api/sessions', 'events': '/api/events', 'enrolment': '/api/enrolment',
    'suggest': '/api/suggest', 'mail': '/api/mail', 'whoami': '/api/auth/whoami',
    'my-settings': '/api/auth/settings', 'ha': '/api/ha', 'ha-history': '/api/ha/history',
    'art': '/api/portal/art', 'mailq': '/api/mailq', 'texts': '/api/texts', 'mailq-one': '/api/mailq/one',
    'lockouts': '/api/lockouts', 'rbac': '/api/rbac', 'portal-sso': '/api/portal-sso',
    'passkeys': '/api/auth/passkeys', 'settings-nodes': '/api/settings/nodes', 'alerts': '/api/alerts',
    'hisec': '/api/hisec', 'siem': '/api/siem', 'isemon': '/api/isemon', 'snmp': '/api/snmp',
    'kerberos': '/api/kerberos', 'certlogin': '/api/certlogin', 'db': '/api/db', 'metrics': '/api/metrics',
}
# What the pages change - done in the copy, and only these: nothing of them leaves its database.
PREVIEW_WRITES = {
    'token': '/api/token', 'tokens-bulk': '/api/tokens/bulk', 'tokens-trash-do': '/api/tokens/trash',
    'prefs': '/api/auth/prefs', 'columns': '/api/auth/columns', 'lockouts': '/api/lockouts',
}
# The things done to a token there (the rest - mail, the directory - are not).
PREVIEW_TOKEN_ACTS = ('enroll', 'confirm', 'drop_staged', 'disable', 'enable', 'unlock', 'note',
                      'window', 'lang', 'mail_fmt', 'delete', 'test', 'show', 'code_now', 'codes',
                      'scratch')
PREVIEW_HOST_WORDS = ('This is about the server itself - its system, network, certificates and '
                      'software - and is not part of the practice copy.')
PREVIEW_NOT_DONE = 'Not done in the practice copy - nothing was changed.'
PREVIEW_ACCOUNTS = {'fulladmin': 'admin.demo', 'tokenadmin': 'helpdesk.demo', 'readonly': 'auditor.demo'}


def _pv_key():
    k = sealing_key()
    if not k:
        raise ApiError(503, 'the practice copy needs the key of the secrets, and this node has none')
    k = k if isinstance(k, bytes) else str(k).encode('utf-8')
    return hmac.new(k, b'otp practice copy of the pages', hashlib.sha256).digest()


def preview_rules(role, may, scope):
    """What a window is opened with, checked: a role that can be narrowed, its switches (the unknown
    dropped, the missing as they come), the domains of a token administrator."""
    if role not in RBAC_ROLES:
        raise ApiError(400, 'a window is opened for a token administrator or a read-only account')
    may = odict(may)
    out = {p[0]: (may[p[0]] if isinstance(may.get(p[0]), bool) else p[4])
           for p in RBAC_PERMS if role in p[2]}
    doms = []
    if role == 'tokenadmin' and isinstance(scope, list):
        for x in scope[:200]:
            x = rbac_domain(x)
            if x and x not in doms:
                doms.append(x)
    return {'r': role, 'm': out, 's': doms}


def preview_sign(rules, now=None):
    body = dict(rules, t=int((now or time.time()) + PREVIEW_TTL_S))
    raw = base64.urlsafe_b64encode(json.dumps(body, sort_keys=True, separators=(',', ':'))
                                   .encode('utf-8')).decode('ascii').rstrip('=')
    sig = base64.urlsafe_b64encode(hmac.new(_pv_key(), raw.encode('ascii'), hashlib.sha256)
                                   .digest()).decode('ascii').rstrip('=')
    return raw + '.' + sig


def preview_open(pv):
    """The rules of a window from what it carries - None when not otp's, or out of time."""
    pv = str(pv or '')
    if len(pv) > 6000 or pv.count('.') != 1:
        return None
    raw, sig = pv.split('.')
    want = base64.urlsafe_b64encode(hmac.new(_pv_key(), raw.encode('ascii', 'replace'), hashlib.sha256)
                                    .digest()).decode('ascii').rstrip('=')
    if not hmac.compare_digest(want.encode('ascii'), sig.encode('ascii', 'replace')):
        return None
    try:
        got = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(got, dict) or float(got.get('t') or 0) < time.time():
        return None
    try:
        return preview_rules(got.get('r'), got.get('m'), got.get('s'))
    except ApiError:
        return None


# ---- the copy, as this node runs it ----------------------------------------------------------------
class PreviewCopy(object):
    """One process of the practice copy on this node, started when a window first asks, ended when
    nothing has asked for PREVIEW_IDLE_S (it ends itself) or when it does not answer in time."""
    LOCK = threading.Lock()
    proc = None
    top = None
    began = 0.0

    @classmethod
    def _stop(cls):
        p, cls.proc = cls.proc, None
        if p is not None:
            try:
                p.kill()
            except Exception:                           # noqa: BLE001
                pass
            try:
                p.wait(timeout=5)
            except Exception:                           # noqa: BLE001
                pass
        if cls.top:
            shutil.rmtree(cls.top, True)
            cls.top = None

    @classmethod
    def _start(cls):
        cls._stop()
        top = tempfile.mkdtemp(prefix='otp-practice-')
        os.chmod(top, 0o700)
        os.makedirs(os.path.join(top, 'run'))
        with open(os.path.join(top, 'config.json'), 'w') as f:
            json.dump({'db_engine': 'sqlite', 'node_name': 'otp1', 'api_port': 1}, f)
        env = {'PATH': os.environ.get('PATH') or '/usr/bin:/bin', 'LANG': 'C.UTF-8',
               'OTP_STATE': top, 'OTP_STATE_DIR': top, 'OTP_CONFIG': os.path.join(top, 'config.json'),
               'OTP_LOGDIR': top, 'OTP_RUN': os.path.join(top, 'run'), 'OTP_PRACTICE': '1',
               'TMPDIR': tempfile.gettempdir()}
        here = os.path.dirname(os.path.abspath(__file__))
        argv = [sys.executable, '-I', '-c', 'import sys; sys.path.insert(0, %r); sys.argv = ["otp"]; '
                'import otp; otp.preview_copy_main()' % here]
        cls.top = top
        cls.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, cwd=top, env=env, close_fds=True)
        cls.began = time.time()
        got = cls._read(60.0)       # filled with the firm first
        if not got or not got.get('ready'):
            cls._stop()
            raise ApiError(503, 'the practice copy could not be started on this node')

    @classmethod
    def _read(cls, wait):
        p = cls.proc
        end = time.monotonic() + wait
        buf = b''
        while time.monotonic() < end:
            r, _w, _x = select.select([p.stdout], [], [], max(0.05, end - time.monotonic()))
            if not r:
                continue
            chunk = os.read(p.stdout.fileno(), 1 << 20)
            if not chunk:
                return None
            buf += chunk
            if buf.endswith(b'\n'):
                try:
                    return json.loads(buf.decode('utf-8'))
                except ValueError:
                    return None
        return None

    @classmethod
    def _ask_once(cls, req):
        if not cls.LOCK.acquire(timeout=PREVIEW_WAIT_S):
            raise ApiError(503, BUSY_WORDS, extra={'busy': True})
        try:
            if cls.proc is None or cls.proc.poll() is not None:
                cls._start()
            try:
                cls.proc.stdin.write((json.dumps(req) + '\n').encode('utf-8'))
                cls.proc.stdin.flush()
            except (OSError, ValueError):
                cls._stop()
                return None
            got = cls._read(PREVIEW_WAIT_S)
            if got is None:
                cls._stop()
            return got
        finally:
            cls.LOCK.release()

    @classmethod
    def ask(cls, req):
        """The copy's answer: {code, body} as the route gave it. A copy that ended (its time with
        nothing asked) is started again, and a look asked once more."""
        got = cls._ask_once(req)
        if got is None and 'get' in req:
            got = cls._ask_once(req)
        if got is None:
            raise ApiError(503, 'the practice copy did not answer - open the window again')
        return got

    @classmethod
    def restart(cls):
        with cls.LOCK:
            cls._stop()


@route('POST', '/api/preview')
def _preview(h):
    """A window of the practice copy: opened (the rules signed), and what its pages ask."""
    s = h.me('fulladmin')
    b = h.body()
    act = str(b.get('action') or '')
    if act == 'open':
        rules = preview_rules(str(b.get('role') or ''), b.get('may'), b.get('scope'))
        signed = preview_sign(rules)
        # Who opened it, as which role (1.0.357): the switches off and the domains with it.
        off = sorted(k for k, v in rules['m'].items() if not v)
        h.store.add_event('settings', '%s opened the practice copy of the pages as %s (%s)%s%s' % (
            s['name'], {'tokenadmin': 'a token administrator', 'readonly': 'a read-only account'}.get(
                rules['r'], rules['r']), PREVIEW_ACCOUNTS[rules['r']],
            ' - off: %s' % ', '.join(off[:20]) + (' and %d more' % (len(off) - 20) if len(off) > 20 else '')
            if off else '', ' - domains: %s' % ', '.join(rules['s'][:10]) if rules['s'] else ''), who=s['name'])
        return {'pv': signed, 'account': PREVIEW_ACCOUNTS[rules['r']],
                'ttl': PREVIEW_TTL_S}
    rules = preview_open(b.get('pv'))
    if rules is None:
        raise ApiError(400, 'the window has run out - open it again')
    if act == 'again':
        PreviewCopy.restart()
        h.store.add_event('settings', '%s started the practice copy of the pages again from the beginning'
                          % s['name'], who=s['name'])          # 1.0.357
        return {'message': 'the practice copy starts again from the beginning'}
    what = str(b.get('what') or '')[:4000]
    if act == 'get':
        return {'answer': PreviewCopy.ask(dict(rules, get=what))}
    if act == 'post':
        sent = b.get('body')
        if len(json.dumps(sent)) > 200000:
            raise ApiError(413, 'that is more than the practice copy takes')
        return {'answer': PreviewCopy.ask(dict(rules, post=what, body=sent))}
    del s
    raise ApiError(400, 'no such thing to do with the practice copy')


@route('GET', '/api/preview/boot')
def _preview_boot(h):
    """The window's page as it is made (admin/index.php): who is signed in, and the first status -
    for a window otp opened, never for anything else."""
    rules = preview_open(h.arg('pv'))
    if rules is None:
        raise ApiError(403, 'the window has run out - close it and open it again')
    me = PreviewCopy.ask(dict(rules, get='whoami'))
    status = PreviewCopy.ask(dict(rules, get='status'))
    return {'me': odict(me.get('body')).get('who') if me.get('code') == 200 else None,
            'status': status.get('body') if status.get('code') == 200 else None,
            'role': rules['r']}


# ---- the copy itself (its own process) -------------------------------------------------------------
class _PreviewHandler(ApiHandler):
    """A request of the window, answered by the routes themselves on the copy's database."""

    def __init__(self, st, d, method, path, args, token, body=None):    # noqa: D401 - no socket
        self._pst, self._pd = st, d
        self.route_method, self.route_path, self.args = method, path, args
        self.headers = {'X-Otp-Session': token, 'X-Otp-Host': 'otp.' + PREVIEW_FIRM}
        self._pbody = body if isinstance(body, dict) else {}
        self.server = type('S', (), {'daemon': d})()
        self.client_address = ('192.0.2.10', 50000)
        self._held, self._failed = None, False

    @property
    def store(self):
        return self._pst

    @property
    def d(self):
        return self._pd

    @property
    def reader(self):
        return self._pst

    def client_ip(self):
        return '192.0.2.10'

    def body(self):
        return self._pbody

    def _signed_in(self):
        return True


def _pv_call(st, d, token, method, path, args, body=None):
    fn = ROUTES.get((method, path))
    if not fn:
        return 404, {'ok': False, 'error': 'no such endpoint'}
    h = _PreviewHandler(st, d, method, path, args, token, body)
    try:
        return _pv_call_in(h, fn)
    finally:
        try:
            h._release()
        except Exception:                               # noqa: BLE001
            pass


def _pv_call_in(h, fn):
    try:
        got = fn(h)
        if got is None:
            return 200, {'ok': True}
        return 200, (got if 'ok' in got else dict(ok=True, **got))
    except ApiError as e:
        said = {'ok': False, 'error': str(e), 'detail': e.detail}
        for k, v in (e.extra or {}).items():
            said.setdefault(k, v)
        return e.status, said
    except (ValueError, BadSetting, RadiusError) as e:
        return 400, {'ok': False, 'error': str(e)}
    except Exception as e:                              # noqa: BLE001
        return 500, {'ok': False, 'error': 'the practice copy could not show this (%s)' % type(e).__name__}


PREVIEW_PEOPLE = (
    ('jnovak', 'Jan Novák'), ('edvorak', 'Eva Dvořáková'), ('pkolar', 'Petr Kolář'),
    ('mnovotna', 'Marta Novotná'), ('tsvoboda', 'Tomáš Svoboda'), ('lcerna', 'Lucie Černá'),
    ('mprochazka', 'Martin Procházka'), ('kkucerova', 'Kateřina Kučerová'), ('jvesely', 'Jiří Veselý'),
    ('akrejci', 'Anna Krejčí'), ('dhorak', 'David Horák'), ('vnemcova', 'Veronika Němcová'),
    ('pmarek', 'Pavel Marek'), ('zpospisilova', 'Zuzana Pospíšilová'), ('ohajek', 'Ondřej Hájek'),
    ('bjelinkova', 'Barbora Jelínková'), ('rkral', 'Radek Král'), ('iruzickova', 'Ivana Růžičková'),
    ('fbenes', 'František Beneš'), ('hfialova', 'Hana Fialová'), ('jsedlacek', 'Josef Sedláček'),
    ('kdolezalova', 'Klára Doležalová'), ('mzeman', 'Michal Zeman'), ('nkolarova', 'Nikola Kolářová'),
    ('vpokorny', 'Vojtěch Pokorný'), ('svlckova', 'Simona Vlčková'), ('lbartos', 'Lukáš Bartoš'),
)


def _pv_seed(st, d, tokens):
    """The made-up firm: people with tokens in every state, the clients that ask, a month of sign-ins
    and events, the administrators."""
    now = time.time()
    rnd = random.Random(353)
    fa = tokens['fulladmin']
    call = lambda m, p, b=None, a=None: _pv_call(st, d, fa, m, p, a or {}, b)   # noqa: E731
    for c in (('vpn-gw', '10.20.0.1', 'VPN gateways (Cisco FTD)'), ('citrix', '10.20.0.15', 'Remote desktops'),
              ('wifi-ctrl', '10.20.0.30', 'Wireless controller'), ('ssh-jump', '10.20.0.40', 'Jump host')):
        st.client_save({'name': c[0], 'address': c[1], 'secret': secrets.token_urlsafe(18), 'note': c[2],
                        'enabled': 1}, by='admin.demo')
    st.realm_save({'name': 'Corp', 'suffix': PREVIEW_FIRM, 'lookup': 'none', 'auth_mode': 'otp',
                   'note': 'Everybody of corp.example'}, by='admin.demo')
    names = []
    for i, (u, full) in enumerate(PREVIEW_PEOPLE):
        n = '%s@%s' % (u, PREVIEW_FIRM)
        d.tokens.enroll(n, 'admin.demo', pending=(i in (6, 19)), display=full,
                        note={0: 'New phone in November', 4: 'Works from Brno', 9: 'Contractor until March'}.get(i))
        names.append(n)
    for n in (names[3], names[15]):
        call('POST', '/api/token', {'action': 'disable', 'name': n})
    # used: when, from where, how
    for i, n in enumerate(names):
        if i in (6, 19, 26):
            continue
        ago = rnd.choice((90, 600, 3600, 3 * 3600, 26 * 3600, 3 * 86400, 12 * 86400, 40 * 86400))
        st.db.run('UPDATE tokens SET last_used = ?, last_from = ?, last_how = ?, last_client = ?, '
                  'created = ?, activated = ? WHERE name = ?',
                  (now - ago - rnd.randint(0, 60), '10.20.0.%d' % rnd.choice((1, 15, 30, 40)),
                   'radius', rnd.choice(('vpn-gw', 'citrix', 'wifi-ctrl', 'ssh-jump')),
                   now - ago - 86400 * rnd.randint(20, 400), now - ago - 86400 * rnd.randint(1, 19), n))
    st.db.run('UPDATE tokens SET locked_until = ?, failures = 5 WHERE name = ?', (now + 600, names[10]))
    # Another firm's few (1.0.354): what a token administrator kept to domains does not look after.
    for u, full in (('jdoe', 'John Doe'), ('asmith', 'Alice Smith'), ('mbrown', 'Mark Brown')):
        d.tokens.enroll('%s@%s' % (u, PREVIEW_OTHER), 'admin.demo', display=full,
                        note='Partner firm')
    try:
        d.tokens.enroll_sent('ext.audit@' + PREVIEW_FIRM, 'admin.demo', 'mail', 'audit@partner.example',
                             display='External auditor')
    except Exception:                                   # noqa: BLE001
        pass
    # a month of sign-ins
    rows = []
    for k in range(900):
        t = now - rnd.random() * 30 * 86400 * (rnd.random() ** 2)
        i = rnd.randrange(len(names))
        ok = rnd.random() > 0.09
        cl = rnd.choice((('vpn-gw', '10.20.0.1'), ('citrix', '10.20.0.15'), ('wifi-ctrl', '10.20.0.30'),
                         ('ssh-jump', '10.20.0.40')))
        rows.append({'ts': t, 'client': cl[0], 'nas_ip': cl[1], 'src': cl[1], 'packet': 'Access-Request',
                     'username': names[i], 'realm': PREVIEW_FIRM, 'calling': '198.51.100.%d' % rnd.randint(2, 250),
                     'called': '', 'result': 'accept' if ok else 'reject',
                     'reason': 'the code is right' if ok else rnd.choice(('the code is wrong', 'no such token',
                                                                          'the token is switched off')),
                     'otp': 'yes', 'rid': str(k), 'took_ms': rnd.randint(4, 60), 'node': 'otp1'})
    for r in sorted(rows, key=lambda r: r['ts']):
        st.db.insert('radius_log', r)
    ev = [('accounts', 'admin.demo signed in', 'info'),
          ('tokens', 'admin.demo made a token for jnovak@corp.example', 'info'),
          ('tokens', 'helpdesk.demo let dhorak@corp.example try again', 'info'),
          ('settings', 'admin.demo changed Alerts and reports: the report goes weekly', 'info'),
          ('radius', 'vpn-gw sent a request with a wrong secret', 'warn'),
          ('backups', 'the nightly backup was written (2.4 MB)', 'info'),
          ('clients', 'admin.demo added the client ssh-jump', 'info'),
          ('tokens', 'admin.demo switched off mnovotna@corp.example', 'info'),
          ('security', 'five wrong codes in a row for dhorak@corp.example - the token waits 10 minutes', 'warn'),
          ('mail', 'the QR code of ext.audit@corp.example was mailed to audit@partner.example', 'info')]
    for i, e in enumerate(ev * 4):
        st.db.insert('events', {'ts': now - (i * 37 + rnd.randint(0, 30)) * 1800, 'kind': e[0], 'level': e[2],
                                'who': 'admin.demo', 'words': e[1], 'node': 'otp1'})
    for i, (u, full) in enumerate(PREVIEW_PEOPLE[:12]):
        t = now - i * 2.7 * 86400
        st.db.insert('events', {'ts': t, 'kind': 'enrolment', 'level': 'info', 'who': u + '@' + PREVIEW_FIRM,
                                'words': u + '@' + PREVIEW_FIRM + ' signed in to the enrolment pages', 'node': 'otp1'})
        st.db.insert('events', {'ts': t + 70, 'kind': 'enrolment', 'level': 'info', 'who': u + '@' + PREVIEW_FIRM,
                                'words': u + '@' + PREVIEW_FIRM + ' enrolled a token for themselves', 'node': 'otp1'})
        st.db.insert('events', {'ts': t + 130, 'kind': 'enrolment', 'level': 'info', 'who': u + '@' + PREVIEW_FIRM,
                                'words': u + '@' + PREVIEW_FIRM + ' confirmed their token', 'node': 'otp1'})


def _pv_rules_in(st, req, have):
    """The window's rules as the copy's own (its database's), written only when they change."""
    key = json.dumps([req.get('r'), req.get('m'), req.get('s')], sort_keys=True)
    if have.get('rules') == key:
        return
    roles = {req['r']: req['m']}
    # Kept to domains (1.0.354): the firm's own stand for them, partner.example is outside them - the
    # domains themselves (dpmo.cz) left every token of corp.example out, and nothing could be done.
    scope = [PREVIEW_FIRM] if req.get('s') else []
    st.set_meta(RBAC_META, json.dumps({'roles': roles, 'scope': {'tokenadmin': scope},
                                       'at': 0, 'by': ''}))
    RBAC_CACHE.update(db=None, at=0.0, got=None)
    have['rules'] = key


PREVIEW_LISTENING = ['0.0.0.0:1812/auth', '0.0.0.0:1813/acct']


def _pv_well(body):
    """The copy's server as a firm's would be: it binds no port of its own (it must not), so its status
    said "not listening" and "down" - words about the copy, not about the pages the role would see."""
    r = body.get('radius') if isinstance(body.get('radius'), dict) else {}
    r.update(listening=list(PREVIEW_LISTENING), trouble='')
    body['radius'] = r
    body['problems'] = [p for p in body.get('problems') or [] if 'not listening' not in str(p)]


def _pv_answer(st, d, tokens, req, have):
    role = req.get('r')
    if role not in tokens:
        return {'code': 400, 'body': {'ok': False, 'error': 'no such role'}}
    _pv_rules_in(st, req, have)
    tok = tokens[role]
    if 'get' in req:
        what = str(req.get('get') or '')
        key, _sep, rest = what.partition('&')
        path = PREVIEW_READS.get(key)
        if not path:
            return {'code': 200, 'body': {'ok': False, 'error': PREVIEW_HOST_WORDS, 'practice': 'host'}}
        args = {k: v[-1] for k, v in urllib.parse.parse_qs(rest, keep_blank_values=True).items()}
        code, body = _pv_call(st, d, tok, 'GET', path, args)
        if key == 'status' and code == 200 and isinstance(body, dict):
            _pv_well(body)
        return {'code': code, 'body': body}
    what = str(req.get('post') or '')
    key = what.partition('&')[0]
    body = req.get('body') if isinstance(req.get('body'), dict) else {}
    path = PREVIEW_WRITES.get(key)
    act = str(body.get('action') or '')
    if key == 'token' and act not in PREVIEW_TOKEN_ACTS:
        path = None
    if key == 'token' and act == 'enroll' and (body.get('kind') or body.get('dest') or body.get('mail')):
        path = None
    if key == 'tokens-bulk' and act not in PREVIEW_TOKEN_ACTS:
        path = None
    if not path:
        return {'code': 200, 'body': {'ok': False, 'error': PREVIEW_NOT_DONE, 'practice': 'not_done'}}
    code, out = _pv_call(st, d, tok, 'POST', path, {}, body)
    return {'code': code, 'body': out}


def preview_copy_main():
    """The practice copy's process (PreviewCopy starts it): its own state folder, a database there,
    the firm in it - then one request a line on stdin, one answer a line on stdout."""
    if os.environ.get('OTP_PRACTICE') != '1' or not os.environ.get('OTP_STATE', '').startswith(
            tempfile.gettempdir()):
        sys.stderr.write('otp: the practice copy runs only as otp starts it\n')
        sys.exit(2)
    out = sys.stdout.buffer
    load_config(saved=None)
    CONFIG.update(mail_from='otp@' + PREVIEW_FIRM, mail_from_name='Corp OTP')    # (1.0.354) only here
    # Mail on in the copy (1.0.356) - sent nowhere (mail_deliver below): a role that makes tokens only to
    # go by mail can try it.
    CONFIG.update(mail_mode='smtp', mail_host='mail.' + PREVIEW_FIRM)
    sealing_key(make=True)
    st = Storage(open_db())
    st.db.make_tables()
    d = Daemon(st, serve=False)
    d.reader = lambda *a, **k: st
    # Nothing leaves the copy: no mail, no directory, no other node.
    globals()['mail_deliver'] = lambda *a, **k: None
    tokens = {}
    for role, name in PREVIEW_ACCOUNTS.items():
        st.add_account(name, role, password=secrets.token_urlsafe(24) + 'aA1!', display={
            'fulladmin': 'Alex Admin', 'tokenadmin': 'Help Desk', 'readonly': 'Ivo Auditor'}[role])
        tokens[role] = st.session_new('admin', name, role, '192.0.2.10', 24 * 7)
    for name, role in (('ops.demo', 'fulladmin'), ('servicedesk.demo', 'tokenadmin')):
        st.add_account(name, role, password=secrets.token_urlsafe(24) + 'aA1!')
    try:
        _pv_seed(st, d, tokens)
        out.write(b'{"ready": true}\n')
    except Exception as e:                              # noqa: BLE001
        out.write((json.dumps({'ready': False, 'error': '%s: %s' % (type(e).__name__, e)}) + '\n').encode())
        out.flush()
        sys.exit(1)
    out.flush()
    have = {}
    while True:
        r, _w, _x = select.select([sys.stdin], [], [], PREVIEW_IDLE_S)
        if not r:
            break
        line = sys.stdin.buffer.readline()
        if not line:
            break
        try:
            req = json.loads(line.decode('utf-8'))
            got = _pv_answer(st, d, tokens, req, have)
        except Exception as e:                          # noqa: BLE001
            got = {'code': 500, 'body': {'ok': False, 'error': 'the practice copy: %s' % type(e).__name__}}
        out.write((json.dumps(got, default=str) + '\n').encode('utf-8'))
        out.flush()
    top = os.environ.get('OTP_STATE', '')
    if top.startswith(os.path.join(tempfile.gettempdir(), 'otp-practice-')):
        shutil.rmtree(top, True)
    sys.exit(0)
