"""1.0.377: the database server tuned for its machine on every node, from the page of either.

Each node works out what it would change for its own machine and says so in its health row;
"Put it in on both nodes" asks them one after another - the node not holding the VIP address
first. Each node's root helper does it as root, without an administrator's password: otp
--pg-tune apply --yes puts the settings in as the postgres account and, where some take only at
a start, takes the node out of service, waits for the VIP address to move to the other node,
restarts PostgreSQL, waits for the replication and puts the node back in service."""
import os
import sys

PARTS = os.environ.get('PARTS', '/home/claude/build/parts')


def sub(f, pairs):
    p = os.path.join(PARTS, f)
    s = open(p).read()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (f, n, a[:90])
        s = s.replace(a, b)
    open(p, 'w').write(s)


HOST = r'''
# ---- the database server tuned for its machine on every node (1.0.377) ---------------------------
# As the data checksums: asked of a node in a row of the asking node's ('host:tune:want:NODE@@ASKER'),
# answered in the node's own ('host:tune:node:NODE'); the work is otp --pg-tune apply --yes, run as
# root by that node's root helper. "Both nodes": the ask carries the nodes still to do ('then'), and
# the node that is done asks the next itself once it is back in service - the page may be closed.
TUNE_ASK_S = 600
TUNE_MAX_S = 3600                  # a job never runs longer
TUNE_CHAIN_S = 20                  # back in service this long before the next node is asked
TUNE_OLD_S = 900                   # a node's plan older than this is not trusted
TUNE_MARKS = ('set', 'maint', 'vip', 'restarted', 'repl', 'back')
TUNE_JOB = {'busy': False}
TUNE_PUB = {'at': -1e12, 'v': None}


def tune_row(store, name):
    return _meta_json(store, 'host:tune:node:' + name) or {}


def tune_put(store, row, **kw):
    row.update(kw, at=time.time())
    store.set_meta('host:tune:node:' + node_name(), json.dumps(row))
    return row


def tune_asks(store, name):
    """The asks for `name` not taken by it yet, fresh."""
    row = tune_row(store, name)
    out = []
    for r in node_key_rows(store, 'host:tune:want', name):
        a = json_obj(r['v'])
        if isinstance(a, dict) and a.get('id') and a['id'] not in (row.get('asked') or []) and \
                time.time() - fnum(a.get('at')) < TUNE_ASK_S:
            out.append(a)
    return out


def tune_busy(store):
    """The node being tuned now, or asked to be, or ''."""
    for n in host_nodes(store):
        r = tune_row(store, n)
        if r.get('state') == 'running' and time.time() - fnum(r.get('began') or r.get('at')) < TUNE_MAX_S:
            return n
        if tune_asks(store, n):
            return n
    return ''


def tune_local_why(store):
    """Why this node's PostgreSQL cannot be tuned by its root helper, or ''."""
    if store.db.engine != 'postgres':
        return 'the database is %s - this is PostgreSQL\'s' % store.db.engine
    if db_agent_here():
        return 'PostgreSQL of %s is on a database server of its own - tune it with an ' \
               'administrator\'s password (This node only)' % node_name()
    host = str(CONFIG.get('db_host') or '').lower()
    if host not in ('', 'localhost', '127.0.0.1', '::1', socket.gethostname().lower()):
        return 'PostgreSQL of %s runs on another machine (%s) - tune it with an ' \
               'administrator\'s password (This node only)' % (node_name(), host)
    return ''


def tune_publish(store, most=120):
    """What this node would change for its own machine (1.0.377), for the page of the other node
    too (its health row carries it): worked out at most every two minutes."""
    if store.db.engine != 'postgres':
        return None
    now = time.time()
    if TUNE_PUB['v'] is not None and now - TUNE_PUB['at'] < most:
        return TUNE_PUB['v']
    out = {'at': now, 'version': __version__, 'why_not_here': tune_local_why(store)}
    if not out['why_not_here'] and not WEB_DIR.is_dir():
        out['why_not_here'] = 'the root helper of %s is not set up (otp-web.path)' % node_name()
    try:
        plan = tune_plan_for(store, {}, probe=False)
        m = plan.get('machine') or {}
        out.update(ram=m.get('ram'), avail=m.get('avail'), cpus=m.get('cpus'), disk=m.get('disk'),
                   pg=str(plan.get('version') or ''), size=int(plan.get('size') or 0),
                   need_facts=bool(plan.get('need_facts')),
                   rows=[{k: r.get(k) for k in ('name', 'now', 'want', 'why', 'restart', 'takes',
                                                'change', 'pending', 'waiting')}
                         for r in plan.get('rows') or []])
        out['pending'] = tune_pending(store.db)
    except Exception as e:                              # noqa: BLE001
        out['error'] = str(e).split('\n')[0][:200]
    TUNE_PUB.update(at=now, v=out)
    return out


def tune_plan_of(store, name):
    """A node's plan: this one's worked out here, another's from its health row."""
    if name == node_name():
        return tune_publish(store, most=10) or {}
    return odict((_meta_json(store, 'host:health:' + name) or {}).get('pg_tune'))


def tune_needs(p):
    """(the changes, whether a restart is needed) of a node's plan."""
    ch = [r for r in (p or {}).get('rows') or [] if r.get('change')]
    return ch, bool((p or {}).get('pending')) or any(r.get('restart') for r in ch)


def tune_vip_node(store):
    """The node holding the VIP address now, or ''."""
    try:
        if not vip_conf(store).get('on'):
            return ''
        for n in ha_nodes(store):
            w = web_state(store) if n.get('me') else odict(n.get('web'))
            if w.get('vip_here'):
                return n['name']
    except Exception:                                   # noqa: BLE001
        pass
    return ''


def tune_why_not(store, name, p=None):
    """Why `name` cannot be tuned from the pages now, or ''."""
    if store.db.engine != 'postgres':
        return 'the database is %s - this is PostgreSQL\'s' % store.db.engine
    nodes = host_nodes(store)
    if name not in nodes:
        return 'there is no node called %s' % name
    p = tune_plan_of(store, name) if p is None else p
    if not p:
        return '%s has not said yet what it would change - it does within a few minutes of ' \
               '1.0.377 there' % name
    if name != node_name():
        try:
            sk = clock_skew_of(store, name) or 0.0
        except Exception:                               # noqa: BLE001
            sk = 0.0
        if time.time() - (fnum(p.get('at')) - sk) > TUNE_OLD_S:
            return '%s has not said what it would change for a while - is it running?' % name
    if p.get('why_not_here'):
        return p['why_not_here']
    if p.get('need_facts'):
        return 'what the machine of %s has could not be read' % name
    if p.get('error'):
        return '%s could not work it out: %s' % (name, p['error'])
    ch, restart = tune_needs(p)
    if not ch and not p.get('pending'):
        return 'nothing to change on %s' % name
    busy = tune_busy(store)
    if busy:
        return 'the database server of %s is being tuned - one node at a time' % busy
    other = cluster_busy(store, skip=('tune',))
    if other:
        return '%s - wait for it to end' % other
    if len(nodes) > 1:
        alive = host_alive(store)
        if not alive.get(name):
            return '%s is not heard from' % name
        if restart:
            answering = [n for n in nodes if n != name and alive.get(n) and
                         not (maintenance_row(store, n) or {}).get('on') and
                         (n == node_name() or not node_stepped_aside(store, n))]
            if not answering:
                return 'no other node is in service to answer RADIUS while PostgreSQL of %s ' \
                       'restarts' % name
            if CONFIG.get('ha_mode') == 'replicated':
                try:
                    rep = ha_repl_state(store)
                except Exception:                       # noqa: BLE001
                    rep = {}
                if rep.get('broken'):
                    return 'the replication between the nodes is broken - rebuild first'
                if not rep.get('healthy'):
                    return 'the replication between the nodes does not go both ways now'
    return ''


def tune_order(store):
    """The nodes to tune, in the order they are done: the one holding the VIP address last (it
    moves once, to a node done already), then the node of this page last of the rest."""
    vip = tune_vip_node(store)
    want = []
    for n in host_nodes(store):
        ch, _ = tune_needs(tune_plan_of(store, n))
        if ch or (tune_plan_of(store, n) or {}).get('pending'):
            want.append(n)
    return sorted(want, key=lambda n: (n == vip, n == node_name()))


def tune_ask(store, name, by, then=(), chained='', origin=''):
    """origin: the node whose page asked first (a chained ask keeps it, not the node chaining)."""
    why = tune_why_not(store, name)
    if why:
        raise ValueError(why)
    a = {'id': secrets.token_hex(6), 'by': str(by)[:100], 'at': time.time(),
         'from': str(origin or node_name())[:100],
         'then': [x for x in then if x != name][:4]}
    store.set_meta(node_key('host:tune:want', name), json.dumps(a))
    store.add_event('settings', '%s asked for the database server of %s to be tuned for its '
                                'machine%s%s' % (
                                    by, name, ' (after %s)' % chained if chained else
                                    ('' if name == node_name() else ' (from %s)' % node_name()),
                                    ', then %s' % ', '.join(a['then']) if a['then'] else ''),
                    'warn', who=by)
    return a


def tune_ask_both(store, by):
    order = tune_order(store)
    if not order:
        raise ValueError('nothing to change on any node')
    return tune_ask(store, order[0], by, then=order[1:]), order


def _tune_read():
    try:
        got = json.loads((WEB_DIR / 'pgtune.json').read_text())
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def tune_tick(daemon):
    """Every few seconds: an ask for this node taken up, the work the helper does followed, and
    the next node asked once this one is back."""
    store = daemon.store
    if TUNE_JOB['busy'] or store.db.engine != 'postgres':
        return
    me = node_name()
    row = tune_row(store, me)
    if row.get('state') == 'running':
        got = _tune_read()
        began = fnum(row.get('began'))
        if began and (began < boot_time() or time.time() - began > TUNE_MAX_S):
            tune_put(store, row, state='failed', ended=time.time(), chained=True,
                     said='the work on %s ended without a word (the machine restarted, or it was '
                          'stopped) - %s may still be in maintenance: otp --pg-tune, then '
                          'otp --maintenance off' % (me, me))
            store.add_event('settings', 'the tuning of the database server of %s: the work ended '
                                        'without a word (restarted or stopped)' % me, 'bad')
            return
        if got.get('id') != row.get('job'):
            if time.time() - began > 900:
                tune_put(store, row, state='failed', ended=time.time(), chained=True,
                         said='the root helper of %s said nothing about it - is otp-web.path '
                              'running?' % me)
            return
        marks = [m for m in TUNE_MARKS if m in (got.get('marks') or [])]
        upd = {'marks': marks, 'lines': [str(x)[:300] for x in (got.get('lines') or [])][-60:],
               'restart': got.get('restart')}
        if got.get('state') in ('done', 'failed'):
            TUNE_PUB['at'] = -1e12
            ALERT_WORK['at'] = -1e12                    # its health row says it now
            tune_put(store, row, state=got['state'], ended=fnum(got.get('ended')) or time.time(),
                     said=str(got.get('said') or '')[:400], **upd)
        elif upd['marks'] != row.get('marks') or time.time() - fnum(row.get('at')) > 3:
            tune_put(store, row, **upd)
        return
    if row.get('state') == 'done' and row.get('then') and not row.get('chained') and \
            time.time() - fnum(row.get('ended')) >= TUNE_CHAIN_S:
        nxt, rest = row['then'][0], row['then'][1:]
        said = ''
        try:
            tune_ask(store, nxt, row.get('who') or 'otp', then=rest, chained=me,
                     origin=row.get('from') or '')
        except ValueError as e:
            said = str(e)
            store.add_event('settings', 'the database server of %s was not tuned after %s: %s'
                            % (nxt, me, said), 'bad')
        except Exception as e:                          # noqa: BLE001
            said = str(e).split('\n')[0][:200]
        tune_put(store, row, chained=True, chain_said=said[:300])
        return
    for a in tune_asks(store, me):
        TUNE_JOB['busy'] = True
        threading.Thread(target=_tune_go, args=(daemon, a), name='otp-tune', daemon=True).start()
        return


def _tune_go(daemon, a):
    store = daemon.store
    me = node_name()
    try:
        row = tune_row(store, me)
        asked = (list(row.get('asked') or []) + [a['id']])[-20:]
        by = '%s (pages, on %s)' % (a.get('by') or '?', a.get('from') or me)
        base = {'id': a['id'], 'by': by, 'who': a.get('by'), 'from': a.get('from'), 'asked': asked,
                'then': [str(x)[:100] for x in (a.get('then') or [])][:4], 'chained': False,
                'chain_said': '', 'began': time.time(), 'marks': [], 'lines': [], 'said': '',
                'restart': None}
        try:
            got = root_ask('pgtune.ask', 'pgtune.ans', {'do': 'run', 'by': by}, 60)
            tune_put(store, dict(base, state='running', job=str(got.get('job') or '')))
        except (ValueError, OSError) as e:
            tune_put(store, dict(base, state='failed', ended=time.time(), chained=True,
                                 said=str(e)[:400]))
            store.add_event('settings', 'the database server of %s could not be tuned: %s'
                            % (me, e), 'bad')
    except Exception as e:                              # noqa: BLE001
        log('the tuning of the database server: %s' % e, 'warn')
    finally:
        TUNE_JOB['busy'] = False


def tune_jobs(store):
    """Each node's last tuning from the pages: its row, or 'asked' while an ask waits."""
    out = {}
    for n in host_nodes(store):
        r = tune_row(store, n)
        asks = tune_asks(store, n)
        if asks:
            a = asks[0]
            r = {'state': 'asked', 'at': fnum(a.get('at')) or time.time(), 'by': a.get('by'),
                 'from': a.get('from'), 'then': a.get('then') or []}
        if r and time.time() - fnum(r.get('ended') or r.get('at')) < 86400:
            out[n] = {k: r.get(k) for k in ('state', 'by', 'from', 'began', 'ended', 'marks', 'lines',
                                            'said', 'restart', 'then', 'chained', 'chain_said', 'at')}
    return out


def tune_view(store):
    """Every node's plan and state, for the pages."""
    me = node_name()
    alive = host_alive(store)
    vip = tune_vip_node(store)
    nodes = []
    for n in host_nodes(store):
        p = tune_plan_of(store, n)
        ch, restart = tune_needs(p)
        nodes.append({'name': n, 'me': n == me, 'alive': bool(alive.get(n)),
                      'maint': bool((maintenance_row(store, n) or {}).get('on')),
                      'vip': n == vip, 'plan': p or None, 'unknown': not p,
                      'changes': len(ch), 'restart': restart,
                      'why_not': tune_why_not(store, n, p)})
    order = tune_order(store)
    both = ''
    if not order:
        both = 'nothing to change on any node'
    else:
        both = tune_why_not(store, order[0])
    return {'engine': store.db.engine, 'cluster': len(nodes) > 1, 'nodes': nodes,
            'jobs': tune_jobs(store), 'order': order, 'both_why_not': both, 'vip_node': vip,
            'busy': tune_busy(store)}

'''

