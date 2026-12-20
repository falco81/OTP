"""1.0.371: the data checksums of a node switched on from the pages - asked in the database, done by
that node's root helper (otp --pg-checksums on --yes in a unit of its own), followed on any node."""
import sys
P = '/home/claude/build/parts/'


def sub(f, pairs):
    s = open(P + f).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:80])
        s = s.replace(a, b)
    open(P + f, 'w').write(s)


HOST = r'''

# ---- the data checksums switched on from the pages (1.0.371) -------------------------------------
# Asked of a node in a row of the asking node's own ('host:sums:want:NODE@@ASKER', node_key), answered
# by the node in a row of its own ('host:sums:node:NODE'). The work is otp --pg-checksums on --yes,
# run as root by that node's root helper in a unit of its own - it stops otp and PostgreSQL there, so
# the daemon that asked for it may be gone a moment and pick it up again when it is back.
SUMS_ASK_S = 600
SUMS_MARKS = ('maint', 'stopped', 'written', 'started', 'repl', 'back')
SUMS = {'busy': False}


def sums_row(store, name):
    return _meta_json(store, 'host:sums:node:' + name) or {}


def sums_put(store, row, **kw):
    row.update(kw, at=time.time())
    store.set_meta('host:sums:node:' + node_name(), json.dumps(row))
    return row


def sums_asks(store, name):
    """The asks for `name` not taken by it yet, fresh."""
    row = sums_row(store, name)
    out = []
    for r in node_key_rows(store, 'host:sums:want', name):
        a = json_obj(r['v'])
        if isinstance(a, dict) and a.get('id') and a['id'] not in (row.get('asked') or []) and \
                time.time() - fnum(a.get('at')) < SUMS_ASK_S:
            out.append(a)
    return out


def sums_busy(store):
    """The node whose checksums are being switched on now, or asked to be, or ''."""
    for n in host_nodes(store):
        r = sums_row(store, n)
        if r.get('state') == 'running' and time.time() - fnum(r.get('at')) < 1800:
            return n
        if sums_asks(store, n):
            return n
    return ''


def sums_why_not(store, name, view=None):
    """Why the checksums of `name` cannot be switched on from the pages now, or ''."""
    if store.db.engine != 'postgres':
        return 'the database is %s - data checksums are PostgreSQL\'s' % store.db.engine
    nodes = host_nodes(store)
    if name not in nodes:
        return 'there is no node called %s' % name
    view = view if view is not None else (db_sums_view(store) or [])
    me = next((v for v in view if v.get('name') == name), {})
    if me.get('on'):
        return 'they are on already'
    if me.get('unknown'):
        return '%s has not said yet whether they are on - it does within a few minutes of 1.0.371 there' % name
    if me.get('here') is False:
        return 'PostgreSQL of %s is on its database server - switch them on there' % name
    busy = sums_busy(store)
    if busy:
        return 'the checksums of %s are being switched on - one node at a time' % busy
    other = cluster_busy(store)
    if other:
        return '%s - wait for it to end' % other
    if len(nodes) > 1:
        alive = host_alive(store)
        if not alive.get(name):
            return '%s is not heard from' % name
        answering = [n for n in nodes if n != name and alive.get(n) and
                     not (maintenance_row(store, n) or {}).get('on') and
                     (n == node_name() or not node_stepped_aside(store, n))]
        if not answering:
            return 'no other node is in service to answer RADIUS meanwhile'
        if CONFIG.get('ha_mode') == 'replicated':
            try:
                rep = ha_repl_state(store)
            except Exception:                           # noqa: BLE001
                rep = {}
            if rep.get('broken'):
                return 'the replication between the nodes is broken - rebuild first'
            if not rep.get('healthy'):
                return 'the replication between the nodes does not go both ways now'
    elif not WEB_DIR.is_dir():
        return 'the root helper of this node is not set up (otp-web.path)'
    return ''


def sums_ask(store, name, by):
    why = sums_why_not(store, name)
    if why:
        raise ValueError(why)
    a = {'id': secrets.token_hex(6), 'by': str(by)[:100], 'at': time.time(), 'from': node_name()}
    store.set_meta(node_key('host:sums:want', name), json.dumps(a))
    store.add_event('settings', '%s asked for the data checksums of %s to be switched on%s' % (
        by, name, '' if name == node_name() else ' (from %s)' % node_name()), 'warn', who=by)
    return a


def _sums_read():
    try:
        got = json.loads((WEB_DIR / 'pgsums.json').read_text())
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def sums_tick(daemon):
    """Every few seconds: an ask for this node taken up; the work the helper does followed."""
    store = daemon.store
    if SUMS['busy'] or store.db.engine != 'postgres':
        return
    me = node_name()
    row = sums_row(store, me)
    if row.get('state') == 'running':
        got = _sums_read()
        if got.get('id') != row.get('job'):
            if time.time() - fnum(row.get('began')) > 900:
                sums_put(store, row, state='failed', ended=time.time(),
                         said='the root helper of %s said nothing about it - is otp-web.path running?' % me)
            return
        marks = [m for m in SUMS_MARKS if m in (got.get('marks') or [])]
        upd = {'marks': marks, 'lines': [str(x)[:300] for x in (got.get('lines') or [])][-60:],
               'size': int(fnum(got.get('size')))}
        if got.get('state') in ('done', 'failed'):
            PG_SUMS['at'] = -1e12
            sums_put(store, row, state=got['state'], ended=fnum(got.get('ended')) or time.time(),
                     said=str(got.get('said') or '')[:400], **upd)
        elif upd['marks'] != row.get('marks') or time.time() - fnum(row.get('at')) > 3:
            sums_put(store, row, **upd)
        return
    for a in sums_asks(store, me):
        SUMS['busy'] = True
        threading.Thread(target=_sums_go, args=(daemon, a), name='otp-sums', daemon=True).start()
        return


def _sums_go(daemon, a):
    store = daemon.store
    me = node_name()
    try:
        row = sums_row(store, me)
        asked = (list(row.get('asked') or []) + [a['id']])[-20:]
        base = {'id': a['id'], 'by': a.get('by'), 'from': a.get('from'), 'asked': asked,
                'began': time.time(), 'marks': [], 'lines': [], 'said': ''}
        try:
            got = root_ask('pgsums.ask', 'pgsums.ans', {'do': 'run', 'by': '%s (pages, on %s)' % (
                a.get('by') or '?', a.get('from') or me)}, 60)
            sums_put(store, dict(base, state='running', job=str(got.get('job') or '')))
        except ValueError as e:
            sums_put(store, dict(base, state='failed', ended=time.time(), said=str(e)[:400]))
            store.add_event('settings', 'the data checksums of %s could not be switched on: %s' % (me, e), 'bad')
    except Exception as e:                              # noqa: BLE001
        log('the data checksums: %s' % e, 'warn')
    finally:
        SUMS['busy'] = False


def sums_jobs(store):
    """Each node's last switching on, for the pages: its row, or 'asked' while an ask waits."""
    out = {}
    for n in host_nodes(store):
        r = sums_row(store, n)
        if sums_asks(store, n):
            r = {'state': 'asked', 'at': time.time()}
        if r and time.time() - fnum(r.get('ended') or r.get('at')) < 86400:
            out[n] = {k: r.get(k) for k in ('state', 'by', 'from', 'began', 'ended', 'marks', 'lines',
                                            'said', 'size', 'at')}
    return out
'''

