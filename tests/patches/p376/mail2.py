"""1.0.376: CRAM-MD5/XOAUTH2 with letters outside ASCII said, not a crash."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import sub
A = """                raise MailError('signing in failed: %s' % e, steps)
        if msg is not None:"""
B = """                raise MailError('signing in failed: %s' % e, steps)
            except UnicodeError:
                # CRAM-MD5 or XOAUTH2 with letters outside ASCII (1.0.376): said, not a crash
                # past every handler with no step written.
                step('sign in as %s (%s)' % (user, auth.upper()), False,
                     'the account or the password holds letters outside ASCII')
                raise MailError('the account or the password holds letters outside ASCII, which '
                                '%s cannot send - choose Signing in PLAIN or LOGIN' % auth.upper(),
                                steps, permanent=True)
        if msg is not None:"""
sub('86_mail.py', [(A, B)])
print('mail2 376 ok')
