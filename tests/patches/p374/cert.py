"""1.0.374 round 3: certificates - an authority above that names a CRL held to it with OCSP off even
when another one above names none; a failed CRL address not waited for again for a minute;
an authority that no longer reads can be taken away."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('87c_certlogin.py', [(
"""        pems, deltas = crls_of(f, 'the certificate')
        every = True
        for c in chain:
            if c['subject'] != c['issuer'] and not c.get('cdp'):
                every = False
            # An authority above that names no CRL at all is not checked (1.0.278): an issuing
            # authority without a CDP signed people in before, and still does; one that names a
            # CRL is held to it - no CRL to be had, no sign-in.
            if c['subject'] != c['issuer'] and c.get('cdp'):
                more, d = crls_of(c, 'the authority %s' % c['subject'])
                pems += more
                deltas = deltas or d
        cert_verify(lp, _crl_file(work, pems), deltas, every)
        return ['crl']""",
"""        pems, deltas = crls_of(f, 'the certificate')
        every = True
        held = []
        for c in chain:
            if c['subject'] != c['issuer'] and not c.get('cdp'):
                every = False
            # An authority above that names no CRL at all is not checked (1.0.278): an issuing
            # authority without a CDP signed people in before, and still does; one that names a
            # CRL is held to it - no CRL to be had, no sign-in.
            if c['subject'] != c['issuer'] and c.get('cdp'):
                more, d = crls_of(c, 'the authority %s' % c['subject'])
                pems += more
                deltas = deltas or d
                held.append((c, more, d))
        cert_verify(lp, _crl_file(work, pems), deltas, every)
        if not every:
            # openssl's -crl_check looks at the certificate alone (1.0.374): with one authority
            # above naming no CRL, an issuing authority revoked by its own issuer still signed
            # people in. Each that names one is held to it on its own, as OCSP's way does.
            for c, more, d in held:
                cf = os.path.join(work, 'ca-%s.pem' % (c.get('sha256') or 'x')[:16])
                with open(cf, 'w') as fh:
                    fh.write(str(c.get('pem') or '').strip() + '\\n')
                cert_verify(cf, _crl_file(work, more), d, every=False)
        return ['crl']"""),
])
print('cert 374 ok')

# 2. An authority that no longer reads (a newer OpenSSL after an OS upgrade): it could not be taken
# away, and no other could be put in.
sub('87c_certlogin.py', [(
"""def cert_ca_drop(store, sha, by):
    have = cert_cas(store)
    keep = [p for p in have if cert_facts(p)['sha256'] != str(sha or '').lower()]""",
"""def cert_ca_key(pem):
    \"\"\"An authority's key on the card: its certificate's SHA-256 - or, for one that no longer
    reads, that of its text (1.0.374), so that it can still be taken away.\"\"\"
    try:
        return cert_facts(pem)['sha256']
    except CertError:
        return 'pem-' + hashlib.sha256(str(pem).strip().encode('utf-8')).hexdigest()


def cert_ca_drop(store, sha, by):
    have = cert_cas(store)
    keep = [p for p in have if cert_ca_key(p) != str(sha or '').lower()]"""),
(
"""    have = cert_cas(store)
    seen = {cert_facts(p)['sha256'] for p in have}
    added = []""",
"""    have = cert_cas(store)
    seen = {cert_ca_key(p) for p in have}
    added = []"""),
(
"""        except CertError as e:
            cas.append({'subject': '?', 'issuer': '', 'not_after': '', 'sha256': '', 'err': str(e)})""",
"""        except CertError as e:
            cas.append({'subject': '?', 'issuer': '', 'not_after': '', 'sha256': cert_ca_key(p),
                        'err': str(e)})"""),
])
print('cert 374 (2) ok')
