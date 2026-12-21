"""1.0.376: SMTP sign-in and greeting with letters outside ASCII."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import sub
sub('86_mail.py', [
("""    helo = str(helo or CONFIG.get('mail_helo') or socket.getfqdn() or 'localhost')
""",
"""    helo = str(helo or CONFIG.get('mail_helo') or socket.getfqdn() or 'localhost')
    # A name with letters outside ASCII greeted in its IDNA form (1.0.376): smtplib sends the
    # line in ASCII, and every message failed before the greeting with "'ascii' codec".
    helo = smtp_ascii_name(helo)
"""),
("""def _xoauth2(user, token):""",
"""def smtp_ascii_name(name):
    \"\"\"`name` as SMTP can carry it (1.0.376): IDNA for a name with letters outside ASCII.\"\"\"
    name = str(name or '')
    try:
        name.encode('ascii')
        return name
    except UnicodeError:
        pass
    try:
        return name.encode('idna').decode('ascii')
    except UnicodeError:
        return 'localhost'


def smtp_auth_utf8(conn, mech, user, pw):
    \"\"\"PLAIN or LOGIN with an account or a password outside ASCII, in UTF-8 (1.0.376):
    smtplib encodes them in ASCII and failed every message. Raises SMTPAuthenticationError
    as smtplib does.\"\"\"
    b64 = lambda v: base64.b64encode(v.encode('utf-8')).decode('ascii')
    if mech == 'PLAIN':
        code, said = conn.docmd('AUTH', 'PLAIN ' + b64('\\0%s\\0%s' % (user, pw)))
    else:
        code, said = conn.docmd('AUTH', 'LOGIN ' + b64(user))
        if code == 334:
            code, said = conn.docmd(b64(pw))
    if code not in (235, 503):
        raise smtplib.SMTPAuthenticationError(code, said)


def _smtp_ascii(*vals):
    try:
        for v in vals:
            str(v or '').encode('ascii')
        return True
    except UnicodeError:
        return False


def _xoauth2(user, token):"""),
("""            try:
                if auth == 'auto':
                    conn.login(user, pw)""",
"""            try:
                if auth in ('auto', 'plain', 'login') and not _smtp_ascii(user, pw):
                    mech = auth.upper()
                    if auth == 'auto':
                        mech = 'PLAIN' if 'PLAIN' in offered or 'LOGIN' not in offered else 'LOGIN'
                    smtp_auth_utf8(conn, mech, user, pw)
                elif auth == 'auto':
                    conn.login(user, pw)"""),
])
print('mail 376 ok')
