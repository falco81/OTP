"""t_helpdesk.py - 1.0.366: the helpdesk (Jira) - what otp sees wrong raised as tickets in Jira
Service Management. The built otp.py loaded as a module (its own SQLite database), a Jira of its
own on 127.0.0.1 (Cloud and Data Center shapes, from acme's tests of the same helpdesk).

    python3 t_helpdesk.py VERSION        (OTP_DIR=folder to load another build)

Off as it comes; only the gravest kinds on, faults only; one problem one ticket; the delays, the
limits, a storm as one ticket, the quiet hours; commented while it lasts, closed when it has been
over long enough, back soon on the same ticket; a ticket a person closed left closed; dedupe by
its label after the state was lost; a Jira issue on Data Center with a personal access token;
the trial sends nothing; the token never in the API, the log, an event or a ticket; a turn never
raises into otp's alerts (Jira down, settings broken, the module itself broken); the routes for
full administrators only; the module's names never meet otp's.
"""
import base64
import http.server
import importlib.util
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.parse
import atexit

VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.366'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
R = []


def ok(n, c, m=''):
    R.append(bool(c))
    print(('ok  ' if c else 'FAIL') + ' ' + n + ('' if c else ' ' + str(m)[:400]), flush=True)


TOP = tempfile.mkdtemp(prefix='t_r366_')
atexit.register(lambda: shutil.rmtree(TOP, True))
D = TOP + '/state'
os.makedirs(D + '/run')
json.dump({'db_engine': 'sqlite', 'node_name': 'fx366', 'api_port': 29966}, open(D + '/config.json', 'w'))
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D, OTP_RUN=D + '/run', OTP_STATE_DIR=D)
sys.argv = ['otp']
spec = importlib.util.spec_from_file_location('otp', V + '/otp.py')
m = importlib.util.module_from_spec(spec)
sys.modules['otp'] = m
spec.loader.exec_module(m)
m.sealing_key(make=True)
STORE = m.Storage(m.open_db())
TOKEN = 'Jira-Token-Secret-42'
before = set(vars(m))
H = m.helpdesk_mod()
ok('0 the module made in a namespace of its own: no name of otp\'s added or changed',
   set(vars(m)) == before and H.__name__ == 'otp_helpdesk', set(vars(m)) ^ before)
ok('0 its E is otp', H.E is m)


