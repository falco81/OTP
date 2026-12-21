"""1.0.375: the lists of the pages (clients, realms, directories) read after a change made elsewhere.
The daemon keeps them read and reads them again when it notices a change made by the command line
or the other node - at its next turn, a few seconds later. A page opened meanwhile showed the lists
of before, and a form saved from it wrote what it had shown: a realm saved just after
`otp --add-realm`, a directory missing from its form."""
import os
P = os.environ.get('PARTS', '/home/claude/build/parts')


def sub(f, pairs):
    p = os.path.join(P, f)
    s = open(p).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(p, 'w').write(s)


sub('90_api.py', [
("""@route('GET', '/api/clients')
def _clients(h):
    s = h.me()
""",
"""def lists_fresh(h):
    \"\"\"The lists read again first when a change was made elsewhere and this daemon has not read it
    yet (1.0.375): the same as its own turn does a few seconds later, only now.\"\"\"
    try:
        d = getattr(h, 'd', None)
        if d is not None and hasattr(d, 'reload_all') and \\
                h.store.get_meta('conf_serial', '0') != getattr(d, 'conf_serial', None):
            d.reload_all('changed elsewhere')
    except Exception as e:                              # noqa: BLE001
        log_sparing('lists-fresh', 'the lists could not be read again: %s' % e, 'warn', every=600)


@route('GET', '/api/clients')
def _clients(h):
    s = h.me()
    lists_fresh(h)
"""),
("""@route('GET', '/api/realms')
def _realms(h):
    s = h.me()
""",
"""@route('GET', '/api/realms')
def _realms(h):
    s = h.me()
    lists_fresh(h)
"""),
("""@route('GET', '/api/directories')
def _dirs(h):
    s = h.me()
""",
"""@route('GET', '/api/directories')
def _dirs(h):
    s = h.me()
    lists_fresh(h)
"""),
])
print('lists 375 ok')
