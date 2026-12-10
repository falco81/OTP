

# ---- something asked of every node, each answering for itself (1.0.169) ----------------
# A test that only a node itself can make - Proxy → Try it, a test line to
# isemon or to the syslog servers - asked once on the pages and made on every
# node: the ask is kept in the database ('ask:want:KIND'), each node's loop
# sees it within seconds and writes its own answer ('ask:got:KIND:NODE'), the
# page shows every node's as they come. The node the page is on answers at
# once. Each answer is made in a thread of its own.
NODE_ASK = {'do': {}, 'done': set(), 'daemon': [None]}
NODE_ASK_FRESH = 120


def node_ask_kind(kind):
    """Registers what a kind of ask does: fn(daemon, args) -> dict."""
    def put(fn):
        NODE_ASK['do'][kind] = fn
        return fn
    return put


def _node_ask_run(daemon, kind, want):
    key = '%s:%s' % (kind, want.get('id'))
    if key in NODE_ASK['done'] or kind not in NODE_ASK['do']:
        return
    if len(NODE_ASK['done']) > 2000:
        # Kept to a size (1.0.209): one per test pressed, for good. Only an ask
        # fresh within NODE_ASK_FRESH is offered again, and done again it only
        # writes this node's answer over itself.
        NODE_ASK['done'].clear()
    only = odict(want.get('args')).get('only')
    if only and only != node_name():
        NODE_ASK['done'].add(key)
        return
    NODE_ASK['done'].add(key)
    store = daemon.store

    def go():
        try:
            got = NODE_ASK['do'][kind](daemon, want.get('args') or {})
        except Exception as e:                          # noqa: BLE001
            got = {'ok': False, 'error': str(e)[:300]}
        got = dict(got or {}, id=want['id'], at=time.time(), node=node_name())
        store.set_meta('ask:got:%s:%s' % (kind, node_name()), json.dumps(got, default=str))
        node_ask_told(store, kind, want, got)
    threading.Thread(target=go, name='otp-ask-' + kind, daemon=True).start()


# The tests whose route writes nothing itself (1.0.357): each node's answer in the events, under who
# asked it - Proxy, the database's encryption, SNMP, the arbiter, the clocks were tried unseen.
NODE_ASK_TOLD = {'proxy': 'the proxy', 'dbtls_probe': 'encryption to the database server',
                 'split_arbiter': 'the arbiter of the split', 'clock_try': 'the reference clocks',
                 'snmp': 'SNMPv3'}


def node_ask_told(store, kind, want, got):
    """"X tested ... on NODE: it worked / it did not work: why" (1.0.357) - never raises."""
    what = NODE_ASK_TOLD.get(kind)
    if not what:
        return
    try:
        args = odict(want.get('args'))
        by = str(want.get('by') or args.get('by') or '')
        if kind == 'snmp':
            what = 'a test trap of SNMPv3' if args.get('what') == 'trap' else 'its own SNMPv3 agent'
        elif kind == 'proxy':
            what = 'the proxy with %s' % (got.get('url') or args.get('url') or 'its own address')
        elif kind == 'dbtls_probe' and args.get('mode'):
            what = 'encryption to the database server (%s)' % args.get('mode')
        why = got.get('error') or got.get('said') or next(
            (x.get('said') for x in got.get('steps') or [] if isinstance(x, dict) and x.get('ok') is False), '')
        said = 'it worked' if got.get('ok') else 'it did not work' + (
            ': %s' % scrub_secret(str(why))[:200] if why else '')
        store.add_event('settings', '%s tested %s on %s: %s' % (by or 'somebody', what, node_name(), said),
                        'info' if got.get('ok') else 'warn', who=by)
    except Exception as e:                              # noqa: BLE001
        log('the test of %s could not be written down: %s' % (kind, e), 'warn')


def node_ask(daemon, kind, args, by):
    want = {'id': secrets.token_hex(6), 'args': args or {}, 'at': time.time(), 'by': by}
    daemon.store.set_meta('ask:want:' + kind, json.dumps(want))
    # Asked from the command line (1.0.188), this node's daemon does it too, as
    # the other's: not in a process that ends when the command does.
    if getattr(daemon, 'serving', True):
        _node_ask_run(daemon, kind, want)
    nodes = [n for n, a in host_alive(daemon.store).items() if a] or [node_name()]
    nodes = sorted(set(nodes) | {node_name()})
    if (args or {}).get('only'):
        nodes = [args['only']]
    return {'id': want['id'], 'nodes': nodes}


def node_ask_tick(daemon):
    NODE_ASK['daemon'][0] = daemon
    for kind in list(NODE_ASK['do']):
        want = _meta_json(daemon.store, 'ask:want:' + kind) or {}
        if want.get('id') and time.time() - fnum(want.get('at')) < NODE_ASK_FRESH:
            _node_ask_run(daemon, kind, want)


def node_ask_results(store, kind, ident):
    out = {}
    for n in host_nodes(store):
        got = _meta_json(store, 'ask:got:%s:%s' % (kind, n)) or {}
        out[n] = got if got.get('id') == ident else None
    return out


@node_ask_kind('proxy')
def _ask_proxy(daemon, args):
    return proxy_try(args.get('url') or '')


@node_ask_kind('isemon')
def _ask_isemon(daemon, args):
    sh = getattr(daemon, 'shipper', None)
    if not sh:
        raise ValueError('nothing is sent from this process')
    if not CONFIG.get('isemon'):
        raise ValueError('sending to isemon is off')
    before = dict(sh.sent)
    who = str(args.get('as_user') or '')
    if re.match(r'^[A-Za-z0-9._@-]{1,64}\Z', who):
        # A sign-in isemon shows (1.0.178): totpcgi's own line, under a name
        # given, said to be a test - to the receivers only, not into the files.
        rid = 'otp-test-%s-%d' % (node_name(), int(time.time()))
        sh.put('totp.cgi', 'auth', '%s: user=%s, mode=PAM_SM_AUTH, host=127.0.0.1, rid=%s, '
               'message=a test from otp %s on %s, sent by %s - not a real sign-in'
               % ('Success' if args.get('ok', True) else 'Failure', who, rid, __version__,
                  node_name(), re.sub(r'[\r\n,]', ' ', str(args.get('by') or '?'))))
    else:
        sh.put('otp', 'daemon', 'a test from otp %s on %s, sent by %s - isemon reads nothing from '
               'this line' % (__version__, node_name(), args.get('by') or '?'))
    sh.flush(3)
    time.sleep(0.3)
    st = sh.state()
    went = [k for k, v in st.get('sent', {}).items() if v > before.get(k, 0)]
    return {'ok': bool(went) and not st.get('trouble'), 'went': went, 'state': st}


@node_ask_kind('siem')
def _ask_siem(daemon, args):
    si = getattr(daemon, 'siem', None)
    if not si:
        raise ValueError('nothing is sent from this process')
    got = si.test(args.get('by') or '?')
    return {'ok': all(v == 'sent' for v in got.values()), 'test': got, 'state': si.state()}


@node_ask_kind('dircheck')
def _ask_dircheck(daemon, args):
    ad = daemon.dirs.get(str(args.get('name') or '').lower())
    if not ad:
        raise ValueError('there is no directory called %s here' % args.get('name'))
    c = ad.check()
    ok = any(sv.get('ok') for sv in c.get('servers') or [])
    return {'ok': ok, 'check': c}