class Jira(object):
    """A Jira of its own: Cloud or Data Center, the calls otp makes (acme's test Jira)."""

    def __init__(self):
        self.reset()

    def reset(self, variant='cloud'):
        self.variant = variant
        self.calls = []
        self.issues = {}
        self.n = 100
        self.fail = None
        self.no_priority = False
        self.done = set()
        self.labels_open = {}

    def handle(self, h, method):
        u = urllib.parse.urlsplit(h.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        n = int(h.headers.get('Content-Length') or 0)
        raw = h.rfile.read(n) if n else b''
        if 'multipart/form-data' in (h.headers.get('Content-Type') or ''):
            body = {'multipart': raw, 'xsrf': h.headers.get('X-Atlassian-Token')}
        else:
            body = json.loads(raw.decode('utf-8')) if raw else None
        auth = h.headers.get('Authorization') or ''
        self.calls.append({'method': method, 'path': u.path, 'query': q, 'body': body,
                           'auth': auth, 'ua': h.headers.get('User-Agent') or ''})
        if self.fail:
            return self.fail
        want = ('Basic ' + base64.b64encode(('jan@firm.test:' + TOKEN).encode()).decode()
                if self.variant == 'cloud' else 'Bearer ' + TOKEN)
        if auth != want:
            return 401, {'errorMessages': ['You are not authenticated']}
        p = u.path
        if p == '/rest/api/2/serverInfo':
            return 200, {'deploymentType': 'Cloud' if self.variant == 'cloud' else 'DataCenter',
                         'version': '1001.0.0' if self.variant == 'cloud' else '10.3.4',
                         'serverTitle': 'Firm Jira', 'baseUrl': 'x'}
        if p == '/rest/api/2/myself':
            return 200, {'displayName': 'otp robot', 'accountId': '5b10ac', 'name': 'otp',
                         'emailAddress': 'jan@firm.test'}
        if p == '/rest/servicedeskapi/servicedesk':
            return 200, {'isLastPage': True,
                         'values': [{'id': '10', 'projectKey': 'HD', 'projectName': 'Helpdesk'},
                                    {'id': '11', 'projectKey': 'NET', 'projectName': 'Network'}]}
        if p.startswith('/rest/servicedeskapi/servicedesk/') and p.endswith('/requesttype'):
            return 200, {'isLastPage': True, 'values': [
                {'id': '25', 'name': 'Incident', 'description': 'Something broke'},
                {'id': '26', 'name': 'Server problem', 'description': ''}]}
        if p == '/rest/servicedeskapi/request' and method == 'POST':
            fv = body['requestFieldValues']
            if self.no_priority and ('priority' in fv or 'labels' in fv):
                return 400, {'errorMessage': 'The field priority is not on the form'}
            self.n += 1
            key = 'HD-%d' % self.n
            self.issues[key] = {'via': 'request', 'body': body, 'comments': [],
                                'status': 'Open', 'labels': list(fv.get('labels') or [])}
            for lb in fv.get('labels') or []:
                self.labels_open[lb] = key
            return 201, {'issueId': str(self.n), 'issueKey': key,
                         '_links': {'web': 'http://portal/%s' % key}}
        if p == '/rest/api/2/issue' and method == 'POST':
            self.n += 1
            key = '%s-%d' % (body['fields']['project']['key'], self.n)
            self.issues[key] = {'via': 'issue', 'body': body, 'comments': [], 'status': 'Open',
                                'labels': list(body['fields'].get('labels') or [])}
            for lb in body['fields'].get('labels') or []:
                self.labels_open[lb] = key
            return 201, {'id': str(self.n), 'key': key}
        parts = p.split('/')
        if p.endswith('/attachTemporaryFile'):
            self.temp = body
            return 201, {'temporaryAttachments': [{'temporaryAttachmentId': 'tmp-1'}]}
        if p.startswith('/rest/servicedeskapi/request/') and p.endswith('/attachment'):
            self.issues[parts[4]].setdefault('files', []).append(self.temp['multipart'])
            return 201, {}
        if p.startswith('/rest/api/2/issue/') and p.endswith('/attachments'):
            self.issues[parts[5]].setdefault('files', []).append(body['multipart'])
            return 200, [{'id': '1'}]
        if p.startswith('/rest/servicedeskapi/request/') and p.endswith('/comment'):
            key = parts[4]
            if key not in self.issues:
                return 404, {'errorMessage': 'no such request'}
            self.issues[key]['comments'].append(('sd', body))
            return 201, {'id': '1'}
        if p.startswith('/rest/api/2/issue/') and p.endswith('/comment'):
            key = parts[5]
            if key not in self.issues:
                return 404, {'errorMessages': ['Issue does not exist']}
            self.issues[key]['comments'].append(('api', body))
            return 201, {'id': '1'}
        if p.startswith('/rest/api/2/issue/') and p.endswith('/transitions'):
            key = parts[5]
            if method == 'GET':
                return 200, {'transitions': [{'id': '5', 'name': 'Resolve', 'to': {'name': 'Resolved'}},
                                             {'id': '901', 'name': 'Reopen', 'to': {'name': 'Open'}}]}
            t = body['transition']['id']
            if t == '5':
                self.done.add(key)
                for lb in self.issues[key]['labels']:
                    if self.labels_open.get(lb) == key:
                        self.labels_open.pop(lb)
            else:
                self.done.discard(key)
            self.issues[key].setdefault('moves', []).append(t)
            return 204, None
        if p.startswith('/rest/api/2/issue/') and len(parts) == 6 and method == 'GET':
            key = parts[5]
            if key not in self.issues:
                return 404, {'errorMessages': ['Issue does not exist']}
            done = key in self.done
            return 200, {'key': key, 'fields': {'status': {
                'name': 'Done' if done else 'Open',
                'statusCategory': {'key': 'done' if done else 'new'}}}}
        if p.startswith('/rest/api/2/issue/') and len(parts) == 6 and method == 'PUT':
            return 204, None
        if p in ('/rest/api/3/search/jql', '/rest/api/2/search'):
            want_api = '/rest/api/3/search/jql' if self.variant == 'cloud' else '/rest/api/2/search'
            if p != want_api:
                return 410, {'errorMessages': ['gone']}
            mm = re.search(r'labels = "([^"]+)"', q.get('jql', ''))
            key = self.labels_open.get(mm.group(1)) if mm else None
            return 200, {'issues': [{'key': key}] if key and key not in self.done else []}
        if p == '/rest/api/2/project':
            return 200, [{'key': 'OPS', 'name': 'Operations', 'id': '3'}]
        if p.startswith('/rest/api/2/project/'):
            return 200, {'issueTypes': [{'id': '1', 'name': 'Incident'},
                                        {'id': '2', 'name': 'Sub', 'subtask': True}]}
        return 404, {'errorMessages': ['no %s %s here' % (method, p)]}


JIRA = Jira()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _go(self, method):
        st, d = JIRA.handle(self, method)
        raw = b'' if d is None else json.dumps(d).encode()
        self.send_response(st)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._go('GET')

    def do_POST(self):
        self._go('POST')

    def do_PUT(self):
        self._go('PUT')


SRV = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
URL = 'http://127.0.0.1:%d' % SRV.server_address[1]


def P(level='bad', title='otp-b is not heard from', node='otp-b', pane='ha'):
    return {'level': level, 'node': node, 'title': title, 'said': '', 'pane': pane}


def cloud(**more):
    b = {'on': True, 'trial': False, 'variant': 'cloud', 'url': URL, 'auth': 'basic',
         'user': 'jan@firm.test', 'token': TOKEN, 'how': 'request', 'servicedesk_id': '10',
         'request_type_id': '25', 'resolve_after_min': 30, 'reopen_h': 24, 'repeat_h': 24,
         'per_hour': 6, 'per_day': 30, 'storm': 5, 'quiet': {'on': False}, 'routes': [],
         'exclude': [], 'muted': {}, 'lang': 'en'}
    b['categories'] = {c: {'on': True, 'level': 'warn', 'delay_min': 0, 'repeat_h': 0} for c in H.CAT_IDS}
    b.update(more)
    return b


def fresh(**more):
    JIRA.reset(more.pop('_variant', 'cloud'))
    for k in (H.CONFIG_KEY, H.STATE_KEY, H.LOG_KEY):
        STORE.set_meta(k, '')
    m.CONFIG['alerts_url'] = 'https://otp.example.test/admin/'
    if more.pop('_save', True):
        H.save(STORE, cloud(**more), 'test')


def secret_free(what, text):
    ok('   the token nowhere in %s' % what, TOKEN not in text and
       base64.b64encode(('jan@firm.test:' + TOKEN).encode()).decode() not in text)


# 1 as it comes: off; switched on, the trial; only the gravest kinds, faults only
fresh(_save=False)
d = H.defaults()
ok('1 off as it comes', d['on'] is False and d['trial'] is True)
want_on = {'radius': ('Highest', 5), 'cluster': ('Highest', 15), 'database': ('Highest', 10),
           'directory': ('High', 15), 'disks': ('High', 30), 'backups': ('High', 120),
           'certs': ('High', 60)}
on = {c: (v['priority'], v['delay_min']) for c, v in d['categories'].items() if v['on']}
ok('1 only the gravest kinds on, with their priority and delay', on == want_on, on)
ok('1 every kind on only for faults (not warnings)', all(v['level'] == 'bad' for v in d['categories'].values()))
ok('1 the floods held as acme has them', (d['per_hour'], d['per_day'], d['storm'], d['storm_window_min'],
                                          d['resolve_after_min'], d['reopen_h'], d['dedupe'],
                                          d['respect_maintenance']) == (6, 30, 5, 10, 30, 24, True, True))
ok('1 labelled otp', d['labels'] == ['otp'] and d['summary'].startswith('[otp]'))
for k, c in (('radius:a', 'radius'), ('radius:trouble:a', 'radius_trouble'), ('node:b', 'cluster'),
             ('split:a', 'cluster'), ('split:twice', 'cluster'), ('vip:both', 'cluster'),
             ('vip:fault:a', 'cluster'), ('clash:a', 'cluster'), ('revert:a', 'cluster'),
             ('db:a', 'database'), ('key:a', 'database'), ('dbguard:x', 'database'),
             ('repl', 'database'), ('repl:behind', 'replication'), ('repl:errors:a', 'replication'),
             ('dir:corp', 'directory'), ('disk:a:/var', 'disks'), ('backup:a', 'backups'),
             ('rbackup:a', 'backups'), ('rbverify:a', 'backups'), ('cert:pages', 'certs'),
             ('acme:vip', 'certs'), ('time:a', 'time'), ('clock:skew:a', 'time'),
             ('versions', 'updates'), ('upgrade:a', 'updates'), ('osup:failed', 'updates'),
             ('reboot:a', 'updates'), ('after:a', 'updates'), ('sec:x', 'security'), ('hisec', 'security'),
             ('selinux:a', 'security'), ('mailq', 'delivery'), ('sms:a', 'delivery'),
             ('ship:siem:a', 'delivery'), ('snmp:a', 'delivery'), ('snmp:trap:a', 'delivery'),
             ('weird', 'other')):
    if H.category_of(k) != c:
        ok('1 category of %s' % k, False, H.category_of(k))
ok('1 every key of otp\'s alerts in its category', True)
# the real alerts' keys: every prefix 88z_alerts.py adds is known
src = open(V + '/otp.py', encoding='utf-8').read()
i = src.index('def alert_problems(store')
j = src.index('\ndef ', src.index('def alert_problems_more(', i) + 10)
keys = sorted(set(re.findall(r"add\('([a-z_]+)", src[i:j])))
unknown = [k for k in keys if H.category_of(k + ':x') == 'other' and H.category_of(k) == 'other']
ok('1 no key of the alerts falls to "Anything else" (%d prefixes)' % len(keys), not unknown, unknown)
# switched off: a turn does nothing
got = H.run(STORE, problems={'node:b': P()})
ok('1 off: a turn does nothing, asks nothing', got['made'] == 0 and not JIRA.calls, got)

# 2 the settings checked, the token sealed
for bad in ({'on': True}, {'url': 'ftp://x'}, {'project_key': 'not a key'}, {'labels': ['two words']},
            {'extra_fields': '{not json'}, cloud(servicedesk_id='')):
    try:
        H.clean(STORE, bad)
        ok('2 refused: %s' % str(bad)[:50], False, 'taken')
    except ValueError:
        pass
fresh()
raw = STORE.get_meta(H.CONFIG_KEY)
ok('2 the token kept sealed', TOKEN not in raw and 'sealed' in raw, raw[:200])
pub = H.public(STORE)
ok('2 the pages see the mask only', pub['token_set'] and pub['token'] == H.SECRET_MASK and TOKEN not in json.dumps(pub))
ok('2 opened for the work', H.config(STORE)['token'] == TOKEN)
H.save(STORE, {'token': H.SECRET_MASK, 'per_hour': 3}, 'test')
ok('2 the mask sent back keeps the token', H.config(STORE)['token'] == TOKEN and H.config(STORE)['per_hour'] == 3)

# 3 the trial sends nothing
fresh(trial=True)
got = H.run(STORE, problems={'node:b': P()})
ok('3 the trial: nothing asked of Jira', got['made'] == 0 and JIRA.calls == [] and len(got['said']) == 1, got)
H.run(STORE, problems={'node:b': P()})
ok('3 the trial: said once, not every minute', len([r for r in H.log_rows(STORE) if r['action'] == 'trial']) == 1)
H.save(STORE, {'trial': False}, 'test')
got = H.run(STORE, problems={'node:b': P()})
ok('3 out of the trial: made for real', got['made'] == 1, got)

# 4 one problem one ticket; commented; a flap not closed; closed when over; back: the same one
fresh()
t0 = time.time()
pr = {'node:otp-b': P()}
got = H.run(STORE, problems=pr, now=t0)
made = [c for c in JIRA.calls if c['path'] == '/rest/servicedeskapi/request']
ok('4 one request made', got['made'] == 1 and len(made) == 1, got)
fv = made[0]['body']['requestFieldValues']
ok('4 in the service desk and its type', made[0]['body']['serviceDeskId'] == '10' and made[0]['body']['requestTypeId'] == '25')
ok('4 its summary', fv['summary'] == '[otp] otp-b is not heard from', fv['summary'])
ok('4 the link to otp\'s page of it', 'https://otp.example.test/admin/#settings/ha' in fv['description'], fv['description'][-300:])
ok('4 what to do (otp\'s words)', 'High availability' in fv['description'])
ok('4 its label (otp-…) and otp\'s', H.key_label('node:otp-b', H.config(STORE)) in fv['labels'] and 'otp' in fv['labels']
   and H.key_label('node:otp-b').startswith('otp-'), fv['labels'])
ok('4 its priority (Highest)', fv['priority'] == {'name': 'Highest'}, fv.get('priority'))
ok('4 asked as otp', all(c['ua'].startswith('otp-helpdesk/') for c in JIRA.calls))
secret_free('the request', json.dumps([c['body'] for c in made]))
H.run(STORE, problems=pr, now=t0 + 60)
ok('4 not twice', len([c for c in JIRA.calls if c['path'] == '/rest/servicedeskapi/request']) == 1)
key = list(JIRA.issues)[0]
ok('4 the log of the problem attached', len(JIRA.issues[key].get('files') or []) == 1)
att = (JIRA.issues[key].get('files') or [b''])[0].decode('utf-8', 'replace')
secret_free('the attachment', att)
H.run(STORE, problems=pr, now=t0 + 25 * 3600)
ok('4 still there after 24 h: one comment, internal', len(JIRA.issues[key]['comments']) == 1
   and JIRA.issues[key]['comments'][0][1]['public'] is False)
H.run(STORE, problems={}, now=t0 + 26 * 3600)
H.run(STORE, problems=pr, now=t0 + 26 * 3600 + 600)
ok('4 gone a moment (a flap): not closed', key not in JIRA.done)
H.run(STORE, problems={}, now=t0 + 27 * 3600)
H.run(STORE, problems={}, now=t0 + 27 * 3600 + 31 * 60)
ok('4 over for 30 min: commented and resolved', key in JIRA.done and JIRA.issues[key]['moves'] == ['5'])
H.save(STORE, {'reopen_transition': 'Reopen'}, 'test')
H.run(STORE, problems=pr, now=t0 + 30 * 3600)
ok('4 back within the day: the same ticket, reopened', len(JIRA.issues) == 1 and JIRA.issues[key]['moves'] == ['5', '901']
   and 'It is back.' in JIRA.issues[key]['comments'][-1][1]['body'])

# 5 the delays, the level, off, muted, left out - with otp's own settings as they come
fresh(_save=False)
b = cloud()
b['categories'] = {}
b['exclude'] = ['staging']
H.save(STORE, b, 'test')          # the categories as they come
t0 = time.time()
pr = {'radius:otp-a': P('bad', 'RADIUS is not listening on otp-a', 'otp-a', 'radius'),
      'disk:otp-a:/var': P('warn', 'otp-a: /var is 85 % full', 'otp-a', 'logs'),
      'versions': P('warn', 'The nodes run different versions', '', 'upgrade'),
      'time:otp-a': P('bad', 'the clock is off', 'otp-a', 'time'),
      'node:lab': P('bad', 'lab is not heard from - staging', 'lab'),
      'backup:otp-a': P('bad', 'no backup', 'otp-a', 'backup'),
      'radius:trouble:otp-a': P('bad', 'RADIUS on otp-a is in trouble', 'otp-a', 'radius')}
H.mute(STORE, 'backup:otp-a', 0, 'test')
rows = {r['key']: r for r in H.plan(STORE, H.config(STORE), pr, H.state(STORE), t0)}
ok('5 RADIUS down: waits its 5 min', rows['radius:otp-a']['verdict'] == 'wait', rows['radius:otp-a'])
ok('5 a disk nearly full (a warning): not sent', rows['disk:otp-a:/var']['verdict'] == 'off')
ok('5 versions apart: not sent (off)', rows['versions']['verdict'] == 'off')
ok('5 a clock off: not sent (off)', rows['time:otp-a']['verdict'] == 'off')
ok('5 RADIUS in trouble (answers): not sent (off)', rows['radius:trouble:otp-a']['verdict'] == 'off')
ok('5 words never sent: left out', rows['node:lab']['verdict'] == 'skip')
ok('5 muted', rows['backup:otp-a']['verdict'] == 'muted')
H.run(STORE, problems=pr, now=t0)
ok('5 nothing raised before its delay', JIRA.issues == {}, list(JIRA.issues))
H.run(STORE, problems=pr, now=t0 + 6 * 60)
ok('5 RADIUS down after 5 min: one ticket, Highest', len(JIRA.issues) == 1 and
   list(JIRA.issues.values())[0]['body']['requestFieldValues']['priority'] == {'name': 'Highest'}, list(JIRA.issues))
H.mute(STORE, 'backup:otp-a', t0 + 3 * 3600, 'test')
H.run(STORE, problems=pr, now=t0 + 4 * 3600)
ok('5 muted until a time: raised after it (its 120 min passed)', len(JIRA.issues) == 2, list(JIRA.issues))

# 6 the limits; a storm as one ticket; the quiet hours; maintenance
fresh(per_hour=2, storm=0)
t0 = time.time()
pr = {'node:n%d' % i: P('bad', 'n%d is not heard from' % i, 'n%d' % i) for i in range(5)}
got = H.run(STORE, problems=pr, now=t0)
ok('6 the limit: 2 raised, 3 held', (got['made'], got['held']) == (2, 3), got)
got = H.run(STORE, problems=pr, now=t0 + 600)
ok('6 nothing more within the hour', got['made'] == 0, got)
got = H.run(STORE, problems=pr, now=t0 + 3700)
ok('6 the next hour: 2 more', got['made'] == 2, got)
fresh(storm=3)
t0 = time.time()
pr = {'node:n%d' % i: P('bad', 'n%d is not heard from' % i, 'n%d' % i) for i in range(7)}
got = H.run(STORE, problems=pr, now=t0)
iss = list(JIRA.issues.values())
ok('6 a storm: one ticket listing them all', got['made'] == 1 and len(iss) == 1 and
   'n6 is not heard from' in iss[0]['body']['requestFieldValues']['description']
   and 'otp-storm' in iss[0]['body']['requestFieldValues']['labels'], got)
skey = list(JIRA.issues)[0]
H.run(STORE, problems=dict(list(pr.items())[:2]), now=t0 + 3600)
ok('6 some over: the storm ticket stays open', skey not in JIRA.done)
H.run(STORE, problems={}, now=t0 + 2 * 3600)
H.run(STORE, problems={}, now=t0 + 3 * 3600)
ok('6 all over: closed once', skey in JIRA.done and len(JIRA.issues) == 1)
h = time.localtime().tm_hour
fresh(quiet={'on': True, 'from': h, 'to': (h + 2) % 24, 'bad_through': False})
H.run(STORE, problems={'node:b': P()})
ok('6 the quiet hours: it waits', JIRA.issues == {})
fresh()
real_quiet = m.alerts_quiet_until
m.alerts_quiet_until = lambda store: time.time() + 3600
try:
    got = H.run(STORE, problems={'node:b': P()})
    ok('6 a node in maintenance: nothing new', JIRA.issues == {}, got)
finally:
    m.alerts_quiet_until = real_quiet

# 7 a ticket a person closed left closed; dedupe after the state was lost
fresh()
t0 = time.time()
pr = {'node:b': P()}
H.run(STORE, problems=pr, now=t0)
key = list(JIRA.issues)[0]
JIRA.done.add(key)
H.run(STORE, problems=pr, now=t0 + 25 * 3600)
ok('7 closed by a person: no comment, left', JIRA.issues[key]['comments'] == [] and H.log_rows(STORE)[0]['action'] == 'left')
H.run(STORE, problems={}, now=t0 + 26 * 3600)
H.run(STORE, problems={}, now=t0 + 27 * 3600)
ok('7 over: nothing done to it', JIRA.issues[key]['comments'] == [] and 'moves' not in JIRA.issues[key])
fresh()
JIRA.issues['HD-7'] = {'via': 'request', 'comments': [], 'labels': [], 'status': 'Open'}
JIRA.labels_open[H.key_label('node:b', H.config(STORE))] = 'HD-7'
H.run(STORE, problems={'node:b': P()})
ok('7 the state lost: the open issue with its label taken, none made', list(JIRA.issues) == ['HD-7']
   and H.state(STORE)['tickets']['node:b']['ticket'] == 'HD-7' and H.log_rows(STORE)[0]['action'] == 'found')

# 8 Data Center: a Jira issue with a personal access token; a request type without the priority
fresh(_variant='dc', variant='dc', auth='bearer', user='', how='issue', project_key='OPS',
      issue_type='Incident', servicedesk_id='', request_type_id='', assignee='jsmith')
H.run(STORE, problems={'db:otp-a': P('bad', 'The database is in trouble', 'otp-a', 'db')})
f = (JIRA.issues.get('OPS-101') or {}).get('body', {}).get('fields', {})
ok('8 Data Center: an issue in OPS, assigned by name', list(JIRA.issues) == ['OPS-101'] and f.get('issuetype') == {'name': 'Incident'}
   and f.get('assignee') == {'name': 'jsmith'}, list(JIRA.issues))
ok('8 Data Center: searched by api/2, signed in by the token', any(c['path'] == '/rest/api/2/search' for c in JIRA.calls)
   and all(c['auth'] == 'Bearer ' + TOKEN for c in JIRA.calls))
fresh()
JIRA.no_priority = True
H.run(STORE, problems={'node:b': P()})
ok('8 a request type without the priority: made without it, set after', len(JIRA.issues) == 1
   and any(c['method'] == 'PUT' for c in JIRA.calls))

# 9 Jira refusing or away: it waits, says so once; a turn never raises into otp
fresh()
JIRA.fail = (500, {'errorMessages': ['database down']})
t0 = time.time()
got = H.run(STORE, problems={'node:b': P()}, now=t0)
ok('9 Jira refusing: said', 'database down' in got['error'], got)
n = len(JIRA.calls)
H.run(STORE, problems={'node:b': P()}, now=t0 + 60)
ok('9 not asked again at once', len(JIRA.calls) == n)
ev = STORE.db.rows("SELECT words FROM events WHERE kind = 'helpdesk' ORDER BY id DESC LIMIT 1")
ok('9 an event of it', ev and 'database down' in ev[0]['words'], ev)
JIRA.fail = None
got = H.run(STORE, problems={'node:b': P()}, now=t0 + 400)
ok('9 back: made', got['made'] == 1, got)
H.save(STORE, {'token': 'wrong'}, 'test')
got = H.connection_try(None, STORE)
ok('9 a wrong token: 401 said', not got['ok'] and '401' in got['steps'][0]['words'], got)

# Jira away (nothing listens): the tick returns, raises nothing
s = socket.socket()
s.bind(('127.0.0.1', 0))
dead = 'http://127.0.0.1:%d' % s.getsockname()[1]
s.close()
fresh(url=dead, timeout_s=3)
said = []
real_ls = m.log_sparing
m.log_sparing = lambda *a, **k: said.append(a)
try:
    m.CONFIG.setdefault('alerts', 0)
    raised = None
    try:
        H._TICK['at'] = 0
        H._TICK['busy'] = False
        real_ap = m.alert_problems
        m.alert_problems = lambda store, lang='en': {'node:b': P()}
        H.tick(STORE, force=True, wait=True)
        m.helpdesk_tick(STORE)
        time.sleep(0.5)
    except Exception as e:                              # noqa: BLE001
        raised = e
    finally:
        m.alert_problems = real_ap
    ok('9 Jira away: the turn raises nothing', raised is None, raised)
    ok('9 Jira away: its error kept', 'could not be reached' in (H.state(STORE).get('last_error') or ''), H.state(STORE).get('last_error'))
    # broken settings: never raises
    STORE.set_meta(H.CONFIG_KEY, '{"on": true, "categories": 7, "quiet": "x", "per_hour": "many"')
    raised = None
    try:
        m.helpdesk_tick(STORE)
        STORE.set_meta(H.CONFIG_KEY, '{"on": true, "per_hour": "many", "url": 5}')
        H._TICK['at'] = 0
        m.helpdesk_tick(STORE)
        time.sleep(0.5)
    except Exception as e:                              # noqa: BLE001
        raised = e
    ok('9 broken settings: raises nothing', raised is None, raised)
    # the module itself broken: otp's tick goes on
    keep = m._HELPDESK['m'], m.HELPDESK_SRC
    m._HELPDESK['m'] = None
    m.HELPDESK_SRC = 'raise RuntimeError("broken on purpose")'
    raised = None
    try:
        m.helpdesk_tick(STORE)
    except Exception as e:                              # noqa: BLE001
        raised = e
    finally:
        m._HELPDESK['m'], m.HELPDESK_SRC = keep
    ok('9 the module broken: raises nothing, said in the log', raised is None and any('broken on purpose' in str(a) for a in said), said[-2:])
    # off: the module not even made
    STORE.set_meta(H.CONFIG_KEY, '')
    m._HELPDESK['m'] = None
    m.helpdesk_tick(STORE)
    ok('9 off: the module not even made', m._HELPDESK['m'] is None)
    m._HELPDESK['m'] = keep[0]
finally:
    m.log_sparing = real_ls

# 10 the alerts' tick calls it on the node that sends the alerts, after alerts_lead
i = src.index('def alerts_tick(daemon):')
body = src[i:src.index('\ndef ', i + 10)]
ok('10 alerts_tick: the helpdesk\'s turn after "not the lead: return"', body.index('helpdesk_tick(store)') >
   body.index('if not alerts_lead(store):'))

# 11 the routes: full administrators only; the token never sent back; in Czech
class FakeH(object):
    def __init__(self, role, body=None):
        self.role, self.b, self.store = role, body or {}, STORE

    def me(self, role='readonly'):
        if role == 'fulladmin' and self.role != 'fulladmin':
            raise m.ApiError(403, 'not allowed')
        return {'name': 'jan', 'role': self.role}

    def body(self):
        return self.b


def call(method, body=None, role='fulladmin'):
    fn = m._helpdesk if method == 'GET' else m._helpdesk_do
    try:
        return 200, fn(FakeH(role, body))
    except m.ApiError as e:
        return e.status, str(e)


fresh(_save=False)
st, got = call('GET')
ok('11 GET: off, the trial ready, every category', st == 200 and got['config']['on'] is False and got['config']['trial'] is True
   and len(got['categories']) == len(H.CATEGORIES), (st, str(got)[:200]))
for role in ('readonly', 'tokenadmin', 'admin'):
    st, _ = call('GET', None, role)
    st2, _ = call('POST', {'action': 'save', 'settings': {'per_hour': 1}}, role)
    ok('11 %s: refused (GET %s, save %s)' % (role, st, st2), st == 403 and st2 == 403)
st, got = call('POST', {'action': 'save', 'settings': {'on': True}})
ok('11 switched on with nothing set: refused, saying why', st == 400 and 'address' in str(got), (st, got))
st, got = call('POST', {'action': 'try', 'config': dict(cloud(), on=False)})
ok('11 tried before saved', st == 200 and got.get('ok'), got)
st, got = call('POST', {'action': 'save', 'settings': cloud(trial=True)})
ok('11 saved: the mask sent back', st == 200 and got['config']['token'] == H.SECRET_MASK, got)
st, got = call('GET')
secret_free('GET /api/helpdesk', json.dumps(got))
st, got = call('POST', {'action': 'lookup', 'what': 'request_types', 'servicedesk_id': '10'})
ok('11 lookup', st == 200 and [x['id'] for x in got['items']] == ['25', '26'], got)
st, got = call('POST', {'action': 'run'})
ok('11 run', st == 200, got)
st, got = call('POST', {'action': 'test'})
ok('11 a test ticket', st == 200 and got['ticket']['key'].startswith('HD-')
   and 'otp-test' in JIRA.issues[got['ticket']['key']]['body']['requestFieldValues']['labels'], got)
st, got = call('POST', {'action': 'mute', 'key': 'node:x', 'until': 0})
ok('11 mute', st == 200 and got['muted'] == {'node:x': 0.0}, got)
st, got = call('POST', {'action': 'sample'})
ok('11 the preview', st == 200 and got['ticket']['summary'] and got['choices'], str(got)[:200])
st, got = call('POST', {'action': 'sample', 'key': 'radius:otp-b'})
ok('11 the preview of an example: RADIUS', st == 200 and 'RADIUS' in got['ticket']['summary'], str(got)[:200])
st, got = call('POST', {'action': 'log'})
ok('11 log', st == 200 and got['log'], got)
secret_free('the log', json.dumps(got))
st, got = call('POST', {'action': 'nonsense'})
ok('11 no such action: 400', st == 400)
H.save(STORE, {'lang': 'cs'}, 'test')
st, got = call('POST', {'action': 'sample', 'key': 'node:otp-b'})
ok('11 in Czech: the ticket\'s words', st == 200 and ('Co dělat' in got['ticket']['description']
                                                     or 'Otevřít v otp' in got['ticket']['description']),
   str(got)[:400])
# every action an event (so the SIEM), who did it and what changed (1.0.357)
def ev_has(*words):
    return [r['words'] for r in STORE.db.rows('SELECT words FROM events') if all(x in r['words'] for x in words)]
ok('11 event: the connection tried, by whom', ev_has('the connection to the helpdesk (Jira) was tried by jan: it works'))
ok('11 event: a turn run, by whom', ev_has('a turn of the helpdesk (Jira) was run by jan'))
ok('11 event: the test ticket, by whom', ev_has('a test ticket', 'by jan'))
ok('11 event: muted, by whom', ev_has('node:x muted for good by jan'))
ok('11 event: the settings, what changed old -> new', ev_has('settings were changed by test', 'lang: "en" -> "cs"'),
   ev_has('settings were changed by test'))
ok('11 event: saved with the token: "the token", never its value', ev_has('settings were changed by jan', 'the token'))
st, got = call('POST', {'action': 'save', 'settings': {'per_hour': 3}})
ok('11 event: a number changed, old -> new', st == 200 and ev_has('per_hour: 6 -> 3'), ev_has('per_hour'))
st0 = H.state(STORE)
st0['tickets']['node:y'] = {'ticket': 'HD-9', 'made': time.time()}
H._save_state(STORE, st0)
st, got = call('POST', {'action': 'forget', 'key': 'node:y'})
ok('11 forget, and its event', st == 200 and got['forgotten'] and ev_has('the ticket of node:y was forgotten by jan'), got)
evs = json.dumps(STORE.db.rows('SELECT words FROM events'))
secret_free('the events', evs)
secret_free('the log of the helpdesk', json.dumps(H.log_rows(STORE, 400)))
secret_free('the tickets', json.dumps({k: v.get('body') for k, v in JIRA.issues.items()}))

# 12 found in acme (1.0.366): Off is off - a live helpdesk switched off, a turn run by hand
fresh()
STORE.set_meta(H.CONFIG_KEY, json.dumps(dict(json.loads(STORE.get_meta(H.CONFIG_KEY)), on=False, trial=False)))
got = H.run(STORE, problems={'node:b': P()}, force=True)
ok('12 switched off after live, "Run a turn now": nothing raised in Jira, said as a trial',
   JIRA.issues == {} and got['made'] == 0 and got['trial'] is True and
   not [c for c in JIRA.calls if c['method'] == 'POST'], (got, [c['path'] for c in JIRA.calls]))
st, got = call('POST', {'action': 'run'})
ok('12 the same through the API', st == 200 and JIRA.issues == {}, got)
# the overview lists only what may make a ticket: a category switched off is not "Not sent" there
fresh()
c = json.loads(STORE.get_meta(H.CONFIG_KEY))
c['categories']['other'] = dict(c['categories'].get('other') or {}, on=False)
STORE.set_meta(H.CONFIG_KEY, json.dumps(c))
real = m.alert_problems
m.alert_problems = lambda store, lang='en': {'node:b': P(), 'zzz:thing': P(title='something else')}
try:
    if hasattr(H, 'E'):
        H.E.alert_problems = m.alert_problems
    ov = H.overview(STORE)
finally:
    m.alert_problems = real
    if hasattr(H, 'E'):
        H.E.alert_problems = real
ks = [r['key'] for r in ov['problems']]
ok('12 the overview: a problem of a category switched off is not listed', 'zzz:thing' not in ks and 'node:b' in ks, ks)
ok('12 nor counted on its tab', 'other' not in ov['counts'], ov['counts'])

SRV.shutdown()
print('ALL %d/%d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
