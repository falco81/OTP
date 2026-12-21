"""1.0.376: a mail still being sent by this node was taken back as stuck and sent twice."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import sub
sub('86_mail.py', [
("""def mailq_attempt(store, qid, msg=None, raise_err=False, claimed=False):
    rec, raw = mailq_read(store, qid)""",
"""MAILQ_FLYING = set()            # qids this process is sending now (1.0.376)
MAILQ_FLYING_LOCK = threading.Lock()


def mailq_attempt(store, qid, msg=None, raise_err=False, claimed=False):
    \"\"\"One try of one queued mail; while it runs, the queue's tick of this node never takes it
    back as stuck (1.0.376): a slow relay past 10 min had it sent a second time.\"\"\"
    with MAILQ_FLYING_LOCK:
        MAILQ_FLYING.add(qid)
    try:
        return _mailq_attempt(store, qid, msg, raise_err, claimed)
    finally:
        with MAILQ_FLYING_LOCK:
            MAILQ_FLYING.discard(qid)


def _mailq_attempt(store, qid, msg=None, raise_err=False, claimed=False):
    rec, raw = mailq_read(store, qid)"""),
("""            stuck = 600 if rec.get('kind') not in ('code', 'verify') else \\
                4 * int(CONFIG.get('smtp_timeout_s') or 20) + 90
            if state == 'sending' and now - fnum(rec.get('last_try')) > stuck and \\""",
"""            stuck = 600 if rec.get('kind') not in ('code', 'verify') else \\
                4 * int(CONFIG.get('smtp_timeout_s') or 20) + 90
            if state == 'sending' and qid in MAILQ_FLYING:
                continue                # still being sent here (1.0.376)
            if state == 'sending' and now - fnum(rec.get('last_try')) > stuck and \\"""),
])
print('mailq 376 ok')