sub('87h_host.py', [
    ('''# -- the updates -----------------------------------------------------------------------
OSUP_STATES = ''', HOST.lstrip('\n') + '''
# -- the updates -----------------------------------------------------------------------
OSUP_STATES = '''),
])

# what takes a node out of service anywhere: a tuning with its restart too
sub('87n_net.py', [
    ('''            if n:
                return 'the data checksums of %s are being switched on' % n
''', '''            if n:
                return 'the data checksums of %s are being switched on' % n
        # The database server of a node tuned (1.0.377): its PostgreSQL may restart.
        if 'tune' not in skip:
            n = tune_busy(store)
            if n:
                return 'the database server of %s is being tuned' % n
'''),
])

# each node's plan in its health row
sub('88z_alerts.py', [
    ('''    cs = said(lambda: pg_checksums_state(daemon.store))
    if cs:
        row['pg_checksums'] = cs
''', '''    cs = said(lambda: pg_checksums_state(daemon.store))
    if cs:
        row['pg_checksums'] = cs
    # What this node would change for its machine (1.0.377): the other node's page shows it.
    tp = said(lambda: tune_publish(daemon.store))
    if tp:
        row['pg_tune'] = tp
'''),
])

sub('80_daemon.py', [
    ('''                try:
                    sums_tick(self)             # the data checksums asked on the pages (1.0.371)
                except Exception as e:          # noqa: BLE001
                    log_sparing('sums-tick', 'the data checksums: %s' % e, 'warn', every=600)
''', '''                try:
                    sums_tick(self)             # the data checksums asked on the pages (1.0.371)
                except Exception as e:          # noqa: BLE001
                    log_sparing('sums-tick', 'the data checksums: %s' % e, 'warn', every=600)
                try:
                    tune_tick(self)             # the database server tuned on every node (1.0.377)
                except Exception as e:          # noqa: BLE001
                    log_sparing('tune-tick', 'the tuning of the database server: %s' % e, 'warn',
                                every=600)
'''),
])

