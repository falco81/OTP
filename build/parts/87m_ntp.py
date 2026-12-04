# ---- the time: chrony on every node (1.0.120) ----------------------------------------
# Codes from the app are worked out from the clock: a node whose clock is off by
# more than half a period refuses codes that are right. Settings → Time shows
# each node's clock as chrony sees it (offset, stratum, its sources) and sets
# the time servers for the whole cluster: kept in meta 'ntp:conf', put in by
# each node's root helper when it changes ('ntp:applied:NODE'), and in a
# cluster each node also takes the other as one more source.
NTP_READ_S = 60
NTP_WORK = {'busy': False, 'read_at': 0.0, 'last': {}}
NTP_WORK_LOCK = threading.Lock()
NTP_DEFAULT = {'manage': False, 'servers': [], 'peers': True, 'allow': [],
               'makestep': [1.0, 3], 'minsources': 1, 'timezone': ''}


def root_ask(ask_name, answer_name, data, wait=60):
    ask_id = secrets.token_hex(8)
    data = dict(data, id=ask_id)
    tmp = WEB_DIR / ('.%s.%d.%d' % (ask_name, os.getpid(), threading.get_ident() % 100000))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(json.dumps(data))
    os.replace(str(tmp), str(WEB_DIR / ask_name))
    end = time.time() + wait
    while time.time() < end:
        try:
            got = json.loads((WEB_DIR / answer_name).read_text())
        except (OSError, ValueError):
            got = None
        if isinstance(got, dict) and got.get('id') == ask_id:
            if not got.get('ok'):
                raise ValueError(str(got.get('said') or 'the root helper said no'))
            data = got.get('data') or {}
            if not isinstance(data, dict):
                # An answer of another shape (1.0.250) - a helper of another version: taken as
                # done, it was kept as the node's state, and .get() raised at every tick after.
                raise ValueError('the root helper of this node answered %s with no object (%s) - is '
                                 'it of the same version as otp?' % (ask_name, type(data).__name__))
            return data
        time.sleep(0.4)
    # Busy is the likelier (1.0.342): it does one thing asked at a time, and SELinux's module or an
    # update takes minutes.
    raise ValueError('the root helper of this node did not answer in %d s - busy with something else '
                     'asked of it (SELinux\'s module, an update), or not running?  systemctl status '
                     'otp-web.path' % wait)


def ntp_conf(store):
    c = dict(NTP_DEFAULT)
    c.update(_meta_json(store, 'ntp:conf') or {})
    return c


def ntp_desired(store):
    c = ntp_conf(store)
    peers = []
    # The other otp node - not its database server in layout B (1.0.290).
    other = (ha_peer_node() if 'ha_peer_node' in globals() else CONFIG.get('ha_peer')) if CONFIG.get('ha_mode') else ''
    if not other and c.get('manage') and c.get('peers') and in_cluster(store):
        other = vip_peer_seen(store)            # a shared database's cluster (1.0.211)
    if c.get('manage') and c.get('peers') and other:
        try:
            peers = [str(ipaddress.ip_address(str(other)))]
        except ValueError:
            # A name (1.0.271), as ha_peer may be: its address - the nodes were said to take
            # each other's time, and chrony was never told the other one.
            peers = []
            for a in addresses_cached(str(other)):
                try:
                    peers = [str(ipaddress.ip_address(str(a).split('%')[0]))]
                    break
                except ValueError:
                    continue
    return {'manage': bool(c.get('manage')), 'servers': c.get('servers') or [],
            'peers': peers, 'allow': c.get('allow') or [],
            'makestep': c.get('makestep') or [1.0, 3], 'minsources': c.get('minsources') or 1,
            'timezone': c.get('timezone') or ''}


