"""1.0.375 round 4: install.sh --upgrade on a node without the pages puts otp's SELinux module in
too - only the pages' step did, and a --no-web node kept the policy it was installed with."""
import os, sys
F = os.path.join(sys.argv[1], 'install.sh')
s = open(F).read()
a = """    if [[ -n "$WITH_WEB" ]]; then
        ensure_php
        install_pages
    fi
    # Its own step for the pages (1.0.299): the daemon, and so these pages' API, restart now."""
b = """    if [[ -n "$WITH_WEB" ]]; then
        ensure_php
        install_pages
    else
        # A node without the pages needs otp's module all the same (1.0.375): PostgreSQL reads
        # the cluster's certificates by it - put in only with the pages, a --no-web node kept the
        # one it was installed with, and replication over TLS stopped under enforcing.
        selinux_module
    fi
    # Its own step for the pages (1.0.299): the daemon, and so these pages' API, restart now."""
assert s.count(a) == 1
open(F, 'w').write(s.replace(a, b))
print('install 375 ok')