API = r'''

@route('GET', '/api/dbtune')
def _db_tune(h):
    """Every node's tuning (1.0.377): what each would change for its machine, why not where not,
    and the last run."""
    h.me()
    if h.store.db.engine != 'postgres':
        return {'engine': h.store.db.engine, 'cluster': False, 'nodes': [], 'jobs': {}}
    return tune_view(h.store)


@route('POST', '/api/dbtune')
def _db_tune_do(h):
    s = h.me('fulladmin')
    b = h.body()
    if str(b.get('action') or '') != 'apply':
        raise ApiError(400, 'apply only')
    name = str(b.get('node') or node_name())[:100]
    try:
        if name == '*':
            a, order = tune_ask_both(h.store, s['name'])
            return {'message': 'asked - %s first, then %s' % (order[0], ', '.join(order[1:]))
                    if len(order) > 1 else 'asked - %s takes it up within a few seconds' % order[0],
                    'id': a['id'], 'order': order}
        a = tune_ask(h.store, name, s['name'])
    except ValueError as e:
        raise ApiError(409, str(e))
    return {'message': 'asked - %s takes it up within a few seconds' % name, 'id': a['id'],
            'order': [name]}
'''

sub('90_api.py', [
    ('''    return {'message': 'asked - %s takes it up within a few seconds' % name, 'id': a['id'], 'node': name}
''', '''    return {'message': 'asked - %s takes it up within a few seconds' % name, 'id': a['id'], 'node': name}
''' + API),
])

