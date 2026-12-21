"""1.0.376: an alert mail that cannot be built (no From) lost its "over" notices and events."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import sub
sub('88z_alerts.py', [(
"""        msg = alert_mail(new, still + others, gone, events, to, lang,
                         left=len([p for p in cur.values() if p['sent'] or p['key'] in said]))
        entry = alert_send(store, msg, to, 'alert', sorted(said) +
                           ['over:' + str(p.get('key') or '') for p in gone])""",
"""        # A mail that cannot be built (1.0.376) - no From address set - is a mail not sent: its
        # "over" notices and events kept for the next, as when the sending fails. They were
        # taken as said and lost, the exception past every put-back.
        try:
            msg = alert_mail(new, still + others, gone, events, to, lang,
                             left=len([p for p in cur.values() if p['sent'] or p['key'] in said]))
        except Exception as e:                          # noqa: BLE001
            log('the alert mail could not be made: %s' % e, 'warn')
            msg = None
        entry = alert_send(store, msg, to, 'alert', sorted(said) +
                           ['over:' + str(p.get('key') or '') for p in gone]) \\
            if msg is not None else {'ok': False}""")])
print('alerts 376 ok')
