"""1.0.374 round 3: ACME - an order's lease outlives its longest wait; only the certificate itself
asked for as PEM."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts').rstrip('/') + '/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


sub('88a_acme.py', [(
"""            store.set_meta(lease, json.dumps({'node': node_name(), 'until': time.time() + 1800}))""",
"""            store.set_meta(lease, json.dumps({'node': node_name(), 'until': time.time() + acme_lease_s()}))"""),
(
"""    def post(self, url, payload, use_jwk=False):""",
"""    def post(self, url, payload, use_jwk=False, pem=False):"""),
(
"""                accept='application/json' if 'cert' not in url else
                'application/pem-certificate-chain')""",
"""                # By what is asked, not by the address (1.0.374): a CA at certs.corp.local was
                # asked for PEM at every step, and one that holds to Accept said 406.
                accept='application/pem-certificate-chain' if pem else 'application/json')"""),
(
"""        body, _ = self.post(o['certificate'], None)
        return key, body.decode('utf-8')""",
"""        body, _ = self.post(o['certificate'], None, pem=True)
        return key, body.decode('utf-8')"""),
(
"""ACME_MANUAL_WAIT = float(os.environ.get('OTP_ACME_MANUAL_WAIT') or 3600)""",
"""ACME_MANUAL_WAIT = float(os.environ.get('OTP_ACME_MANUAL_WAIT') or 3600)


def acme_lease_s():
    \"\"\"How long an order holds the cluster (1.0.374): 30 min, or the manual DNS step's wait and
    10 min more - an order waiting an hour for its record was ordered again on the other node.\"\"\"
    return max(1800.0, ACME_MANUAL_WAIT + 600)"""),
])
sub('95_cli.py', [(
"""    mine = {'node': node_name(), 'until': time.time() + 1800,""",
"""    mine = {'node': node_name(), 'until': time.time() + acme_lease_s(),"""),
])
print('acme 374 ok')