def ntp_checked(b):
    """The settings from the page, made whole - the root helper checks them
    again."""
    out = dict(NTP_DEFAULT)
    out['manage'] = bool(b.get('manage'))
    servers = []
    for x in (b.get('servers') or [])[:12]:
        if not isinstance(x, dict):
            continue
        host = str(x.get('host') or '').strip().lower().rstrip('.')
        if not host:
            continue
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            if not re.match(r'^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
                            r'(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$', host):
                raise ValueError('%r is not a host name or an address' % host)
        servers.append({'host': host, 'pool': bool(x.get('pool')),
                        'iburst': bool(x.get('iburst', True)), 'prefer': bool(x.get('prefer')),
                        'nts': bool(x.get('nts'))})
    if out['manage'] and not servers:
        raise ValueError('at least one time server - or let the machines keep their own')
    out['servers'] = servers
    out['peers'] = bool(b.get('peers', True))
    allow = []
    for a in re.split(r'[\s,;]+', b.get('allow') if isinstance(b.get('allow'), str)
                      else ' '.join(b.get('allow') or [])):
        if not a:
            continue
        try:
            allow.append(str(plain_net(a)))   # no scope id (1.0.287): root refused it
        except ValueError:
            raise ValueError('%r is not a network (192.0.2.0/24)' % a)
    out['allow'] = allow[:20]
    try:
        th = float(b.get('step_s', 1.0))
        lim = int(b.get('step_n', 3))
    except (TypeError, ValueError):
        raise ValueError('the step: seconds, and how many updates')
    if not (0.001 <= th <= 3600) or not (-1 <= lim <= 1000):
        raise ValueError('the step: 0.001 to 3600 s; -1 (always) to 1000 updates')
    out['makestep'] = [th, lim]
    try:
        out['minsources'] = max(1, min(10, int(b.get('minsources') or 1)))
    except (TypeError, ValueError):
        raise ValueError('how many sources have to agree is a number')
    tz = str(b.get('timezone') or '').strip()
    if tz and not re.match(r'^[A-Za-z0-9_+-]{1,40}(/[A-Za-z0-9_+-]{1,40}){0,3}\Z', tz):
        raise ValueError('%r is not a time zone' % tz)
    out['timezone'] = tz
    return out


def ntp_save(store, b, by):
    c = ntp_checked(b)
    c.update(at=time.time(), by=by)
    store.set_meta('ntp:conf', json.dumps(c))
    what = ('the servers %s%s' % (', '.join(x['host'] for x in c['servers']),
                                  '; the nodes take each other too' if c['peers'] and
                                  CONFIG.get('ha_mode') else '')) if c['manage'] \
        else 'each machine keeps its own servers'
    if c['timezone']:
        what += '; time zone %s' % c['timezone']
    store.add_event('settings', '%s set the time: %s' % (by, what), 'warn', who=by)
    return c


def ntp_publish(store, zones=False):
    data = root_ask('ntp.ask', 'ntp.json', {'do': 'read', 'zones': zones}, 30)
    now = {'at': time.time(), 'data': {k: v for k, v in data.items() if k != 'zones'}}
    store.set_meta('ntp:now:' + node_name(), json.dumps(now))
    NTP_WORK['read_at'] = time.time()
    NTP_WORK['last'] = now
    if zones and data.get('zones'):
        store.set_meta('ntp:zones', json.dumps(data['zones']))
    return now


def ntp_apply(store):
    want = ntp_desired(store)
    h = hashlib.sha256(json.dumps(want, sort_keys=True).encode()).hexdigest()[:24]
    row = {'hash': h, 'at': time.time()}
    try:
        got = root_ask('ntp.ask', 'ntp.json', dict(want, do='apply'), 300)
        row.update(ok=True, said='; '.join(got.get('said') or []) or 'as it was')
        log('the time: %s' % row['said'])
    except ValueError as e:
        row.update(ok=False, said=str(e)[:300])
        log_sparing('ntp-apply', 'the time servers could not be set: %s' % e, 'warn', every=900)
    store.set_meta('ntp:applied:' + node_name(), json.dumps(row))
    try:
        ntp_publish(store)
    except Exception:                                   # noqa: BLE001
        pass


def _ntp_thread(fn, *args):
    def go():
        try:
            fn(*args)
        except Exception as e:                          # noqa: BLE001
            log_sparing('ntp-thread', 'the time: %s' % e, 'warn', every=900)   # (1.0.207)
        finally:
            with NTP_WORK_LOCK:
                NTP_WORK['busy'] = False
    with NTP_WORK_LOCK:
        if NTP_WORK['busy']:
            return False
        NTP_WORK['busy'] = True
    threading.Thread(target=go, name='otp-ntp', daemon=True).start()
    return True