sub('87h_host.py', [('''# -- the updates -----------------------------------------------------------------------
OSUP_STATES''', HOST.lstrip('\n') + '''

# -- the updates -----------------------------------------------------------------------
OSUP_STATES''')])

sub('87n_net.py', [('''        if 'power' not in skip and power_busy(store):
            return 'a restart or a power-off is under way'
    except Exception:''', '''        if 'power' not in skip and power_busy(store):
            return 'a restart or a power-off is under way'
        # The checksums of a node being switched on (1.0.371): its PostgreSQL stops a moment.
        if 'sums' not in skip:
            n = sums_busy(store)
            if n:
                return 'the data checksums of %s are being switched on' % n
    except Exception:''')])

sub('80_daemon.py', [('''                try:
                    osup_tick(self)             # the updates of the system (1.0.158)''', '''                try:
                    sums_tick(self)             # the data checksums asked on the pages (1.0.371)
                except Exception as e:          # noqa: BLE001
                    log_sparing('sums-tick', 'the data checksums: %s' % e, 'warn', every=600)
                try:
                    osup_tick(self)             # the updates of the system (1.0.158)''')])

sub('90_api.py', [('''@route('GET', '/api/dbsums')
def _db_sums(h):
    h.me()
    return {'checksums': db_sums_view(h.store), 'mode': CONFIG.get('ha_mode') or '',
            'engine': h.store.db.engine}''', '''@route('GET', '/api/dbsums')
def _db_sums(h):
    h.me()
    view = db_sums_view(h.store)
    out = {'checksums': view, 'mode': CONFIG.get('ha_mode') or '', 'engine': h.store.db.engine}
    # Switched on from the pages (1.0.371): what each node's last run said, and why not where not.
    if h.store.db.engine == 'postgres':
        try:
            out['jobs'] = sums_jobs(h.store)
            alive = host_alive(h.store)
            for n in view or []:
                n['alive'] = alive.get(n.get('name'), False)
                n['maint'] = bool((maintenance_row(h.store, n.get('name')) or {}).get('on'))
                n['why_not'] = sums_why_not(h.store, n.get('name'), view)
            out['cluster'] = len(host_nodes(h.store)) > 1
        except Exception as e:                          # noqa: BLE001
            out['jobs_error'] = str(e)[:200]
    return out


@route('POST', '/api/dbsums')
def _db_sums_do(h):
    s = h.me('fulladmin')
    b = h.body()
    if str(b.get('action') or '') != 'on':
        raise ApiError(400, 'on only')
    name = str(b.get('node') or node_name())[:100]
    try:
        a = sums_ask(h.store, name, s['name'])
    except ValueError as e:
        raise ApiError(409, str(e))
    return {'message': 'asked - %s takes it up within a few seconds' % name, 'id': a['id'], 'node': name}''')])

