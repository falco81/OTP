"""1.0.380: certificates (PEM) with their line breaks lost - "-----BEGIN CERTIFICATE-----MIIB..." from
a one-line field of the page - put right wherever they are kept and used, and one that still cannot
be read refused when it is saved. python3 server.py /home/claude/build/parts"""
import sys, pathlib
P = pathlib.Path(sys.argv[1])


def sub(f, a, b, n=1):
    p = P / f
    s = p.read_text()
    c = s.count(a)
    assert c == n, (f, c, a[:80])
    p.write_text(s.replace(a, b))


sub('00_head.py', """def check_setting(key, value):""", """# Settings that hold certificates in PEM (1.0.380): their line breaks put right, then read for real.
PEM_SETTINGS = ('isemon_ca', 'siem_ca', 'acme_ca_pem')
PEM_BLOCK_RE = re.compile(r'-----BEGIN ([A-Z0-9 ]{1,40})-----(.*?)-----END \\1-----', re.S)


def pem_fix(text):
    \"\"\"A PEM as a PEM (1.0.380): each block's header and footer on lines of their own, the base64
    between them in lines of 64 - whatever came in: the line breaks lost (a one-line field of a
    browser drops them), spaces or tabs for them, indented lines, a literal backslash-n, CRLF.
    Text without a PEM block comes back as it came; a good PEM comes back the same, line for line.\"\"\"
    s = str(text or '')
    if '-----BEGIN' not in s:
        return s
    s = s.replace('\\\\r', '').replace('\\\\n', '\\n')
    out = []
    for kind, body in PEM_BLOCK_RE.findall(s):
        b64 = re.sub(r'\\s+', '', body)
        if not b64 or not re.match(r'^[A-Za-z0-9+/=]+\\Z', b64):
            # headers inside (Proc-Type ...) or something else: kept as it was
            out.append('-----BEGIN %s-----%s-----END %s-----' % (kind, body, kind))
            continue
        out.append('-----BEGIN %s-----\\n%s\\n-----END %s-----' % (
            kind, '\\n'.join(b64[i:i + 64] for i in range(0, len(b64), 64)), kind))
    return '\\n'.join(out) + '\\n' if out else s


def pem_readable(pem):
    \"\"\"'' when these certificates can be trusted by TLS, else why not.\"\"\"
    try:
        ssl.create_default_context().load_verify_locations(cadata=pem)
        return ''
    except (ssl.SSLError, ValueError) as e:
        return str(e).split(' (_ssl')[0][:160]


def check_setting(key, value):""")
sub('00_head.py', """    if key == 'isemon_ca' and str(got).strip() and \\
            '-----BEGIN CERTIFICATE-----' not in str(got):
        raise BadSetting('isemon_ca: a certificate in PEM, -----BEGIN CERTIFICATE-----')""",
"""    if key in PEM_SETTINGS and isinstance(got, str) and got.strip():
        if '-----BEGIN CERTIFICATE-----' not in got:
            raise BadSetting('%s: a certificate in PEM, -----BEGIN CERTIFICATE-----' % key)
        got = pem_fix(got).strip() + '\\n'
        why = pem_readable(got)
        if why:
            raise BadSetting('%s: the certificate cannot be read (%s) - paste it again as it is, '
                             'from -----BEGIN CERTIFICATE----- to -----END CERTIFICATE-----' % (key, why))""")
# where they are used: put right there too (one kept before 1.0.380 works after the update)
sub('87i_isemontls.py', """    ca = str(CONFIG.get('isemon_ca') or '').strip()
    if ca:
        ctx.load_verify_locations(cadata=ca)""", """    ca = pem_fix(str(CONFIG.get('isemon_ca') or '')).strip()
    if ca:
        ctx.load_verify_locations(cadata=ca)""")
sub('87i_isemontls.py', """    if ca_pem:
        try:
            ctx.load_verify_locations(cadata=ca_pem)""", """    if ca_pem:
        ca_pem = pem_fix(ca_pem)
        try:
            ctx.load_verify_locations(cadata=ca_pem)""")
sub('60s_siem.py', """            ca = str(CONFIG.get('siem_ca') or '').strip()
            if ca:
                ctx.load_verify_locations(cadata=ca)""", """            ca = pem_fix(str(CONFIG.get('siem_ca') or '')).strip()
            if ca:
                ctx.load_verify_locations(cadata=ca)""")
sub('86_mail.py', """    pem = mail_ca_pem(store)
    if pem.strip():
        try:
            ctx.load_verify_locations(cadata=pem)""", """    pem = pem_fix(mail_ca_pem(store))
    if pem.strip():
        try:
            ctx.load_verify_locations(cadata=pem)""")
sub('88a_acme.py', """    pem = str(CONFIG.get('acme_ca_pem') or '').strip()
    if pem and CONFIG.get('acme_ca') == 'custom':""", """    pem = pem_fix(str(CONFIG.get('acme_ca_pem') or '')).strip()
    if pem and CONFIG.get('acme_ca') == 'custom':""")
sub('88j_helpdesk.py', """        pem = str(self.c.get('ca_pem') or '').strip()
        if pem:
            ctx.load_verify_locations(cadata=pem)""", """        pem = pem_fix(str(self.c.get('ca_pem') or '')).strip()
        if pem:
            ctx.load_verify_locations(cadata=pem)""")
sub('30_ldap.py', """        self.ca_pem = str(ca_pem or '')""", """        self.ca_pem = pem_fix(str(ca_pem or ''))            # its line breaks put right (1.0.380)""")
# the API of the isemon TLS dialog: a given authority put right and read before it is tried or kept
sub('90_api.py', """    pem = str(b.get('ca_pem') or '').strip()
    if src == 'given' and '-----BEGIN CERTIFICATE-----' not in pem:
        raise ValueError('isemon\\'s authority is a PEM certificate (-----BEGIN CERTIFICATE-----)')""",
"""    pem = pem_fix(str(b.get('ca_pem') or '')).strip()
    if src == 'given' and '-----BEGIN CERTIFICATE-----' not in pem:
        raise ValueError('isemon\\'s authority is a PEM certificate (-----BEGIN CERTIFICATE-----)')
    if src == 'given' and pem_readable(pem):
        raise ValueError('isemon\\'s authority cannot be read (%s) - paste it again as it is, from '
                         '-----BEGIN CERTIFICATE----- to -----END CERTIFICATE-----' % pem_readable(pem))""")
print('server 380 ok')
