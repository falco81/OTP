"""t_jira.py VERSION - 1.0.372, round 1 of the bug hunt: the helpdesk (Jira). The Jira of r366's test
(its head run here), and: one ticket Jira refuses no longer stops the turn; the trial and the
maintenance never close or forget a real ticket; an answer not as expected keeps the turn's state;
'A ticket closed in Jira' switched off obeyed; a storm's problems reopened on its ticket; the kept
token never sent to another address."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, '..', 'r366', 't_helpdesk.py')).read()
if len(sys.argv) < 2:
    sys.argv.append('1.0.372')
exec(compile(SRC[:SRC.index('# 1 as it comes')], 't_helpdesk(head)', 'exec'))

ORIG = JIRA.handle
RULE = []


def handle(h, method):
    import io
    n = int(h.headers.get('Content-Length') or 0)
    raw = h.rfile.read(n) if n else b''
    h.rfile = io.BytesIO(raw)
    for r in RULE:
        if r['pred'](method, h.path) and (not r.get('body') or r['body'] in raw):
            JIRA.calls.append({'method': method, 'path': h.path, 'body': None, 'refused': True})
            r['n'] = r.get('n', 0) + 1
            return r['resp'](r['n'])
    return ORIG(h, method)


JIRA.handle = handle


def creates():
    return [c for c in JIRA.calls if c['method'] == 'POST' and c['path'].startswith('/rest/servicedeskapi/request')
            and c['path'].rstrip('/') == '/rest/servicedeskapi/request' and not c.get('refused')]


def st():
    return H.state(STORE)


T0 = time.time()

# A. one comment refused (403): the other ticket commented, no error, no wait
fresh(repeat_h=1)
RULE[:] = []
got = H.run(STORE, problems={'node:b': P(), 'db:a': P(title='db a', node='otp-a')}, now=T0)
tk = {k: v['ticket'] for k, v in st()['tickets'].items()}
ok('A two tickets made', got['made'] == 2 and len(tk) == 2, got)
bad = tk['node:b']
RULE.append({'pred': lambda m_, p: m_ == 'POST' and p.endswith('/%s/comment' % bad), 'resp': lambda n: (403, {'errorMessage': 'no'})})
got = H.run(STORE, problems={'node:b': P(), 'db:a': P(title='db a', node='otp-a')}, now=T0 + 7200)
ok('A the refused comment is that ticket\'s alone: the turn says no error', not got['error'] and not st().get('back_until'), got)
ok('A ...and the other ticket was commented', len(JIRA.issues[tk['db:a']]['comments']) == 1, JIRA.issues[tk['db:a']]['comments'])
ok('A ...and the refusal is in the log', any('refused' in (x.get('words') or '') for x in H.log_rows(STORE, 20)))

# B. one ticket refused (400, every time - the retry without the priority too): the other made,
# the refused one held an hour, then tried again
fresh()
RULE[:] = [{'pred': lambda m_, p: m_ == 'POST' and p.rstrip('/') == '/rest/servicedeskapi/request',
            'body': b'db a', 'resp': lambda n: (400, {'errorMessage': 'bad request type'})}]
pr = {'node:b': P(), 'db:a': P(title='db a', node='otp-a')}
got = H.run(STORE, problems=pr, now=T0)
ok('B one refused, the other made, the turn says no error', got['made'] == 1 and got['held'] == 1 and not got['error'], got)
s = st()
refused = list((s.get('refused') or {}).keys())
ok('B ...the refused one noted', len(refused) == 1 and refused[0] not in s['tickets'], s.get('refused'))
n = len(creates())
got = H.run(STORE, problems=pr, now=T0 + 60)
ok('B ...not asked again within the hour', len(creates()) == n and got['held'] == 1, got)
RULE[:] = []
got = H.run(STORE, problems=pr, now=T0 + 3700)
ok('B ...asked again after it, and made', got['made'] == 1 and len(st()['tickets']) == 2, got)

# C. the trial keeps the real tickets of the live days
fresh()
RULE[:] = []
H.run(STORE, problems={'node:b': P()}, now=T0)
real = st()['tickets']['node:b']['ticket']
H.save(STORE, {'token': H.SECRET_MASK, 'trial': True}, 'test')
H.run(STORE, problems={}, now=T0 + 3600)
H.run(STORE, problems={}, now=T0 + 7200)
s = st()
ok('C in the trial, a real ticket whose problem is over is kept', s['tickets'].get('node:b', {}).get('ticket') == real, s['tickets'])
ok('C ...and nothing sent to it', not JIRA.issues[real]['comments'] and real not in JIRA.done)
H.save(STORE, {'token': H.SECRET_MASK, 'trial': False}, 'test')
H.run(STORE, problems={}, now=T0 + 3 * 3600)
H.run(STORE, problems={}, now=T0 + 4 * 3600)
ok('C live again: closed in Jira then', real in JIRA.done and 'node:b' not in st()['tickets'], st()['tickets'])
# the trial and a problem back soon: the real ticket stays among the closed
H.save(STORE, {'token': H.SECRET_MASK, 'trial': True}, 'test')
H.run(STORE, problems={'node:b': P()}, now=T0 + 5 * 3600)
s = st()
ok('C the trial, back soon: noted for the trial, the real ticket still among the closed',
   s['tickets'].get('node:b', {}).get('ticket') == 'TRIAL' and s['closed'].get('node:b', {}).get('ticket') == real, s)
H.save(STORE, {'token': H.SECRET_MASK, 'trial': False}, 'test')
H.run(STORE, problems={'node:b': P()}, now=T0 + 5 * 3600 + 60)
ok('C ...live again: the same ticket commented "It is back"',
   st()['tickets'].get('node:b', {}).get('ticket') == real and
   any('back' in str(c[1]).lower() for c in JIRA.issues[real]['comments']), JIRA.issues[real]['comments'])

# D. the maintenance: what it hides is not over
fresh(repeat_h=1)
H.run(STORE, problems={'db:a': P(title='db a')}, now=T0)
real = st()['tickets']['db:a']['ticket']
was = m.alerts_quiet_until
m.alerts_quiet_until = lambda store: time.time() + 3 * 3600
try:
    H.run(STORE, problems={}, now=T0 + 40 * 60)
    H.run(STORE, problems={}, now=T0 + 80 * 60)
    H.run(STORE, problems={'db:a': P(title='db a')}, now=T0 + 150 * 60)
finally:
    m.alerts_quiet_until = was
ok('D in maintenance: not closed, not commented', real not in JIRA.done and not JIRA.issues[real]['comments']
   and st()['tickets'].get('db:a', {}).get('ticket') == real, (JIRA.issues[real], st()['tickets']))
H.run(STORE, problems={}, now=T0 + 160 * 60)
ok('D ...out of it, over: counted from then, not at once', real not in JIRA.done)
H.run(STORE, problems={}, now=T0 + 200 * 60)
ok('D ...and closed after its time', real in JIRA.done)

# E. an answer not as expected: what the turn made is kept, not made again
fresh()
RULE[:] = [{'pred': (lambda c: (lambda m_, p: m_ == 'POST' and p.rstrip('/') == '/rest/servicedeskapi/request'
                                and c.update(n=c.get('n', 0) + 1) is None and c['n'] == 2))({}),
            'resp': lambda n: (201, ['not', 'an', 'object'])}]
got = H.run(STORE, problems={'db:a': P(title='db a'), 'node:b': P()}, now=T0)
s = st()
ok('E the turn failed, said so', 'failed' in (got['error'] or '') and s.get('last_error'), got)
ok('E ...the ticket made before it kept', len(s['tickets']) == 1, s['tickets'])
n = len(creates())
RULE[:] = []
H.run(STORE, problems={'db:a': P(title='db a'), 'node:b': P()}, now=T0 + 4000)
ok('E ...the next turn makes only the other', len(creates()) == n + 1 and len(st()['tickets']) == 2, (len(creates()), n, st()['tickets']))

# F. 'A ticket closed in Jira' switched off: not asked, commented
fresh(repeat_h=1, leave_human_closed=False)
H.run(STORE, problems={'node:b': P()}, now=T0)
real = st()['tickets']['node:b']['ticket']
JIRA.done.add(real)
JIRA.calls[:] = []
H.run(STORE, problems={'node:b': P()}, now=T0 + 7200)
ok('F switched off: its state not asked, commented', not any(c['method'] == 'GET' and c['path'].endswith('/' + real) for c in JIRA.calls)
   and JIRA.issues[real]['comments'], JIRA.calls)
fresh(repeat_h=1)
H.run(STORE, problems={'node:b': P()}, now=T0)
real = st()['tickets']['node:b']['ticket']
JIRA.done.add(real)
H.run(STORE, problems={'node:b': P()}, now=T0 + 7200)
ok('F on (as it comes): left closed, as before', not JIRA.issues[real]['comments'] and st()['tickets']['node:b'].get('human_closed'))

# G. a storm's problems back soon: on the storm's ticket
fresh(storm=2)
pr = {'node:b': P(), 'db:a': P(title='db a'), 'disk:a:/var': P(title='disk')}
got = H.run(STORE, problems=pr, now=T0)
tickets = {v['ticket'] for v in st()['tickets'].values()}
ok('G one storm ticket', got['made'] == 1 and len(tickets) == 1, (got, tickets))
storm = tickets.pop()
H.run(STORE, problems={}, now=T0 + 60)
H.run(STORE, problems={}, now=T0 + 40 * 60)
s = st()
ok('G over: each of its problems among the closed', all(s['closed'].get(k, {}).get('ticket') == storm for k in pr), s['closed'])
H.run(STORE, problems={'db:a': P(title='db a')}, now=T0 + 50 * 60)
ok('G one back soon: the storm\'s ticket again, no new one', st()['tickets'].get('db:a', {}).get('ticket') == storm, st()['tickets'])

# H. the kept token only to the address kept
fresh()
try:
    m._hd_over(H, STORE, {'url': 'https://elsewhere.example', 'token': H.SECRET_MASK})
    ok('H another address with the kept token: refused', False)
except m.ApiError as e:
    ok('H another address with the kept token: refused (400)', e.status == 400, e)
ok('H ...typed again: taken', m._hd_over(H, STORE, {'url': 'https://elsewhere.example', 'token': 'typed'})['token'] == 'typed')
ok('H the same address, the kept token: taken', 'token' not in m._hd_over(H, STORE, {'url': URL, 'token': H.SECRET_MASK}))

# I. a turn by hand only where the turns run
src = open(V + '/otp.py', encoding='utf-8').read()
i = src.index("if act == 'run':", src.index('def _helpdesk_do('))
ok('I a turn by hand refused off the node that leads (409)', 'not alerts_lead(h.store)' in src[i:i + 300] and '409' in src[i:i + 300])
js = open(V + '/web/assets/helpdesk.js', encoding='utf-8').read()
ok('I ...its button off there, and Save held while the JSON is not valid',
   'HD.d.lead === false' in js and ".hd-extra.bad" in js)
SRV.shutdown()
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
