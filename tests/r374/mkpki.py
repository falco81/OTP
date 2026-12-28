"""mkpki.py DIR - the PKI of r374/t_cert.py made afresh, dated now (1.0.377: the CRLs made once on
2026-12-20 were good for 7 days, then every run said "CRL has expired" - the program right, the
fixture old). Root -> Int (no CDP) -> IssB (CDP: a.crl, Int's) -> Leaf (CDP: b.crl, IssB's, UPN
alice@corp.example). a.crl revokes nothing of the chain, a2.crl revokes IssB; b.crl and b2.crl
revoke nothing. Written: root.pem int.pem b2.pem leaf3.pem a.crl a2.crl b.crl b2.crl."""
import datetime, os, sys
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID, ObjectIdentifier

D = sys.argv[1]
os.makedirs(D, exist_ok=True)
NOW = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)
LONG = datetime.timedelta(days=3650)


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def key():
    return ec.generate_private_key(ec.SECP256R1())


def cert(cn, k, issuer, ik, serial, ca, cdp=None, upn=None):
    b = (x509.CertificateBuilder().subject_name(name(cn)).issuer_name(issuer)
         .public_key(k.public_key()).serial_number(serial)
         .not_valid_before(NOW).not_valid_after(NOW + LONG)
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if ca:
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    else:
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
    if cdp:
        b = b.add_extension(x509.CRLDistributionPoints([x509.DistributionPoint(
            [x509.UniformResourceIdentifier(cdp)], None, None, None)]), critical=False)
    if upn:
        der = b'\x0c' + bytes([len(upn)]) + upn.encode()            # UTF8String
        b = b.add_extension(x509.SubjectAlternativeName([x509.OtherName(
            ObjectIdentifier('1.3.6.1.4.1.311.20.2.3'), der)]), critical=False)
    return b.sign(ik, hashes.SHA256())


def crl(issuer, ik, revoked=()):
    b = (x509.CertificateRevocationListBuilder().issuer_name(issuer)
         .last_update(NOW).next_update(NOW + LONG))
    for s in revoked:
        b = b.add_revoked_certificate(x509.RevokedCertificateBuilder().serial_number(s)
                                      .revocation_date(NOW).build())
    return b.sign(ik, hashes.SHA256())


def put(f, obj):
    with open(os.path.join(D, f), 'wb') as fh:
        fh.write(obj.public_bytes(serialization.Encoding.PEM))


kr, ki, kb, kl = key(), key(), key(), key()
root = cert('Root', kr, name('Root'), kr, 1, True)
inter = cert('Int', ki, name('Root'), kr, 2, True)
issb = cert('IssB', kb, name('Int'), ki, 9, True, cdp='http://crl.example.org/a.crl')
leaf = cert('Leaf', kl, name('IssB'), kb, 11, False, cdp='http://crl.example.org/b.crl', upn='alice@corp.example')
for f, c in (('root.pem', root), ('int.pem', inter), ('b2.pem', issb), ('leaf3.pem', leaf)):
    put(f, c)
put('a.crl', crl(name('Int'), ki, [7]))
put('a2.crl', crl(name('Int'), ki, [9]))
put('b.crl', crl(name('IssB'), kb))
put('b2.crl', crl(name('IssB'), kb))
print(D)
