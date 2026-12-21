"""1.0.375 round 4, the pages (in the package folder): a sign-in through the balancer refused is not
tried again at every page, so the password works."""
import os, sys
W = sys.argv[1]          # the package's web folder


def sub(f, pairs):
    p = os.path.join(W, f)
    s = open(p).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(p, 'w').write(s)


sub('index.php', [(
"""    if ($status === 401 || $status === 403) {
        // Not this person's any more: whoever was signed in here before is not shown.
        otp_clear_session();
        unset($_COOKIE[OTP_COOKIE]);
    }""",
"""    if ($status === 401 || $status === 403) {
        // Not this person's any more: whoever was signed in here before is not shown.
        otp_clear_session();
        unset($_COOKIE[OTP_COOKIE]);
        // ...and not tried again at the next page (1.0.375): the page says "sign in with your
        // password", and the reload after it tried the balancer again - refused again, the
        // password's sign-in thrown away with it, round and round. The link "through the load
        // balancer" (?sso) tries it again.
        otp_sso_hold(true);
    }"""),
])


# The realm's form (1.0.375): its directory picked from the list of the directories the page was
# given. A directory just added (on the command line, or on the other node) can be missing from it
# for a few seconds while the daemon's copy is refreshed - the select then showed "none" and saving
# the form for anything else (a switch, a note) took the directory away from the realm. The realm's
# own directory is always one of the choices now.
sub(os.path.join('assets', 'admin.js'), [(
"""    var dir = selectBox([['', 'none']].concat((REALMS.directories || []).map(function (d) { return [d, d]; })), r.directory);""",
"""    var dirList = (REALMS.directories || []).slice();
    if (r.directory && dirList.indexOf(r.directory) < 0) dirList.push(r.directory);
    var dir = selectBox([['', 'none']].concat(dirList.map(function (d) { return [d, d]; })), r.directory);""")])
print('web 375 ok')
