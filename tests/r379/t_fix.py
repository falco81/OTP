"""t_fix.py VERSION - 1.0.379: Read again - the ask written, taken up once by each node (its plan and
health row made anew), an old ask not; the API: read for any administrator, said in the events;
the page: the button asks, the popup follows who answered, each card says when."""
import os, re, sys, json, time, tempfile
VER = sys.argv[1] if len(sys.argv) > 1 else '1.0.379'
V = os.environ.get('OTP_DIR') or '/home/claude/build/out/otp-%s' % VER
D = tempfile.mkdtemp(prefix='otp-r379-')
os.environ.update(OTP_STATE=D, OTP_CONFIG=D + '/config.json', OTP_LOGDIR=D + '/log', OTP_RUN=D + '/run',
                  OTP_STATE_DIR=D)
for x in ('log', 'run', 'web'):
    os.makedirs(os.path.join(D, x), exist_ok=True)
json.dump({'db_engine': 'sqlite', 'node_name': 'otp1'}, open(D + '/config.json', 'w'))
sys.argv = ['x']
sys.path.insert(0, V)
import otp as m  # noqa: E402
m.load_config(saved=None)
R = []


def ok(what, cond, more=''):
    R.append(bool(cond))
    print(('ok  ' if cond else 'FAIL') + ' ' + what + ((' (%s)' % str(more)[:300]) if more and not cond else ''), flush=True)


store = m.Storage(m.open_db())
store.db.make_tables()
pubs = []
orig = m.tune_publish
m.tune_publish = lambda s, most=120: pubs.append(most) or {}
try:
    m.ALERT_WORK['at'] = 5.0
    t = m.tune_reread_ask(store, 'admin')
    a = json.loads(store.get_meta('host:tune:reread'))
    ok('the ask written for every node: when, who, from where', a['at'] == t and a['by'] == 'admin' and a['from'] == 'otp1', a)
    ok('this node works its plan out at once', pubs and m.TUNE_PUB['at'] < 0, (pubs, m.TUNE_PUB['at']))
    ok('...and its health row is written now', m.ALERT_WORK['at'] < 0)
    # another node's daemon (its own memory) takes it up
    m.TUNE_REREAD['seen'] = 0.0
    m.TUNE_PUB['at'] = 100.0
    m.ALERT_WORK['at'] = 5.0
    m.tune_reread_take(store)
    ok('another node takes the ask up: its plan and health row made anew', m.TUNE_PUB['at'] < 0 and m.ALERT_WORK['at'] < 0)
    m.TUNE_PUB['at'] = 100.0
    m.ALERT_WORK['at'] = 5.0
    m.tune_reread_take(store)
    ok('...only once', m.TUNE_PUB['at'] == 100.0 and m.ALERT_WORK['at'] == 5.0)
    store.set_meta('host:tune:reread', json.dumps({'at': time.time() - 600, 'by': 'x'}))
    m.TUNE_REREAD['seen'] = 0.0
    m.tune_reread_take(store)
    ok('an ask older than two minutes (a node that was away): noted, nothing made anew', m.TUNE_PUB['at'] == 100.0 and m.TUNE_REREAD['seen'] > 0)
    store.set_meta('host:tune:reread', 'not json')
    try:
        m.tune_reread_take(store)
        ok('a broken ask: nothing raised', True)
    except Exception as e:                          # noqa: BLE001
        ok('a broken ask: nothing raised', False, e)
finally:
    m.tune_publish = orig

src = open(V + '/otp.py').read()
api = src[src.index("@route('POST', '/api/dbtune')"):]
api = api[:api.index('\n\n\n')]
ok('API: read asks h.me() only (any administrator who sees the popup)', re.search(r"== 'read':.*?s = h\.me\(\)\n", api, re.S))
ok('API: apply still needs a full administrator', "s = h.me('fulladmin')" in api and api.index("== 'read'") < api.index("h.me('fulladmin')"))
ok('API: the read is said in the events', 'to work out its database settings again' in api)
ok('the daemon takes the ask up every tick', 'tune_reread_take(store)' in src[src.index('def tune_tick('):])
js = open(V + '/web/assets/admin.js').read()
ok('page: Read again asks (tnRead)', "go: function (b) { tnRead(b); }" in js and "api('dbtune', {action: 'read'})" in js)
ok('page: follows who answered, 30 s at most', 'until: Date.now() + 30000' in js and 'tnReadState' in js)
ok('page: each card says when its node worked its settings out', "'worked out ' + age" in js)
ok('page: the reading forgotten on close', 'TN.reading = null;\n  TN.readSaid = \'\';\n  tuneForget();' in js)
cs = json.dumps(json.load(open(V + '/web/lang/cs.json')), ensure_ascii=False)
for w in ('Asking every node for its settings', 'worked out {0}', 'answered'):
    ok('Czech for "%s"' % w, w in cs)
print('ALL %d / %d' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