CLI = r'''

TUNE_VIP_S = 60
TUNE_DRAIN_S = 10


def tune_vip_away(store, pal):
    """The VIP address off this node before its PostgreSQL restarts (1.0.377): in maintenance its
    health says so and keepalived moves it - waited for. '' when it is away, else why not."""
    conf = vip_conf(store)
    addr = conf.get('address') if conf.get('on') else ''
    if not addr:
        print(pal.dim('  no VIP address in this cluster: %s answers RADIUS meanwhile'
                      % (', '.join(others_in_service(store)) or 'the other node')))
        return ''
    if not vip_here(addr):
        print(pal.ok_line('the VIP address %s is not on this node - the other node holds it' % addr))
        return ''
    wait = int(os.environ.get('OTP_TUNE_VIP_S') or TUNE_VIP_S)
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(1)
        if not vip_here(addr):
            print(pal.ok_line('the VIP address %s moved to the other node (%d s)'
                              % (addr, int(time.time() - t0))))
            return ''
    return 'the VIP address %s did not move to the other node in %d s' % (addr, wait)


def cli_pg_tune(args, pal):
    """The database server of this node tuned for its machine (1.0.377): said, or put in as root
    without an administrator's password - by ALTER SYSTEM as the postgres account. What takes
    only at a start: in a cluster this node out of service, the VIP address moved to the other
    node, PostgreSQL restarted, the replication waited for, back in service."""
    if os.geteuid() == 0:
        os.environ['OTP_STAY_ROOT'] = '1'
    load_config(saved=None)
    store = Storage(open_db())
    store.on_event = cli_event_spool
    if store.db.engine != 'postgres':
        raise SystemExit('otp: the database is %s - --pg-tune is PostgreSQL\'s (the pages tune '
                         'MariaDB)' % store.db.engine)
    plan = tune_plan_for(store, {}, probe=False)
    rows = plan.get('rows') or []
    ch = [r for r in rows if r.get('change')]
    pend = tune_pending(store.db)
    me = node_name()
    if args.pg_tune == 'status':
        print(pal.head('the database server of %s, for its machine' % me))
        m = plan.get('machine') or {}
        if m.get('ram'):
            print(pal.dim('  %s of memory, %s processor(s), %s' % (
                bytes_words(int(m['ram'])), m.get('cpus') or '?',
                'a disk that spins' if m.get('disk') == 'hdd' else 'SSD')))
        for r in rows:
            line = '%-34s %-10s -> %-10s %s' % (r['name'], r.get('now') or '-', r.get('want') or '-',
                                                 'at the next start' if r.get('restart') else 'at once')
            print((pal.warn_line if r.get('change') else pal.dim)(('  ' if not r.get('change') else '') + line))
        if pend:
            print(pal.warn_line('waiting for a restart: %s' % ', '.join(pend)))
        if ch or pend:
            print(pal.dim('  put in, as root: otp --pg-tune apply --yes'))
        else:
            print(pal.ok_line('nothing to change on %s: every setting is right for this machine' % me))
        return 0
    if os.geteuid() != 0:
        raise SystemExit('otp: --pg-tune apply is run as root: otp --pg-tune apply --yes')
    why = tune_local_why(store)
    if why:
        raise SystemExit('otp: %s' % why)
    if plan.get('need_facts'):
        raise SystemExit('otp: what this machine has could not be read - nothing was changed')
    if not ch and not pend:
        print(pal.ok_line('nothing to change on %s: every setting is right for this machine' % me))
        print(pal.dim('  no restart needed: every setting is in effect'))
        return 0
    restart = bool(pend) or any(r.get('restart') for r in ch)
    ha = CONFIG.get('ha_mode') == 'replicated' and len(host_nodes(store)) > 1
    others = others_in_service(store) if ha else []
    port = int(CONFIG.get('db_port') or 5432)
    if restart:
        if ha and not others:
            raise SystemExit('otp: the other node is not in service now - it answers RADIUS while '
                             'PostgreSQL here restarts. Nothing was changed.')
        if ha:
            st = ha_repl_state(store)
            if st.get('broken'):
                raise SystemExit('otp: the replication between the nodes is broken - rebuild first '
                                 '(otp --ha-status says how). Nothing was changed.')
        sb = next((r for r in ch if r['name'] == 'shared_buffers'), None)
        if sb:
            try:
                if str(pg_admin('SHOW huge_pages', port)).strip().lower() == 'on':
                    raise SystemExit('otp: huge_pages is on, and a start needs enough of them for '
                                     'the new shared_buffers - check vm.nr_hugepages. Nothing was '
                                     'changed.')
                want = int(pg_admin("SELECT pg_size_bytes('%s')" % sb['want'].replace("'", ''),
                                    port) or 0)
                running = int(pg_admin("SELECT setting::bigint * 8192 FROM pg_settings WHERE "
                                       "name = 'shared_buffers'", port) or 0)
            except ValueError:
                want = running = 0
            avail = int((tune_machine({}, {}) or {}).get('avail') or 0)
            if want and avail and want - running > avail - 512 * 1048576:
                raise SystemExit('otp: the machine has %d MB free now, too little for '
                                 'shared_buffers of %d MB - PostgreSQL might not start. Nothing '
                                 'was changed.' % (avail // 1048576, want // 1048576))
    if not args.yes:
        print(pal.head('the database server of %s tuned for its machine' % me))
        for r in ch:
            print(pal.dim('  %-34s %-10s -> %-10s %s' % (r['name'], r.get('now') or '-', r['want'],
                                                       'at the next start' if r.get('restart')
                                                       else 'at once')))
        if restart and ha:
            print(pal.dim('  then %s goes out of service, the VIP address moves to %s, PostgreSQL '
                          'here restarts and %s comes back once the replication goes both ways.'
                          % (me, ', '.join(others), me)))
        elif restart:
            print(pal.bad_line('a single server: RADIUS and the pages do not answer for the seconds '
                               'PostgreSQL restarts'))
        raise SystemExit('otp: again with --yes')
    who = cli_who()
    before = json_obj(store.get_meta('tune_before:' + me)) or {}
    done, failed = [], []
    for r in ch:
        try:
            pg_admin("ALTER SYSTEM SET %s = '%s'" % (r['name'], str(r['want']).replace("'", '')), port)
            before.setdefault(r['name'], r.get('now'))
            done.append(r['name'])
        except ValueError as e:
            failed.append('%s: %s' % (r['name'], str(e).split('\n')[0][:160]))
    if done:
        try:
            pg_admin('SELECT pg_reload_conf()', port)
        except ValueError as e:
            failed.append('pg_reload_conf: %s' % str(e).split('\n')[0][:160])
        store.set_meta('tune_before:' + me, json.dumps(before))
        store.set_meta('tune_last:' + me, json.dumps({
            'engine': 'postgres', 'where': store.db.where(), 'at': time.time(), 'by': who,
            'set': {r['name']: r['want'] for r in ch if r['name'] in done}, 'undone': 0}))
        store.add_event('settings', 'the database server of %s was tuned for its machine by %s: %s'
                        % (me, who, ', '.join('%s %s -> %s' % (r['name'], r.get('now'), r['want'])
                                              for r in ch if r['name'] in done)), 'warn', who=who)
        print(pal.ok_line('the settings put in on %s: %s' % (me, ', '.join(done))))
    elif pend:
        print(pal.ok_line('the settings put in on %s earlier, waiting for its restart: %s'
                          % (me, ', '.join(pend))))
    for f in failed:
        print(pal.bad_line('refused: %s' % f))
    if failed and not done:
        store.add_event('settings', 'the database server of %s could not be tuned: %s'
                        % (me, '; '.join(failed)), 'bad', who=who)
        return 1
    pend = tune_pending(store.db)
    if not pend:
        print(pal.ok_line('no restart needed: every setting is in effect'))
        return 1 if failed else 0
    was_maint = bool((maintenance_row(store) or {}).get('on'))
    if ha:
        if not was_maint:
            maintenance_set(store, True, 'the database server is tuned - PostgreSQL restarts', by=who)
            print(pal.ok_line('%s: in maintenance' % me))
        away = tune_vip_away(store, pal)
        if away:
            if not was_maint:
                maintenance_set(store, False, by=who)
            store.add_event('settings', 'PostgreSQL of %s was not restarted for its tuning: %s'
                            % (me, away), 'bad', who=who)
            print(pal.bad_line('%s - PostgreSQL was not restarted; %s is back in service and '
                               'the settings wait for its next start (%s)' % (away, me, ', '.join(pend))))
            return 1
        drain = int(os.environ.get('OTP_TUNE_DRAIN_S') or TUNE_DRAIN_S)
        print(pal.dim('  the requests under way are let end (%d s)' % drain))
        time.sleep(drain)
        store.set_meta('db_restart:' + me, json.dumps({'at': time.time(), 'by': who}))
    else:
        print(pal.dim('  a single server: RADIUS and the pages do not answer for these seconds'))
    try:
        store.db.close()
    except Exception:                                   # noqa: BLE001
        pass
    failed_r = None
    t0 = time.time()
    try:
        pg_restart_local(port)
        print(pal.dim('  PostgreSQL restarted (%d s)' % int(time.time() - t0)))
    except ValueError as e:
        failed_r = str(e)
    store = None
    for _ in range(30):
        try:
            store = Storage(open_db())
            store.on_event = cli_event_spool
            break
        except Exception as e:                          # noqa: BLE001
            failed_r = failed_r or 'the database does not answer after the restart: %s' % str(e)[:200]
            time.sleep(2)
    if store is None:
        print(pal.bad_line('PostgreSQL of %s did not come back: %s' % (me, failed_r)))
        if ha:
            print(pal.dim('  %s stays in maintenance - put right, then: otp --maintenance off' % me))
        return 1
    if ha:
        store.set_meta('db_restart:' + me, json.dumps({'at': time.time(), 'done': True}))
    left = tune_pending(store.db)
    if left and not failed_r:
        failed_r = 'still waiting for a start: %s' % ', '.join(left)
    if failed_r:
        store.add_event('settings', 'PostgreSQL of %s, restarted for its tuning: %s' % (me, failed_r),
                        'bad', who=who)
        print(pal.bad_line('PostgreSQL of %s: %s' % (me, failed_r)))
        if ha:
            print(pal.dim('  %s stays in maintenance - put right, then: otp --maintenance off' % me))
        return 1
    print(pal.ok_line('every setting is in effect'))
    if ha:
        back = False
        for _ in range(30):
            st = ha_repl_state(store)
            if st.get('incoming') and all(x.get('running') for x in st['incoming']) and \
                    st.get('outgoing') and all(x.get('active') for x in st['outgoing']):
                back = True
                break
            time.sleep(2)
        print(pal.dim('  the replication goes both ways again' if back else
                      '  the replication is not back yet - it catches up by itself'))
        if not was_maint:
            maintenance_set(store, False, by=who)
            print(pal.ok_line('%s: back in service' % me))
    store.add_event('settings', '%s restarted PostgreSQL of %s for its tuning: %s'
                    % (who, me, ', '.join(pend)), 'warn', who=who)
    return 1 if failed else 0
'''

sub('95_cli.py', [
    ('''

def cli_ha_standalone(args, pal):''', CLI + '''

def cli_ha_standalone(args, pal):'''),
    ('''    g.add_argument('--ha-compare', action='store_true', help='the rows of every table here and ''',
     '''    g.add_argument('--pg-tune', nargs='?', const='status', choices=('status', 'apply'),
                   help='the database server of this node tuned for its machine: status, or apply '
                        '(as root, --yes; where a setting takes only at a start PostgreSQL is '
                        'restarted - in a cluster with this node out of service and the VIP address '
                        'moved first)')
    g.add_argument('--ha-compare', action='store_true', help='the rows of every table here and '''),
    ('''    if args.pg_checksums:
        return cli_pg_checksums(args, pal)          # 1.0.370
''', '''    if args.pg_checksums:
        return cli_pg_checksums(args, pal)          # 1.0.370
    if getattr(args, 'pg_tune', None):
        return cli_pg_tune(args, pal)               # 1.0.377
'''),
])
print('server 377 ok')