def ntp_sync(store):
    got = root_ask('ntp.ask', 'ntp.json', {'do': 'sync'}, 60)
    store.add_event('settings', '%s: the clock stepped to the time servers now (%s)' % (
        node_name(), '; '.join(got.get('said') or [])), 'warn')
    time.sleep(3)
    ntp_publish(store)


def ntp_tick(daemon):
    if HA_REBUILDING.is_set() or not WEB_DIR.is_dir():
        return
    store = daemon.store
    me = node_name()
    if NTP_WORK['busy']:
        return
    conf = _meta_json(store, 'ntp:conf')
    if conf:
        want = ntp_desired(store)
        h = hashlib.sha256(json.dumps(want, sort_keys=True).encode()).hexdigest()[:24]
        done = _meta_json(store, 'ntp:applied:' + me) or {}
        # Tried again when it failed (1.0.207), every ten minutes: written down under
        # the hash wanted, a failure was never tried again once the helper was back.
        if (done.get('hash') != h and time.time() - fnum(done.get('at')) > 30) or \
                (done.get('hash') == h and done.get('ok') is False and
                 time.time() - fnum(done.get('at')) > 600):
            _ntp_thread(ntp_apply, store)
            return
    # An ask is a value new since the last one seen (1.0.252), not a time of the node that asked
    # set against this node's clock: a clock 5 minutes ahead - the one to step - never took a
    # Set it now of the other node, and one behind read chrony again at every tick. At the
    # start only one asked in the last 5 minutes is done (as before).
    sync_raw = str(store.get_meta('ntp:sync:' + me) or '')
    if sync_raw != NTP_WORK.get('sync_raw', None):
        first = 'sync_raw' not in NTP_WORK
        NTP_WORK['sync_raw'] = sync_raw
        if sync_raw and (not first or abs(time.time() - fnum(sync_raw)) < 300):
            NTP_WORK['synced'] = fnum(sync_raw)
            _ntp_thread(ntp_sync, store)
            return
    read_raw = str(store.get_meta('ntp:read:' + me) or '')
    asked = read_raw != NTP_WORK.get('read_raw', None)
    if asked:
        first = 'read_raw' not in NTP_WORK
        NTP_WORK['read_raw'] = read_raw
        asked = bool(read_raw) and (not first or abs(time.time() - fnum(read_raw)) < 300)
    if time.time() - NTP_WORK['read_at'] > NTP_READ_S or asked:
        _ntp_thread(ntp_publish, store, asked or not store.get_meta('ntp:zones'))


def ntp_problem():
    """Words for the status when this node's clock is not to be trusted."""
    now = NTP_WORK.get('last') or {}
    d = now.get('data') or {}
    if not d or time.time() - fnum(now.get('at')) > 600:
        return ''
    t = d.get('tracking') or {}
    if d.get('chrony') and t:
        if t.get('leap') == 'Not synchronised' or not t.get('stratum'):
            return ('the clock is not synchronised to a time server (chrony) - codes from the '
                    'app are worked out from it: Settings → Time')
        if abs(fnum(t.get('offset'))) > 1.0:
            return ('the clock is %.1f s off the time servers - codes from the app are worked '
                    'out from it: Settings → Time' % abs(float(t['offset'])))
    elif d.get('ntpsynchronized') == 'no':
        return 'the clock is not synchronised (timedatectl): Settings → Time'
    return ''


def ntp_view(store):
    hb = {n['name']: n for n in ha_nodes(store)}
    names = [node_name()] + sorted(n for n in hb if n != node_name())
    nodes = []
    for n in names:
        nodes.append({'name': n, 'me': n == node_name(),
                      'alive': True if n == node_name() else bool((hb.get(n) or {}).get('alive')),
                      'now': _meta_json(store, 'ntp:now:' + n) or {},
                      'applied': _meta_json(store, 'ntp:applied:' + n) or {}})
    try:
        zones = json.loads(store.get_meta('ntp:zones') or '[]')
    except ValueError:
        zones = []
    conf = ntp_conf(store)
    want = ntp_desired(store)
    h = hashlib.sha256(json.dumps(want, sort_keys=True).encode()).hexdigest()[:24]
    return {'nodes': nodes, 'conf': conf, 'zones': zones, 'cluster': len(nodes) > 1,
            'hash': h if _meta_json(store, 'ntp:conf') else '', 'now': time.time()}
