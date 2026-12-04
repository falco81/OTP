"""1.0.342 (server, PARTS): the message texts' preview of a token's mail shown with no sender address
set yet (mail not set up) - it broke, "no sender address is set", and showed nothing; a read of the SSH
server that the root helper did not answer in time (busy with SELinux's module) not left on the page:
tried again in 30 s and gone once a read gets through; the words of a helper not answering say it may be busy."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit(PARTS / '86_mail.py', [
("""def token_mail(to, name, picture, codes=None, lang='cs', display='', by='', pending=False,
               portal_url='', w=None):""",
 """def token_mail(to, name, picture, codes=None, lang='cs', display='', by='', pending=False,
               portal_url='', w=None, sender=None):"""),
("""    msg['Subject'] = w['subject'].format(site=site)
    sender = mail_sender()
    if not sender:""",
 """    msg['Subject'] = w['subject'].format(site=site)
    sender = sender or mail_sender()
    if not sender:"""),
])
edit(PARTS / '86t_texts.py', [
("""                         lang=lang, display=smp['name'], by=smp['by'], pending=True, w=w)
        page = msg.get_payload()[1].get_payload()[0].get_content()""",
 """                         lang=lang, display=smp['name'], by=smp['by'], pending=True, w=w,
                         # Only looked at, never sent (1.0.342): shown with mail not set up yet too.
                         sender=mail_sender() or 'otp@example.cz')
        page = msg.get_payload()[1].get_payload()[0].get_content()"""),
])

OLD_T = """    raise ValueError('the root helper of this node did not answer in %d s - is otp-web.path '
                     'running?  systemctl status otp-web.path' % wait)"""
NEW_T = """    # Busy is the likelier (1.0.342): it does one thing asked at a time, and SELinux's module or an
    # update takes minutes.
    raise ValueError('the root helper of this node did not answer in %d s - busy with something else '
                     'asked of it (SELinux\\'s module, an update), or not running?  systemctl status '
                     'otp-web.path' % wait)"""
edit(PARTS / '87m_ntp.py', [(OLD_T, NEW_T)])
edit(PARTS / '87n_net.py', [(OLD_T, NEW_T)])
edit(PARTS / '87h_host.py', [
("""    if not todo and time.time() - HOST_WORK['sshd_read'] < 300 and now:
        return""",
 """    # A read the helper did not answer (1.0.342) tried again soon, not in five minutes.
    if not todo and time.time() - HOST_WORK['sshd_read'] < (30 if now.get('error_read') else 300) and now:
        return"""),
("""                    if what != 'apply':
                        row['error'] = '' if what != 'read' else row.get('error', '')
                except ValueError as e:
                    if what == 'apply':
                        row.update(failed=c['hash'], error=str(e)[:300])""",
 """                    if what != 'apply':
                        # A read that failed is gone once one gets through (1.0.342): kept, the
                        # helper busy a minute with SELinux's module left it on the page for good.
                        row['error'] = '' if what != 'read' or row.get('error_read') else row.get('error', '')
                        row.pop('error_read', None)
                except ValueError as e:
                    if what == 'apply':
                        row.pop('error_read', None)
                        row.update(failed=c['hash'], error=str(e)[:300])"""),
("""                    else:
                        row['error'] = str(e)[:300]
            HOST_WORK['sshd_read'] = time.time()""",
 """                    else:
                        row['error'] = str(e)[:300]
                        row['error_read'] = what in ('read', 'went-back')
            HOST_WORK['sshd_read'] = time.time()"""),
])