# The CLI: who asked on the pages, and a line when the replication goes again.
sub('95_cli.py', [('''def cli_who():
    """Who did it, for the events: the command line - and, run through sudo (the console of a
    normal user, 1.0.240), whose sudo it was."""
    by = os.environ.get('SUDO_USER') or \'\'''', '''def cli_who():
    """Who did it, for the events: the command line - and, run through sudo (the console of a
    normal user, 1.0.240), whose sudo it was."""
    # Run by the root helper for the pages (1.0.371): who asked there.
    asked = os.environ.get('OTP_ASKED_BY') or ''
    if os.geteuid() == 0 and asked and re.match(r'^[\\w .@()\\-]{1,140}$', asked):
        return asked
    by = os.environ.get('SUDO_USER') or \'\''''),
    ('''        for _ in range(30):
            st = ha_repl_state(store)
            if st.get('incoming') and all(x.get('running') for x in st['incoming']) and \\
                    st.get('outgoing') and all(x.get('active') for x in st['outgoing']):
                break
            time.sleep(2)''', '''        back = False
        for _ in range(30):
            st = ha_repl_state(store)
            if st.get('incoming') and all(x.get('running') for x in st['incoming']) and \\
                    st.get('outgoing') and all(x.get('active') for x in st['outgoing']):
                back = True
                break
            time.sleep(2)
        print(pal.dim('  the replication goes both ways again' if back else
                      '  the replication is not back yet - it catches up by itself'))''')])
print('server 371 ok')
