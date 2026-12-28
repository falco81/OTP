# ---- the machine's network, its name, and switching it off (1.0.119) ------------------
# Settings → Network: each node's IPv4 address, gateway, DNS, host name and -
# switched on - IPv6, set from the pages of either node. Settings → Restart and
# power off: a reboot or a power-off of one node, the other or both.
#
# Who does what. The page asks through whichever node answers it (the web
# address, or a node's own address); what is asked is written into the
# database for the node it is about - 'net:want:NODE' or 'power:plan' - and
# that node's daemon does it, writing how far it got into a row only it
# writes ('net:job:NODE', 'power:node:NODE'). Replication brings both to the
# other node, so either node's pages show the progress, and a page whose node
# restarts goes on with the other - or waits for its own to come back.
#
# A new address in a cluster is done in this order, so nothing is cut off:
#   1. the other node is told the new address (ha_readdress): its pg_hba.conf,
#      its subscription and its ha_peer move to it - it waits for this node
#      there;
#   2. this node's ha_address, its own settings that name the old address or
#      name (RADIUS's address, the mail greeting, the isemon name), and its
#      self-made certificate are made again with the new ones;
#   3. maintenance: the VIP address goes to the other node;
#   4. NetworkManager, the host name and /etc/hosts, then a reboot;
#   5. back up: the new address checked, the link between the databases made
#      again for it (hatls), replication both ways, keepalived and nginx
#      rewritten from the database (web_tick) - then out of maintenance.
NET_ASK_NAME = 'net.ask'
NET_ANSWER_NAME = 'net.json'
NET_READ_S = 300                # how often each node says what its network is
NET_JOB_LIVE_S = 1800           # a job not moving for this long is over
NET_WORK = {'busy': False, 'read_at': 0.0}
NET_WORK_LOCK = threading.Lock()


def boot_time():
    """When this machine started (the kernel's btime) - a restart of the
    service is not a reboot."""
    fake = os.environ.get('OTP_BTIME_FILE')         # tests: a reboot without one
    if fake:
        try:
            return float(Path(fake).read_text().strip() or 0)
        except (OSError, ValueError):
            pass
    try:
        with open('/proc/stat') as f:
            for line in f:
                if line.startswith('btime '):
                    return float(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


NET_ROOT_LOCK = threading.Lock()


def net_root(data, wait=60):
    """One request to the root helper (otp_web.py) and its answer - one at a
    time (1.0.146): "Read it again" on the pages during a job wrote over the
    job's request, or took its answer, and the job waited for nothing."""
    with NET_ROOT_LOCK:
        ask_id = secrets.token_hex(8)
        data = dict(data, id=ask_id)
        tmp = WEB_DIR / ('.%s.%s' % (NET_ASK_NAME, secrets.token_hex(6)))
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(json.dumps(data))
        os.replace(str(tmp), str(WEB_DIR / NET_ASK_NAME))
        end = time.time() + wait
        while time.time() < end:
            try:
                got = json.loads((WEB_DIR / NET_ANSWER_NAME).read_text())
            except (OSError, ValueError):
                got = None
            if isinstance(got, dict) and got.get('id') == ask_id:
                if not got.get('ok'):
                    raise ValueError(str(got.get('said') or 'the root helper said no'))
                data = got.get('data') or {}
                if not isinstance(data, dict):      # kept as the node's network (1.0.250)
                    raise ValueError('the root helper of this node answered with no object (%s) - '
                                     'is it of the same version as otp?' % type(data).__name__)
                return data
            time.sleep(0.4)
    # Busy is the likelier (1.0.342): it does one thing asked at a time, and SELinux's module or an
    # update takes minutes.
    raise ValueError('the root helper of this node did not answer in %d s - busy with something else '
                     'asked of it (SELinux\'s module, an update), or not running?  systemctl status '
                     'otp-web.path' % wait)


def net_publish(store):
    """This node's network as root reads it, into the database for the pages
    of either node."""
    data = net_root({'do': 'read'}, 30)
    now = {'at': time.time(), 'data': data, 'boot': boot_time(),
           'radius_bind': str(CONFIG.get('radius_bind') or '0.0.0.0'),
           'ha_address': str(CONFIG.get('ha_address') or ''),
           'node_name_pinned': bool(str(FILE_CONFIG.get('node_name') or '').strip())}
    store.set_meta('net:now:' + node_name(), json.dumps(now))
    NET_WORK['read_at'] = time.time()
    return now


# ---- what is asked, checked ---------------------------------------------------------
def _net_list(v, most=4):
    if isinstance(v, str):
        v = re.split(r'[\s,;]+', v)
    return [str(x).strip() for x in (v or []) if str(x).strip()][:most]


def net_node_now(store, node):
    return _meta_json(store, 'net:now:' + node) or {}


def net_current_ip(now):
    """This node's IPv4 address as NetworkManager has it (or the one on its
    default route)."""
    d = now.get('data') or {}
    conf = d.get('conf') or {}
    for a in conf.get('ipv4_addresses') or []:
        return str(a)
    dev = d.get('dev')
    for a in odict(d.get('live')).get('addrs4') or []:
        if not dev or a.get('dev') == dev:
            return str(a.get('addr') or '')
    return ''


# A name as the root helper takes it (otp_web.py NAME_RE, 1.0.255): a search domain it refuses
# (a dot at its end) was only refused there - after this node's settings had been written.
NET_DOMAIN_RE = re.compile(r'^(?=.{1,253}\Z)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)'
                           r'(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\Z')


def _net_dns_ok(x):
    """A DNS server as root takes it: a plain address, no zone id (fe80::1%eth0)."""
    try:
        return plain_ip(x, 'address')
    except ValueError:
        return None


def net_check(store, node, want, rollback=False):
    """What the page asked for, made whole and checked against the node as it
    said it is; with the plan in words. Raises ValueError."""
    now = net_node_now(store, node)
    d = now.get('data') or {}
    if not d:
        raise ValueError('%s has not said what its network is yet - press Read it again and '
                         'wait a few seconds' % node)
    if not d.get('nm'):
        raise ValueError('NetworkManager (nmcli) is not on %s: its network is set by hand '
                         'there' % node)
    con = str(want.get('con') or d.get('con') or '')
    if not con or con not in [x.get('con') for x in d.get('devices') or []]:
        raise ValueError('which connection of %s? It has: %s' % (node, ', '.join(
            '%s (%s)' % (x.get('con'), x.get('dev')) for x in d.get('devices') or []
            if x.get('con')) or 'none'))
    v4 = want.get('ipv4') or {}
    try:
        a4 = ipaddress.ip_interface(str(v4.get('addr') or '').strip())
    except ValueError:
        raise ValueError('the IPv4 address is an address with its prefix: 192.0.2.10/24')
    if a4.version != 4 or '/' not in str(v4.get('addr')):
        raise ValueError('the IPv4 address is an address with its prefix: 192.0.2.10/24')
    if (a4.ip.is_loopback and not os.environ.get('OTP_NET_LOOPBACK_OK')) or \
            a4.ip.is_multicast or a4.ip.is_unspecified or \
            (a4.network.prefixlen < 31 and a4.ip in (a4.network.network_address,
                                                     a4.network.broadcast_address)):
        # /31 and /32 have no network or broadcast address of their own (1.0.209).
        raise ValueError('%s cannot be the address of a machine in %s' % (a4.ip, a4.network))
    gw = str(v4.get('gw') or '').strip()
    if gw:
        try:
            g = ipaddress.ip_address(gw)
        except ValueError:
            if not rollback:
                raise ValueError('the gateway is one IPv4 address')
            g = None
        # Going back takes the gateway NetworkManager had (1.0.262), as its DNS servers: one
        # outside the subnet (an on-link route) refused the going back, and the trial stayed.
        # One that is no gateway at all is left out, as root would not take it.
        bad = g is None or g.version != 4 or g == a4.ip
        if not rollback and (bad or g not in a4.network):
            raise ValueError('the gateway %s is not another address in %s' % (g, a4.network))
        if rollback and bad:
            gw = ''
    dns = _net_list(v4.get('dns'))
    if rollback:
        # Going back is never refused for what NetworkManager had (1.0.255): what root would
        # not take is left out - the network kept before is put back whole by root anyway.
        dns = [x for x in dns if _net_dns_ok(x) and _net_dns_ok(x).version == 4]
    for x in dns:
        d4 = _net_dns_ok(x)          # as root checks it (1.0.255): no zone id
        if d4 is None:
            raise ValueError('%r is not the address of a DNS server' % x)
        if d4.version != 4:
            # The IPv4 side's servers are IPv4 ones (1.0.209): root refused the
            # whole change for an IPv6 one put here.
            raise ValueError('%s is an IPv6 address - put it with the IPv6 DNS servers' % x)
    search = _net_list(v4.get('search'), 6)
    if rollback:
        search = [x for x in search if NET_DOMAIN_RE.match(x)]
    for x in search:
        if not NET_DOMAIN_RE.match(x):
            # Refused here, before anything is written (1.0.255) - root refused it only once
            # this node's settings named the new address.
            raise ValueError('%r is not a search domain: a DNS name such as example.cz, with no '
                             'dot at its end' % x)
    v6 = want.get('ipv6') or {}
    on6 = bool(v6.get('on'))
    mode6 = 'off'
    a6 = None
    g6 = ''
    if on6:
        mode6 = 'manual' if str(v6.get('mode') or 'manual') == 'manual' else 'auto'
        if mode6 == 'manual':
            try:
                a6 = ipaddress.ip_interface(str(v6.get('addr') or '').strip())
            except ValueError:
                raise ValueError('the IPv6 address is an address with its prefix: '
                                 '2001:db8::10/64')
            if a6.version != 6 or a6.ip.is_link_local or '/' not in str(v6.get('addr')):
                raise ValueError('the IPv6 address is a global one with its prefix: '
                                 '2001:db8::10/64')
        g6 = str(v6.get('gw') or '').strip()
        if g6:
            try:
                good6 = plain_ip(g6, 'address').version == 6    # no zone id, as root (1.0.255)
            except ValueError:
                good6 = False
            if not good6 and not rollback:
                raise ValueError('the IPv6 gateway is one IPv6 address')
            if not good6:
                g6 = ''     # going back: left out, as its DNS servers (1.0.262)
    dns6 = _net_list(v6.get('dns')) if on6 else []
    if rollback:
        dns6 = [x for x in dns6 if _net_dns_ok(x)]
    for x in dns6:
        if _net_dns_ok(x) is None:  # as root checks it (1.0.255): no zone id
            raise ValueError('%r is not the address of a DNS server' % x)
    host = str(want.get('hostname') or '').strip().rstrip('.').lower()
    # The name the node has now, kept as it is, may be a short one - and going
    # back after a trial asks for the old one again: refused, the new network
    # stayed (1.0.139). Still a name, one part or more.
    same = rollback or host == str(d.get('hostname') or '').strip().rstrip('.').lower()
    if not re.match(r'^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
                    r'(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)%s$' % ('*' if same else '+'), host):
        raise ValueError('the host name is the whole name: otp1.example.cz')
    if len(host) > 64 and not same:
        raise ValueError('the host name is the whole name, 64 characters at most')   # (1.0.326)
    old_ip = net_current_ip(now).split('/')[0]
    new_ip = str(a4.ip)
    many = in_cluster(store)                    # a shared database's cluster too (1.0.211)
    others = [n for n in ha_nodes(store) if n['name'] != node]
    for n in others:
        if str(n.get('address') or '') == new_ip:
            raise ValueError('%s is the address of %s' % (new_ip, n['name']))
    v = vip_conf(store)
    if v.get('on') and many:
        try:
            vnet = ipaddress.ip_interface(v.get('address'))
        except ValueError:
            vnet = None
        if vnet and vnet.ip == a4.ip:
            raise ValueError('%s is the VIP address of the cluster' % new_ip)
        # An IPv4 VIP against the IPv4 network (1.0.335): an IPv6 one is in no IPv4 network, and
        # every change of the network of every node was refused.
        if vnet and vnet.version == 4 and vnet.ip not in a4.network and not want.get('vip_elsewhere'):
            raise ValueError('the VIP address %s is not in %s: the node could not hold it. '
                             'Change the VIP address first (High availability), or tick that '
                             'it is meant to be so' % (vnet.ip, a4.network))
    if many and CONFIG.get('ha_mode') == 'replicated' and not rollback:
        why6 = net_ha6_lost(store, node, now, on6, mode6, a6)
        if why6:
            raise ValueError(why6)
    plan = []
    ip_changed = bool(old_ip) and old_ip != new_ip
    host_old = str(d.get('hostname') or '')
    conf = d.get('conf') or {}
    was6 = conf.get('ipv6_method') not in (None, '', 'disabled', 'ignore')
    if ip_changed and many and CONFIG.get('ha_mode') == 'replicated':
        plan.append('the other node is told %s: its pg_hba.conf, its subscription and its '
                    'ha_peer move to it' % new_ip)
    elif ip_changed and many:
        # One database for both (1.0.211): the other node reaches it - or is let into it -
        # at the old address, and nothing here moves that. Done by hand, and said so.
        # Never refused going back (1.0.255): the old network of a trial not kept stayed - the
        # node cut off - for a box nobody can tick there.
        if not want.get('shared_db_ok') and not rollback:
            raise ValueError('the nodes share one database: the other node reaches it (db_host) '
                             'or is let into it (pg_hba.conf) at %s - that is not moved from '
                             'here. Change it there by hand, then tick that it is done'
                             % old_ip)
        plan.append('the other node\'s db_host and pg_hba.conf at %s: changed by hand, as '
                    'ticked' % old_ip)
    if ip_changed:
        plan.append('this node\'s settings that name %s - and its own certificate, where it was '
                    'made here - are made again for %s' % (old_ip, new_ip))
    if host and host != host_old:
        plan.append('the host name %s → %s (the node keeps its name in otp: %s)'
                    % (host_old or '?', host, node))
    if on6 != was6:
        plan.append('IPv6 %s: RADIUS listens %s' % (
            'on' if on6 else 'off', 'on IPv4 and IPv6 (::)' if on6 else 'on IPv4 only'))
    if many:
        plan.append('maintenance on %s - the VIP address goes to the other node' % node)
    plan.append('NetworkManager (%s): %s via %s, DNS %s%s' % (
        con, a4, gw or 'no gateway', ', '.join(dns) or 'none',
        '' if not on6 else ', IPv6 %s' % (a6 if a6 else 'automatic')))
    plan.append('a reboot of %s; back up, it checks the new address%s and comes out of '
                'maintenance by itself' % (node, ', replication and the link between the '
                                           'databases' if many else ''))
    return {'con': con, 'dev': next((x.get('dev') for x in d.get('devices') or []
                                     if x.get('con') == con), ''),
            'ipv4': {'addr': str(a4), 'gw': gw, 'dns': dns, 'search': search},
            'ipv6': {'on': on6, 'mode': mode6, 'addr': str(a6) if a6 else '',
                     'gw': g6 if on6 else '', 'dns': dns6},
            'hostname': host, 'old_ip': old_ip, 'new_ip': new_ip, 'old_hostname': host_old,
            # The IPv6 addresses set by hand before (1.0.261): the node's own certificate named
            # the old one beside the new after a change of a dual-stack node.
            'old_ip6': [a.split('/')[0] for a in conf.get('ipv6_addresses') or []
                        if conf.get('ipv6_method') == 'manual'][:4],
            'ip_changed': ip_changed, 'was6': was6, 'plan': plan}


def net_job_active(job):
    return bool(job) and job.get('state') in ('asked', 'running', 'rebooting') and \
        time.time() - float(job.get('moved') or job.get('at') or 0) < NET_JOB_LIVE_S


def net_job_on_trial(job):
    """A new network waiting to be kept, or going back (1.0.255): not active for net_ask - its own
    going back is asked then - but a restart or power-off planned meanwhile went ahead, and a
    node powered off could not go back."""
    if not isinstance(job, dict) or job.get('state') not in ('trial', 'going back'):
        return False
    return time.time() < max(fnum(job.get('trial_until')),
                             fnum(job.get('moved') or job.get('at'))) + NET_JOB_LIVE_S


def _net_file_now():
    """config.json as it is on disk (1.0.320): write_file_settings leaves FILE_CONFIG as it was
    loaded, and a job that failed compared with that - db_host it had written stayed."""
    try:
        got = json.loads(Path(CONFIG_FILE).read_text(encoding='utf-8'))
        return got if isinstance(got, dict) else dict(FILE_CONFIG)
    except Exception:                                   # noqa: BLE001
        return dict(FILE_CONFIG)


def _net_file_differs(undo):
    now = _net_file_now()
    return {k: v for k, v in odict(undo.get('file')).items()
            if str(now.get(k) or '') != str(v or '')}


def cluster_busy(store, skip=()):
    """What takes a node out of service and is going on anywhere in the cluster
    now, or '' (1.0.211): a new network on one node, a restart, a system update
    or an upgrade of otp were each checked on their own node only - the page of
    the other node let a second one start, and both nodes were down at once."""
    try:
        if 'net' not in skip:
            for n in host_nodes(store):
                if net_job_active(_meta_json(store, 'net:job:' + n)):
                    return '%s is changing its network' % n
                # A network on trial too (1.0.320): an update drained the other node meanwhile,
                # the trial ran out and went back with a restart - both nodes down.
                if 'trial' not in skip and net_job_on_trial(_meta_json(store, 'net:job:' + n)):
                    return '%s has a new network on trial - keep it or put it back first' % n
        if 'osup' not in skip and (osup_plan(store) or {}).get('state') == 'running':
            return 'the system is being updated'
        if 'upgrade' not in skip and (upgrade_plan(store) or {}).get('state') == 'running':
            return 'otp is being upgraded'
        if 'power' not in skip and power_busy(store):
            return 'a restart or a power-off is under way'
        # The checksums of a node being switched on (1.0.371): its PostgreSQL stops a moment.
        if 'sums' not in skip:
            n = sums_busy(store)
            if n:
                return 'the data checksums of %s are being switched on' % n
        # The database server of a node tuned (1.0.377): its PostgreSQL may restart.
        if 'tune' not in skip:
            n = tune_busy(store)
            if n:
                return 'the database server of %s is being tuned' % n
    except Exception:                                   # noqa: BLE001
        return ''
    return ''


def net_ha6_lost(store, node, now, on6, mode6, a6):
    """Why an IPv6 change of `node` is refused, or '' (1.0.262): the nodes replicate over IPv6
    (its ha_address, or the address the other one reaches it by) and that address would go -
    the other node is told a new IPv4 address only, and was left on one gone."""
    if node == node_name():
        own = [CONFIG.get('ha_address')]
        unknown6 = not str(CONFIG.get('ha_address') or '').strip() and \
            ':' in _cert_name_key(CONFIG.get('ha_peer'))
    else:
        own = [(now or {}).get('ha_address'), CONFIG.get('ha_peer')]
        unknown6 = False
    six = [k for k in (_cert_name_key(r) for r in own if r) if ':' in k]
    if not six and not unknown6:
        return ''
    conf = odict(odict((now or {}).get('data')).get('conf'))
    had = [_cert_name_key(str(a).split('/')[0]) for a in conf.get('ipv6_addresses') or []] \
        if conf.get('ipv6_method') == 'manual' else []
    keep = _cert_name_key(str(a6.ip)) if (on6 and mode6 == 'manual' and a6 is not None) else ''
    lost = [k for k in six if not on6 or (k in had and k != keep)]
    if unknown6 and (not on6 or (had and keep not in had)):
        lost.append('IPv6')
    if lost:
        return ('the nodes replicate over IPv6 (%s): a change of that address is not told '
                'the other node from here. Change the addresses of the two nodes first '
                '(High availability - The addresses of the two nodes), or keep the IPv6 '
                'address' % lost[0])
    return ''


def net_ha_on_old(ha_address, old_ip):
    """Whether the nodes reach this one at the address changed (1.0.262): ha_address empty, the
    old address however written, or a host name that resolves to it."""
    ha = str(ha_address or '').strip()
    if not ha:
        return True
    old = _cert_name_key(old_ip)
    if _cert_name_key(ha) == old:
        return True
    try:
        ipaddress.ip_address(ha.strip('[]'))
        return False                    # another address
    except ValueError:
        pass
    try:
        return any(_cert_name_key(str(a).split('%')[0]) == old for a in addresses_cached(ha))
    except Exception:                                   # noqa: BLE001
        return False


def net_ask(store, node, want, by, rollback=False, maint=False, snap=''):
    """The page asks: written for the node, which does it. `rollback`: the
    old network asked back by the node itself - not put on trial again."""
    if net_job_active(_meta_json(store, 'net:job:' + node)):
        raise ValueError('%s is changing its network already' % node)
    # Going back is not stopped by a restart under way (1.0.255): it failed, and the network of
    # the trial not kept stayed for good.
    if not rollback and power_busy(store):
        raise ValueError('a restart or a power-off is under way')
    if not rollback:
        busy = cluster_busy(store, skip=('power', 'trial'))
        if busy:
            raise ValueError('%s - one thing at a time, so that a node always answers' % busy)
    if not rollback and in_cluster(store):
        why = net_others_held(store, node)
        if why:
            raise ValueError(why)
    checked = net_check(store, node, want, rollback=rollback)
    ask = {'id': secrets.token_hex(6), 'node': node, 'want': checked, 'by': by,
           'at': time.time(), 'from': node_name(), 'rollback': bool(rollback),
           'maint': bool(maint), 'snap': str(snap or '')}
    store.set_meta('net:want:' + node, json.dumps(ask))
    store.add_event('settings', '%s asked %s for a new network: %s' % (
        by, node, '; '.join(checked['plan'])), 'warn', who=by)
    return ask


def net_others_held(store, node):
    """Why a new network of `node` would leave nobody answering, or '' (1.0.262): another node
    heard from (a fresh heartbeat) but out of service - in maintenance, stepped aside by itself -
    or its own new network waiting to be kept (going back restarts it, as power_ask says). The
    node restarts, the other one comes back after it, and both were down at once. A node not
    heard from at all (dead, or this one made standalone with --ha-standalone) holds nothing:
    refused, its partner could never be given a new network again."""
    me = node_name()
    for n in ha_nodes(store):
        name = n['name']
        if name == node:
            continue
        if net_job_on_trial(_meta_json(store, 'net:job:' + name)):
            return 'the new network of %s waits to be kept - keep it or let it go back first' % name
        if not (n.get('alive') or name == me):
            continue
        if (maintenance_row(store, name) or {}).get('on') or node_stepped_aside(store, name):
            return ('%s does not answer now (in maintenance or stepped aside): a new network '
                    'restarts %s and both nodes would be down at once - bring %s back into '
                    'service first' % (name, node, name))
    return ''

def net_bind_after(rb, w):
    """radius_bind for the network asked for (1.0.262). Every address (0.0.0.0, ::) as before:
    '::' with IPv6 on, '0.0.0.0' with it off. A specific address only when it is one this change
    takes away: the old IPv4 address becomes the new one, an old IPv6 address set by hand the new
    IPv6 one (every address when there is none) - left, RADIUS listened on an address that was
    gone. Any other (a second network card, the VIP address with ip_nonlocal_bind, an automatic
    IPv6 address, a second IPv4 address root keeps) is left as it is."""
    rb = str(rb or '').strip() or '0.0.0.0'
    v6 = w.get('ipv6') or {}
    on6 = bool(v6.get('on'))
    new6 = str(v6.get('addr') or '').split('/')[0] if on6 else ''
    if rb == '0.0.0.0':
        return '::' if on6 else rb
    if rb == '::':
        return rb if on6 else '0.0.0.0'
    key = _cert_name_key(rb)
    if w.get('ip_changed') and w.get('old_ip') and key == _cert_name_key(w.get('old_ip')):
        return str(w.get('new_ip') or '0.0.0.0')
    if ':' in key and key in [_cert_name_key(a) for a in w.get('old_ip6') or []] and \
            key != _cert_name_key(new6):
        return new6 or ('::' if on6 else '0.0.0.0')
    return rb


# ---- the job, on the node it is about -------------------------------------------------
def _job_put(store, job, words=None, pct=None, ok=True, state=None):
    if words:
        job.setdefault('steps', []).append({'at': time.time(), 'what': str(words)[:400],
                                            'ok': bool(ok)})
        log('network: %s' % words, 'info' if ok else 'warn')
    if pct is not None:
        job['pct'] = int(pct)
    if state:
        job['state'] = state
    job['moved'] = time.time()
    store.set_meta('net:job:' + node_name(), json.dumps(job))


def _cert_name_key(n):
    """A name of a certificate as it is compared (1.0.261): an address in one form whatever way
    it is written - openssl says FD99:0:0:0:0:0:0:1 for fd99::1 - a name in lower case."""
    n = str(n or '').strip()
    try:
        return str(ipaddress.ip_address(n.strip('[]')))
    except ValueError:
        return n.lower()


def _cert_names_swap(names, swap):
    swap = {_cert_name_key(k): v for k, v in swap.items()}
    out, seen = [], set()
    for n in names:
        n = swap.get(_cert_name_key(n), n)
        if n and _cert_name_key(n) not in seen:
            out.append(n)
            seen.add(_cert_name_key(n))
    return out


def net_cert_again(store, w, by):
    """This node's own certificate, made here, made again with the new
    address and name where it named the old ones. One from an authority is
    said, not changed."""
    me = node_name()
    prof = tls_profile(store, me)
    if not prof or not prof.get('cert'):
        return ''
    info = prof.get('info') or {}
    try:
        info = cert_info(prof['cert'])
    except ValueError:
        pass
    names = list(info.get('san') or [])
    cn = info.get('cn') or ''
    swap = {}
    if w['ip_changed'] and w['old_ip']:
        swap[w['old_ip']] = w['new_ip']
    if w['hostname'] and w['old_hostname'] and w['hostname'] != w['old_hostname']:
        swap[w['old_hostname']] = w['hostname']
        # The short names only of full ones (1.0.320): otp1 to otp2.example.cz swapped otp1 for
        # otp2 over the full name just set - the certificate never named the full one.
        if '.' in w['old_hostname'] and w['old_hostname'].split('.')[0] not in swap:
            swap[w['old_hostname'].split('.')[0]] = w['hostname'].split('.')[0]
    # The IPv6 address set by hand changed too (1.0.261): the old one swapped for the new - left,
    # the certificate named an address the machine no longer has; IPv6 off, it goes.
    new6 = w['ipv6'].get('addr', '').split('/')[0] if w['ipv6'].get('on') else ''
    for o6 in w.get('old_ip6') or []:
        if _cert_name_key(o6) != _cert_name_key(new6) and (new6 or not w['ipv6'].get('on')):
            swap[o6] = new6
    have = set(_cert_name_key(x) for x in names + [cn])
    if not any(_cert_name_key(k) in have for k in swap):
        return ''
    if not info.get('self_signed'):
        return ('this node\'s certificate is from an authority and names %s - get one for %s'
                % (', '.join(k for k in swap if _cert_name_key(k) in have),
                   ', '.join(swap[k] or '(none)' for k in swap if _cert_name_key(k) in have)))
    kind = 'rsa2048'
    k = str(info.get('key') or '')
    if k.startswith('EC'):
        kind = 'ec'
    elif '4096' in k:
        kind = 'rsa4096'
    elif '3072' in k:
        kind = 'rsa3072'
    new_names = _cert_names_swap(names, swap)
    if new6 and _cert_name_key(new6) not in set(_cert_name_key(x) for x in new_names):
        new_names.append(new6)
    if w['hostname'] and _cert_name_key(w['hostname']) not in set(_cert_name_key(x) for x in new_names):
        new_names.append(w['hostname'])
    new_cn = {_cert_name_key(k): v for k, v in swap.items()}.get(_cert_name_key(cn), cn) or \
        w['hostname']
    key, crt = make_selfsigned(new_cn, [x for x in new_names if x != new_cn], 825, kind)
    got = cert_bundle(crt, key)
    prof.update(cert=got['cert'], chain=got['chain'], root=got['root'],
                key=seal_secret(got['key'], 'web:tls'), info=got['info'],
                chain_info=got['chain_info'], root_info=got['root_info'],
                verify=got['verify'], chain_state=got.get('chain_state'), how='self-signed, made here (the network changed)')
    tls_save(store, me, prof, by)
    return 'this node\'s own certificate made again for %s' % ', '.join(new_names[:6])


NET_UNDO_KEYS = ('radius_bind', 'mail_helo', 'isemon_hostname')
NET_UNDO_FILE_KEYS = ('db_host', 'ha_address')


def net_undo_now(store, snap=''):
    """This node's own settings and certificate as they are now."""
    return {'snap': snap, 'at': time.time(),
            'settings': {k: CONFIG.get(k) for k in NET_UNDO_KEYS},
            'file': {k: FILE_CONFIG.get(k) for k in NET_UNDO_FILE_KEYS if k in FILE_CONFIG},
            'tls': store.get_meta('web:tls:' + node_name()) or ''}


def net_undo_keep(store, snap):
    """This node's own settings and certificate as they are before a change on
    trial (1.0.139) - not in the job, which the pages read."""
    store.set_meta('net:undo:' + node_name(), json.dumps(net_undo_now(store, snap)))


def net_undo_put_back(daemon, undo, by):
    """A job stopped before the network changed (1.0.255): this node's settings, config.json
    and certificate it had written already put back as they were - left, RADIUS listened on an
    address that never came and db_host named it. Words of what was put back."""
    store = daemon.store
    me = node_name()
    said = []
    changes = {k: v for k, v in odict(undo.get('settings')).items()
               if str(CONFIG.get(k) or '') != str(v or '')}
    if changes:
        daemon.save_settings(changes, by=by, node=me)
        said.append(', '.join('%s = %s' % kv for kv in sorted(changes.items())))
    files = _net_file_differs(undo)
    if files:
        write_file_settings(files)
        CONFIG.update(files)
        said.append('config.json: ' + ', '.join('%s = %s' % kv for kv in sorted(files.items())))
    if undo.get('tls') is not None and (store.get_meta('web:tls:' + me) or '') != undo['tls']:
        if undo['tls']:
            store.set_meta('web:tls:' + me, undo['tls'])
        else:
            store.drop_meta('web:tls:' + me)
        said.append('the certificate')
    return said


def net_undo_get(store, snap):
    got = _meta_json(store, 'net:undo:' + node_name()) or {}
    return got if snap and got.get('snap') == snap else None


def net_job_undo_told(daemon, job, by):
    """A job stopped before the network changed, after the other node was told
    the new address (1.0.146): its pg_hba.conf, its subscription and its
    ha_peer - and this node's ha_address - moved back to the address the node
    still has. Left, the cluster pointed at an address that never came."""
    w = job.get('want') or {}
    if not job.get('told') or not w.get('ip_changed') or not w.get('old_ip'):
        return
    store = daemon.store
    try:
        got = ha_readdress(store, mine=w['old_ip'], by='%s (put back)' % by, daemon=daemon)
        _job_put(store, job, 'the other node told the address again: %s' % (
            got.get('message') or w['old_ip']), job.get('pct'), ok=not got.get('left'))
    except Exception as e:                              # noqa: BLE001
        _job_put(store, job, 'the other node could not be told the address again (%s): '
                 'Settings → High availability → The addresses of the two nodes' % e,
                 job.get('pct'), ok=False)
    job['told'] = False


# What root's net_checked() / net_apply() refuse before they touch anything (otp_web.py) - a
# refusal after, of nmcli or hostnamectl, may have changed the network.
NET_ROOT_REFUSED_FIRST = ('which connection?', 'the IPv4 address is', 'the gateway ',
                          'IPv6 is off', 'the IPv6 address is', 'the IPv6 gateway is',
                          'the host name is the whole', 'NetworkManager (nmcli) is not on',
                          'there is no connection')
NET_ROOT_REFUSED_FIRST_IN = (' is not the address of a DNS server', ' is not a domain')


def net_root_refused_first(said):
    said = str(said or '')
    return said.startswith(NET_ROOT_REFUSED_FIRST) or (
        said[:1] in ('"', "'") and any(said.endswith(w) for w in NET_ROOT_REFUSED_FIRST_IN))


def net_job_run(daemon, ask):
    store = daemon.store
    me = node_name()
    w = ask['want']
    by = '%s (network)' % (ask.get('by') or 'otp')
    job = {'id': ask['id'], 'node': me, 'state': 'running', 'at': time.time(), 'pct': 0,
           'by': ask.get('by'), 'want': w, 'steps': [], 'boot': boot_time()}
    many = in_cluster(store)                    # (1.0.211)
    # On trial (1.0.137): what the node has now kept, to go back to unless the
    # new one is kept in time.
    if net_trial_min() and not ask.get('rollback'):
        job['back'], job['back_why'] = net_back_want(net_node_now(store, me))
        job['trial_min'] = net_trial_min() if job['back'] else 0
        if job['trial_min']:
            # Going back puts back exactly what is here now (1.0.139): the root
            # helper keeps the network whole, this node its own settings and
            # certificate - not worked out again the other way round.
            job['snap'] = secrets.token_hex(8)
            net_undo_keep(store, job['snap'])
    job['rollback'] = bool(ask.get('rollback'))
    undo = net_undo_get(store, ask.get('snap')) if ask.get('rollback') else None
    # What this node has before anything is written (1.0.255): put back if the job stops before
    # the network changed. Kept here, not in 'net:undo' - a going back may need that one again.
    before = net_undo_now(store)
    # On this machine too (1.0.262): a restart of the service half way lost it, and the job
    # failed as stopped with this node's settings on an address it never had.
    net_before_keep(ask['id'], before)
    applied = False
    # Maintenance put on by the job it goes back from: taken off by this one.
    if ask.get('maint'):
        job['maint'] = True
    job['keep_old'] = bool(job.get('trial_min')) and CONFIG.get('ha_mode') == 'replicated'
    try:
        _job_put(store, job, 'started - %s' % '; '.join(w['plan'][:2]), 3)
        if job.get('trial_min'):
            _job_put(store, job, 'on trial: unless it is kept within %d min of coming back up, '
                     'the network it has now comes back by itself' % job['trial_min'], 4)
        elif job.get('back_why'):
            _job_put(store, job, job['back_why'], 4, ok=False)
        # 1. The node keeps its name, whatever the machine is called.
        if not str(FILE_CONFIG.get('node_name') or '').strip():
            write_file_settings({'node_name': me})
            CONFIG['node_name'] = me
            _job_put(store, job, 'the node\'s name %s kept in config.json, whatever the host '
                     'name' % me, 8)
        # 1b. The database on a server of its own (1.0.289): the new address let into it and
        # through its firewall by its agent before anything changes - and the other node told,
        # whose agent lets it in too. Without an agent nothing of it runs.
        if w.get('ip_changed') and w.get('new_ip') and db_agent_here():
            said = db_agent_node_moved(store, w.get('old_ip') or '', w['new_ip'])
            _job_put(store, job, 'the database server lets %s in (otp-db-agent): %s' % (
                w['new_ip'], '; '.join(said) or 'it did already'), 9)
        # 2. Out of the way first (1.0.262): the VIP address to the other node before it is told
        # the new address - told first, its keepalived looked for this node at an address it did
        # not have yet while this one still held the VIP address. Nothing told yet, a stop here
        # needs nothing told back.
        if many:
            held = '' if job.get('rollback') else net_others_held(store, me)
            if held:
                # Asked while the other node answered, out of service since (1.0.262): stopped
                # here, before anything of the network changed - put back as it was.
                raise ValueError(held)
            if not (maintenance_row(store) or {}).get('on'):
                maintenance_set(store, True, 'the network is being changed', by)
                job['maint'] = True
            _job_put(store, job, 'maintenance on - the VIP address goes to the other node', 10)
            v = vip_conf(store)
            end = time.time() + 30
            while v.get('on') and vip_here(v.get('address')) and time.time() < end:
                time.sleep(1)
        # 3. The other node told the new address.
        # Only where the nodes reach each other at the address changed (1.0.262): replication
        # over another address of this node (a second one, kept) stays where it is.
        ha_on_old = net_ha_on_old(CONFIG.get('ha_address'), w['old_ip'])
        if w['ip_changed'] and CONFIG.get('ha_mode') == 'replicated' and ha_on_old:
            _job_put(store, job, 'telling the other node %s' % w['new_ip'], 12)
            # From here the other node (and ha_address) may have the new one:
            # stopped before the network changed, they are told back (1.0.146).
            job['told'] = True
            asked_at = time.time()
            got = ha_readdress(store, mine=w['new_ip'], by=by, daemon=daemon,
                               keep_old=job.get('keep_old'))
            if got.get('left'):
                if not job.get('rollback'):
                    raise ValueError('; '.join(got['left']))
                # Going back from an address the other node cannot reach:
                # told once this node is back at its old one (1.0.137).
                job['tell_after'] = True
                _job_put(store, job, 'the other node is told once this node is back at %s'
                         % w['new_ip'], 25, ok=False)
            end = time.time() + (0 if job.get('tell_after') else 90)
            done = None
            while time.time() < end:
                a = _meta_json(store, 'readdress:ask') or {}
                # This job's request, not one answered before (1.0.146).
                if a.get('from') == me and a.get('done') and \
                        fnum(a.get('at')) >= asked_at - 1:
                    done = a
                    break
                time.sleep(2)
            if done and done.get('error'):
                raise ValueError('the other node: %s' % done['error'])
            if not job.get('tell_after'):
                _job_put(store, job, 'the other node expects %s now%s' % (
                    w['new_ip'], '' if done else ' (it had not said so yet - it does it by '
                    'itself)'), 25)
        elif w['ip_changed'] and CONFIG.get('ha_address') and ha_on_old and \
                CONFIG.get('ha_mode') != 'replicated':
            write_file_settings({'ha_address': w['new_ip']})
            CONFIG['ha_address'] = w['new_ip']
        # 4. This node's own settings that name the old address or name.
        changes = {}
        rb = str(CONFIG.get('radius_bind') or '0.0.0.0')
        if undo:
            # Back to the values it had, as they were.
            changes = {k: v for k, v in odict(undo.get('settings')).items()
                       if str(CONFIG.get(k) or '') != str(v or '')}
        else:
            nb = net_bind_after(rb, w)
            if nb != rb:
                changes['radius_bind'] = nb
        if not undo and w['hostname'] and w['old_hostname'] and \
                w['hostname'] != w['old_hostname']:
            for k in ('mail_helo', 'isemon_hostname'):
                if str(CONFIG.get(k) or '') in (w['old_hostname'], w['old_hostname'].split('.')[0]):
                    changes[k] = w['hostname']
        # RADIUS's address once root has taken the network (1.0.262): saved here, RADIUS listened
        # at once on an address the machine did not have yet.
        bind_later = changes.pop('radius_bind', None)
        job['bind_later'] = bind_later
        if changes:
            daemon.save_settings(changes, by=by, node=me)
            _job_put(store, job, 'this node\'s settings: %s' % ', '.join(
                '%s = %s' % kv for kv in sorted(changes.items())), 35)
        if undo:
            files = _net_file_differs(undo)
            if files:
                write_file_settings(files)
                CONFIG.update(files)
                _job_put(store, job, 'config.json as it was: %s' % ', '.join(
                    '%s = %s' % kv for kv in sorted(files.items())), 37)
        elif w['ip_changed'] and str(CONFIG.get('db_host') or '') == w['old_ip']:
            write_file_settings({'db_host': w['new_ip']})
            _job_put(store, job, 'db_host = %s' % w['new_ip'], 37)
        # 5. Its own certificate - going back, the one it had.
        if undo and undo.get('tls') is not None:
            if (store.get_meta('web:tls:' + me) or '') != undo['tls']:
                if undo['tls']:
                    store.set_meta('web:tls:' + me, undo['tls'])
                else:
                    store.drop_meta('web:tls:' + me)
                _job_put(store, job, 'this node\'s certificate as it was before', 45)
        else:
            try:
                said = net_cert_again(store, w, by)
                if said:
                    _job_put(store, job, said, 45, ok='authority' not in said)
            except ValueError as e:
                _job_put(store, job, 'this node\'s certificate could not be made again: %s' % e,
                         45, ok=False)
        # 6. The network, the name - and the reboot.
        job['down_at'] = time.time()
        job['wait_from'] = time.time()      # how long the restart is waited for (1.0.147)
        _job_put(store, job, 'NetworkManager, the host name and /etc/hosts', 70, state='rebooting')
        got = None
        if ask.get('rollback') and ask.get('snap'):
            try:
                got = net_root({'do': 'restore', 'snapshot': ask['snap'], 'reboot_in': 8}, 90)
            except ValueError as e:
                _job_put(store, job, 'what was kept could not be put back (%s) - the old '
                         'addresses are asked for instead' % e, 72, ok=False)
        if got is None:
            net_local_trial_set(job, ask)
            got = net_root({'do': 'apply', 'con': w['con'], 'ipv4': w['ipv4'],
                            'ipv6': {'mode': w['ipv6']['mode'] if w['ipv6']['on'] else 'off',
                                     'addr': w['ipv6']['addr'], 'gw': w['ipv6']['gw'],
                                     'dns': w['ipv6']['dns']},
                            'hostname': w['hostname'],
                            'old': [w['old_ip']] if w['old_ip'] else [],
                            'old_hostname': w['old_hostname'], 'reboot_in': 8,
                            'snapshot': job.get('snap') or '',
                            'rollback': bool(ask.get('rollback'))}, 90)
        applied = True
        if bind_later is not None and str(CONFIG.get('radius_bind') or '') != str(bind_later):
            try:
                daemon.save_settings({'radius_bind': bind_later}, by=by, node=me)
                job['bind_later'] = None
                _job_put(store, job, 'this node\'s settings: radius_bind = %s' % bind_later, 75)
            except Exception as e:                      # noqa: BLE001
                _job_put(store, job, 'radius_bind could not be set to %s: %s' % (bind_later, e),
                         75, ok=False)
        job['before'] = got.get('before') or {}
        job['down_at'] = time.time() + 8
        _job_put(store, job, '; '.join(got.get('said') or []) or 'set', 80)
        _job_put(store, job, 'restarting %s - back in a minute or two at %s' % (
            me, w['new_ip']), 85)
    except Exception as e:                              # noqa: BLE001
        job['error'] = str(e)[:400]
        if job.get('state') == 'rebooting' and 'did not answer' in str(e):
            # Root may still put it in and restart (1.0.146): waited for, and
            # checked after the restart as any other - not left failed.
            _job_put(store, job, 'root did not answer in time - it may still put the network '
                     'in and restart; waiting for that', job.get('pct'), ok=False)
            return
        net_job_undo_told(daemon, job, by)
        # Root refused the request itself (a search domain it does not take, 1.0.255): the
        # network was not changed - nor are this node's settings left naming the new address.
        unchanged = job.get('state') != 'rebooting' or (
            not applied and net_root_refused_first(str(e)))
        if unchanged:
            try:
                said = net_undo_put_back(daemon, before, by)
                if said:
                    _job_put(store, job, 'put back as it was: %s' % '; '.join(said),
                             job.get('pct'))
            except Exception as e2:                     # noqa: BLE001
                _job_put(store, job, 'this node\'s settings could not be put back as they '
                         'were: %s' % e2, job.get('pct'), ok=False)
        elif job.get('bind_later') is not None:
            # Root stopped half way (1.0.262): the network may have changed - RADIUS's address
            # goes with db_host and the certificate, as before it was saved with them.
            try:
                daemon.save_settings({'radius_bind': job['bind_later']}, by=by, node=me)
            except Exception:                           # noqa: BLE001
                pass
        if job.get('maint'):
            try:
                maintenance_set(store, False, '', by)
            except Exception:                           # noqa: BLE001
                pass
        _job_put(store, job, 'stopped: %s - nothing of the network was changed' % e
                 if unchanged else 'stopped: %s' % e, job.get('pct'),
                 ok=False, state='failed')
        net_before_drop()
        store.add_event('settings', 'the new network of %s was not put in: %s' % (me, e),
                        'bad', who=by)


def net_job_after(daemon, job):
    """Back up after the reboot: is it what was asked, and is the cluster
    whole again."""
    store = daemon.store
    me = node_name()
    w = job.get('want') or {}
    by = '%s (network)' % (job.get('by') or 'otp')
    # As the job judged it (1.0.262): a cluster of one shared database with ha_mode empty (set up
    # before 1.0.211) was put in maintenance by the job and never taken out of it here.
    many = in_cluster(store)
    _job_put(store, job, '%s is back up' % me, 88)
    if job.get('bind_later') is not None and \
            str(CONFIG.get('radius_bind') or '') != str(job['bind_later']):
        # Root did not answer in time before the restart: RADIUS's address set now.
        try:
            daemon.save_settings({'radius_bind': job['bind_later']}, by=by, node=me)
            _job_put(store, job, 'this node\'s settings: radius_bind = %s' % job['bind_later'], 88)
        except Exception as e:                          # noqa: BLE001
            _job_put(store, job, 'radius_bind could not be set: %s' % e, 88, ok=False)
        job['bind_later'] = None
    have = set(a for a in local_addresses() if not a.startswith('fe80'))
    if w.get('new_ip') and w['new_ip'] not in have:
        if job.get('trial_min') and job.get('back'):
            # Not even the address: back at once, not after the trial.
            _job_put(store, job, '%s came up without %s (it has %s)' % (
                me, w['new_ip'], ', '.join(sorted(have)) or 'none'), 90, ok=False)
            net_go_back(daemon, job, 'it came up without its new address')
            return
        _job_put(store, job, '%s came up without %s (it has %s) - look at its console; it stays '
                 'in maintenance' % (me, w['new_ip'], ', '.join(sorted(have)) or 'none'),
                 90, ok=False, state='failed')
        store.add_event('settings', '%s came up without its new address %s' % (me, w['new_ip']),
                        'bad', who=by)
        return
    words = ['%s is at %s' % (me, w.get('new_ip'))]
    if w.get('ipv6', {}).get('on'):
        six = [a for a in have if ':' in a]
        words.append('IPv6: %s' % (', '.join(six) or 'none yet'))
    if w.get('hostname') and socket.gethostname().split('.')[0] != w['hostname'].split('.')[0]:
        words.append('the host name is %s, not %s' % (socket.gethostname(), w['hostname']))
    _job_put(store, job, '; '.join(words), 90)
    try:
        net_publish(store)
    except Exception:                                   # noqa: BLE001
        pass
    if job.get('tell_after') and CONFIG.get('ha_mode') == 'replicated':
        d2, l2 = readdress_tell(str(CONFIG.get('ha_peer') or ''), w.get('new_ip') or '', by)
        _job_put(store, job, '; '.join(d2 + l2), 91, ok=not l2)
        if l2:
            # Not reached now: tried again until it is (1.0.262) - tried once, the other node
            # kept the trial's address for good and replication from this node stayed refused.
            net_tell_pending_set(store, job.get('id'), w.get('new_ip') or '', by)
            _job_put(store, job, 'the other node is told again by itself until it is reached', 91,
                     ok=False)
    if CONFIG.get('ha_mode') == 'replicated':
        hatls_check_soon()
        good = net_repl_wait(store, 240)
        _job_put(store, job, 'replication both ways: running' if good else
                 'replication is not running both ways yet - Settings → High availability '
                 'says why; the link between the databases puts itself right within minutes',
                 96, ok=good)
    if CONFIG.get('ha_mode') == 'replicated' and (hatls_want(store) or CONFIG.get('ha_tls')) \
            and not (hatls_want(store) or {}).get('off'):
        # The link between the databases encrypted and checked again for the
        # address the node has now (1.0.139) - both nodes' steps done, and this
        # node's certificate naming every address the other reaches it by.
        hatls_check_soon()
        end = time.time() + 300
        ok, said = False, ''
        while time.time() < end:
            ok, said = net_hatls_ok(store)
            if ok:
                break
            time.sleep(5)
        _job_put(store, job, 'the link between the databases: %s' % said, 97, ok=ok)
        if ok and not good:
            good = net_repl_wait(store, 120)
            _job_put(store, job, 'replication both ways: running' if good else
                     'replication is still not running both ways - Settings → High '
                     'availability says why', 97, ok=good)
    if many and vip_conf(store).get('on'):
        # keepalived set up for the new address (1.0.120): asked before the
        # restart it failed - the machine did not have the address yet - and a
        # failed request is asked again only when somebody says so.
        ok, said = net_vip_again(store)
        _job_put(store, job, 'the VIP address (keepalived) set up for %s: %s' % (
            w.get('new_ip') or me, said) if ok else 'the VIP address (keepalived) on this node: %s - '
            'Settings → High availability, Try again' % said, 97, ok=ok)
    if job.get('maint'):
        maintenance_set(store, False, '', by)
        _job_put(store, job, 'out of maintenance - the VIP address may come back', 98)
    net_before_drop()
    if job.get('trial_min') and job.get('back'):
        net_trial_start(store, job, by)
        return
    _job_put(store, job, 'done', 100, state='done')
    store.add_event('settings', 'the network of %s is changed: %s' % (
        me, '; '.join(words)), 'warn', who=by)


def net_repl_wait(store, secs):
    """Replication running both ways within `secs`."""
    end = time.time() + secs
    while True:
        rep = ha_repl_state(store)
        inc = rep.get('incoming') or []
        outg = rep.get('outgoing') or []
        if inc and all(r.get('enabled') and r.get('running') for r in inc) and \
                outg and all(r.get('active') for r in outg):
            return True
        if time.time() >= end:
            return False
        time.sleep(5)


def net_hatls_ok(store):
    """(ok, words): the link between the databases encrypted and checked, on
    this node and the other."""
    st = hatls_state(store)
    if st.get('step') != 'done':
        return False, 'this node is at the step %s%s' % (
            st.get('step') or 'none', (' (%s)' % st['error'][:200]) if st.get('error') else '')
    pn = hatls_peer_name(store)
    peer = hatls_state(store, pn) if pn else {}
    if pn and peer.get('step') != 'done':
        return False, '%s is at the step %s' % (pn, peer.get('step') or 'none')
    if CONFIG.get('ha_tls') != 'verify-full':
        return False, 'the link is not set to verify-full'
    try:
        _end, sans = hatls_own_cert(store)
    except Exception as e:                              # noqa: BLE001
        return False, str(e)[:200]
    named = set(str(v).lower() for _k, v in sans)
    lack = [n for n in hatls_needs(store) if n.lower() not in named]
    if lack:
        return False, 'this node\'s certificate does not name %s yet' % ', '.join(lack)
    return True, 'encrypted and checked (verify-full) both ways; this node\'s certificate ' \
                 'names %s' % ', '.join(hatls_needs(store))


def _net_thread(fn, *args):
    def go():
        try:
            fn(*args)
        except Exception as e:                          # noqa: BLE001
            log_sparing('net-thread', 'network: %s' % e, 'warn', every=900)    # (1.0.207)
        finally:
            with NET_WORK_LOCK:
                NET_WORK['busy'] = False
    with NET_WORK_LOCK:
        if NET_WORK['busy']:
            return False
        NET_WORK['busy'] = True
    threading.Thread(target=go, name='otp-net', daemon=True).start()
    return True


NET_REBOOT_GIVE_UP_S = 3600
# This node's settings, config.json's and certificate before a job (1.0.262): on this machine
# alone (0600, never on the pages - the certificate's row may hold its key, sealed), so that a
# job stopped by a restart of the service puts them back as one stopped by an error does.
NET_BEFORE_FILE = STATE_DIR / 'net-before.json'


def net_before_keep(job_id, before):
    try:
        write_replacing(NET_BEFORE_FILE, json.dumps({'id': job_id, 'before': before}), 0o600)
    except Exception as e:                              # noqa: BLE001
        log('network: what this node had before the change not kept on this machine: %s' % e,
            'warn')


def net_before_get(job_id):
    try:
        got = json.loads(NET_BEFORE_FILE.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(got, dict) and job_id and got.get('id') == job_id and \
            isinstance(got.get('before'), dict):
        return got['before']
    return None


def net_before_drop():
    try:
        NET_BEFORE_FILE.unlink()
    except OSError:
        pass


def net_job_put_back(daemon, job, by):
    """A job stopped before the network changed: this node's own settings put back as they were
    before it (1.0.262), from what was kept on this machine."""
    before = net_before_get(job.get('id'))
    if before is None:
        return
    try:
        said = net_undo_put_back(daemon, before, by)
        if said:
            _job_put(daemon.store, job, 'put back as it was: %s' % '; '.join(said),
                     job.get('pct'))
    except Exception as e:                              # noqa: BLE001
        _job_put(daemon.store, job, 'this node\'s settings could not be put back as they were: '
                 '%s' % e, job.get('pct'), ok=False)


def net_job_stalled(daemon, job, by):
    store = daemon.store
    net_job_undo_told(daemon, job, by)
    net_job_put_back(daemon, job, by)
    if job.get('maint'):
        try:
            maintenance_set(store, False, '', by)
        except Exception:                               # noqa: BLE001
            pass
    _job_put(store, job, 'it stopped half way (the service restarted?)%s' % (
        ' - out of maintenance' if job.get('maint') else ''), job.get('pct'),
        ok=False, state='failed')
    net_before_drop()


def net_job_give_up(daemon, job):
    """A restart waited for an hour that never came (1.0.147). Where the new
    address is on the machine all the same, it is checked as after a
    restart; where it is not, the other node gets this one's address back,
    maintenance ends and the job is failed."""
    w = job.get('want') or {}
    new_ip = str(w.get('new_ip') or '')
    if new_ip and new_ip in set(local_addresses()):
        net_job_after(daemon, job)
        return
    by = '%s (network)' % (job.get('by') or 'otp')
    store = daemon.store
    net_job_undo_told(daemon, job, by)
    net_job_put_back(daemon, job, by)
    if job.get('maint'):
        try:
            maintenance_set(store, False, '', by)
        except Exception:                               # noqa: BLE001
            pass
    net_before_drop()
    _job_put(store, job, 'the machine did not restart in an hour and the new address is not '
             'on it: the other node was given this one\'s address back%s' % (
                 ' and maintenance ended' if job.get('maint') else ''), job.get('pct'),
             ok=False, state='failed')
    store.add_event('settings', 'the new network of %s was not put in: no restart in an hour'
                    % node_name(), 'bad', who=by)


NET_LOCAL_TRIAL = STATE_DIR / 'net-trial.json'


def net_local_trial_set(job, ask):
    """Before the reboot of a change on trial (1.0.249): kept on this machine too, so that the
    old network comes back when the database cannot be reached after it - on another machine, it
    may be what the new network cut this node off from, and the job is kept there."""
    try:
        if ask.get('rollback') or not job.get('snap') or not int(job.get('trial_min') or 0):
            return
        write_replacing(NET_LOCAL_TRIAL, json.dumps({
            'id': job.get('id'), 'snap': job['snap'], 'set': time.time(),
            'trial_min': int(job.get('trial_min') or 0),
            'until': time.time() + NET_REBOOT_GIVE_UP_S + 60 * int(job.get('trial_min') or 0) + 300}),
            0o600)
    except Exception as e:                              # noqa: BLE001
        log('network: the change on trial not kept on this machine: %s' % e, 'warn')


def net_local_trial_tick(daemon):
    """The kept trial: done with once the database says the job is over; acted on when the
    database cannot be read and its time ran out."""
    try:
        t = json.loads(NET_LOCAL_TRIAL.read_text())
    except (OSError, ValueError):
        return
    if not isinstance(t, dict):         # of another shape: gone (1.0.250)
        try:
            NET_LOCAL_TRIAL.unlink()
        except OSError:
            pass
        return
    try:
        job = _meta_json(daemon.store, 'net:job:' + node_name()) or {}
        if job.get('id') != t.get('id') or job.get('state') not in ('trial', 'rebooting'):
            NET_LOCAL_TRIAL.unlink()
        return
    except Exception:                                   # noqa: BLE001
        pass                                            # the database not reached
    net_local_trial_lost()


def net_local_trial_lost():
    """The database cannot be read (the daemon's loop, or its start): a change on trial kept
    on this machine whose time ran out is put back by root - no database needed."""
    try:
        t = json.loads(NET_LOCAL_TRIAL.read_text())
    except (OSError, ValueError):
        return
    if not isinstance(t, dict):         # of another shape: gone (1.0.250)
        try:
            NET_LOCAL_TRIAL.unlink()
        except OSError:
            pass
        return
    until = fnum(t.get('until'))
    try:
        started = float(boot_time() or 0)
    except Exception:                                   # noqa: BLE001
        started = 0.0
    if t.get('set') and started > fnum(t.get('set')):
        # Started again since the change (1.0.287): the trial's minutes from that start.
        until = min(until, started + 60 * int(t.get('trial_min') or 0) + 300)
    if time.time() < until or time.time() - fnum(t.get('asked')) < 600:
        return
    log('network: the change on trial was not kept and the database cannot be reached - the '
        'network kept before it comes back', 'warn')
    try:
        t['asked'] = time.time()        # asked again in ten minutes if root did not do it
        write_replacing(NET_LOCAL_TRIAL, json.dumps(t), 0o600)
        net_root({'do': 'restore', 'snapshot': t.get('snap'), 'reboot_in': 8}, 90)
        NET_LOCAL_TRIAL.unlink()        # only once root put it back (1.0.249)
    except Exception as e:                              # noqa: BLE001
        log('network: the network kept before could not be put back: %s' % e, 'error')


NET_TELL = {'at': 0.0}


def net_tell_pending_set(store, job_id, mine, by):
    store.set_meta('readdress:tell:' + node_name(), json.dumps(
        {'id': job_id, 'mine': mine, 'by': by, 'at': time.time(), 'tries': 0}))


def net_tell_pending_try(store, row):
    me = node_name()
    d2, l2 = readdress_tell(str(CONFIG.get('ha_peer') or ''), row['mine'], row.get('by') or 'otp')
    if not l2:
        store.drop_meta('readdress:tell:' + me)
        log('network: the other node was told this node\'s address %s: %s' % (
            row['mine'], '; '.join(d2)), 'info')
        store.add_event('ha', 'the other node was told %s\'s address %s (asked again after the '
                        'network went back)' % (me, row['mine']), 'info')
        return
    row.update(tries=int(row.get('tries') or 0) + 1, tried=time.time())
    store.set_meta('readdress:tell:' + me, json.dumps(row))
    log_sparing('net-tell', 'network: the other node still cannot be told this node\'s address '
                '%s: %s' % (row['mine'], '; '.join(l2)), 'warn', every=1800)


def net_tell_pending_tick(daemon):
    """An address the other node could not be told after going back (1.0.262): told again -
    every minute while its heartbeat is fresh here, every five minutes else - until it is."""
    store = daemon.store
    me = node_name()
    row = _meta_json(store, 'readdress:tell:' + me)
    if not row:
        return
    if CONFIG.get('ha_mode') != 'replicated' or not row.get('mine') or \
            str(CONFIG.get('ha_address') or row['mine']) != row['mine']:
        store.drop_meta('readdress:tell:' + me)        # moved on since: nothing to tell
        return
    fresh = any(n.get('alive') for n in ha_nodes(store) if not n.get('me'))
    if time.time() - NET_TELL['at'] < (60 if fresh else 300):
        return
    NET_TELL['at'] = time.time()
    _net_thread(net_tell_pending_try, store, row)


def net_tick(daemon):
    """Every few seconds: something asked of this node, a job to finish after
    a reboot, the network said again now and then."""
    if HA_REBUILDING.is_set() or not WEB_DIR.is_dir():
        return
    net_local_trial_tick(daemon)
    store = daemon.store
    me = node_name()
    try:
        net_tell_pending_tick(daemon)
    except Exception as e:                              # noqa: BLE001
        log_sparing('net-tell-tick', 'network: telling the other node again: %s' % e, 'warn')
    job = _meta_json(store, 'net:job:' + me)
    ask = _meta_json(store, 'net:want:' + me)
    if job and job.get('state') == 'trial':
        net_trial_tick(daemon, job)
        return
    if job and job.get('state') == 'rebooting':
        late = time.time() - float(job.get('wait_from') or job.get('moved') or 0)
        if boot_time() > fnum(job.get('boot')) + 1:
            _net_thread(net_job_after, daemon, job)
        elif late > NET_REBOOT_GIVE_UP_S:
            # Not for ever (1.0.147): no restart in an hour, and nothing else
            # of the network, the restart or power off went on meanwhile.
            _net_thread(net_job_give_up, daemon, job)
        elif late > 900 and not job.get('late_said'):
            # Still waited for (1.0.146): marked failed, the restart by hand
            # was never followed - no check, no trial, maintenance left on.
            job['late_said'] = True
            _job_put(store, job, 'the machine did not restart in 15 minutes - restart it by '
                     'hand; the network starts as set, and is checked when it is back',
                     job.get('pct'), ok=False)
        return
    if ask and ask.get('node') == me and (not job or job.get('id') != ask.get('id')) and \
            time.time() - fnum(ask.get('at')) < 600:
        _net_thread(net_job_run, daemon, ask)
        return
    if job and job.get('state') == 'running' and not NET_WORK['busy'] and \
            time.time() - fnum(job.get('moved')) > 300:
        by = '%s (network)' % (job.get('by') or 'otp')
        if job.get('down_at'):
            # Root was asked already: it may restart with the new network - then
            # it is checked as after any restart (1.0.146).
            job['wait_from'] = time.time()
            _job_put(store, job, 'it stopped while root put the network in (the service '
                     'restarted?) - waiting for the restart', job.get('pct'), ok=False,
                     state='rebooting')
            return
        # On the network's own thread (1.0.147): telling the other node
        # waits for its database.
        _net_thread(net_job_stalled, daemon, job, by)
        return
    if power_tick(daemon):
        return
    wanted = float(store.get_meta('net:read:' + me) or 0)
    if time.time() - NET_WORK['read_at'] > NET_READ_S or wanted > NET_WORK['read_at']:
        _net_thread(net_publish, store)


# ---- restart and power off ------------------------------------------------------------
POWER_LIVE_S = 1800


def power_plan(store):
    return _meta_json(store, 'power:plan') or {}


def power_busy(store):
    p = power_plan(store)
    if not p or time.time() - fnum(p.get('at')) > POWER_LIVE_S:
        return False
    for n in p.get('targets') or []:
        row = _meta_json(store, 'power:node:' + n) or {}
        if row.get('id') != p.get('id') or row.get('state') in ('asked', 'going'):
            if p.get('how') == 'poweroff' and row.get('state') == 'going':
                continue
            return True
    return False


def node_list(x, what='nodes'):
    """Names of nodes as a list (1.0.262): a string was matched by its letters - "otp2" took in
    "otp" too, and both nodes were powered off."""
    if x is None:
        return []
    if not isinstance(x, (list, tuple)) or not all(isinstance(n, str) for n in x):
        raise ValueError('%s is a list of node names' % what)
    return list(x)


def power_ask(store, how, targets, order, by, keep_service=False, from_osup=False):
    """`keep_service` (1.0.165): a node goes down only while another one
    answers - asked of every restart one after the other, on a schedule and
    after an update; a node that does not come back stops the rest."""
    if how not in ('reboot', 'poweroff'):
        raise ValueError('reboot or poweroff')
    known = [node_name()] + [n['name'] for n in ha_nodes(store) if n['name'] != node_name()]
    targets = [t for t in known if t in node_list(targets, 'targets')]
    if not targets:
        raise ValueError('which node?')
    if order not in ('one', 'rolling', 'together'):
        order = 'one' if len(targets) == 1 else 'rolling'
    busy = cluster_busy(store, skip=('power', 'trial') + (('osup',) if from_osup else ()))  # its own words below
    if busy:
        raise ValueError('%s - one thing at a time, so that a node always answers' % busy)
    if how == 'poweroff' and order == 'rolling':
        order = 'together'
    if power_busy(store):
        raise ValueError('a restart or a power-off is under way already')
    for t in targets:
        if net_job_active(_meta_json(store, 'net:job:' + t)):
            raise ValueError('%s is changing its network' % t)
    for n in host_nodes(store):
        # Any node of the cluster (1.0.255): going back restarts it, and the other one answers.
        if net_job_on_trial(_meta_json(store, 'net:job:' + n)):
            raise ValueError('the new network of %s waits to be kept - keep it or let it go back '
                             'first' % n)
    if order == 'rolling':
        # The node this page is not on last: the page stays with the other
        # while the first restarts.
        targets.sort(key=lambda n: n == node_name())
    keep_service = bool(keep_service or (order == 'rolling' and len(targets) > 1))
    if keep_service and in_cluster(store) and how == 'reboot':     # shared too (1.0.211)
        alive = [n['name'] for n in ha_nodes(store) if n.get('me')] + others_in_service(store)
        if len(alive) < 2:
            raise ValueError('only %s answers: restarting it would stop the service - bring the '
                             'other node back first (or out of maintenance)'
                             % (', '.join(alive) or 'this node'))
    plan = {'id': secrets.token_hex(6), 'how': how, 'targets': targets, 'order': order,
            'by': by, 'at': time.time(), 'from': node_name(), 'keep_service': keep_service}
    store.set_meta('power:plan', json.dumps(plan))
    store.add_event('starting and stopping', '%s asked for a %s of %s%s' % (
        by, 'restart' if how == 'reboot' else 'power-off', ', '.join(targets),
        ' one after the other' if order == 'rolling' and len(targets) > 1 else
        (' at once' if len(targets) > 1 else '')), 'warn', who=by)
    return plan


def _power_put(store, row, state, words=''):
    row.update(state=state, moved=time.time())
    if words:
        row['said'] = str(words)[:300]
    store.set_meta('power:node:' + node_name(), json.dumps(row))


def power_go(daemon, plan):
    store = daemon.store
    row = {'id': plan['id'], 'how': plan['how'], 'at': time.time(), 'boot': boot_time()}
    try:
        many = in_cluster(store)                # a shared database's cluster too (1.0.211)
        if many and plan.get('keep_service') and plan['how'] == 'reboot' and \
                not others_in_service(store):
            # Its turn come, nobody else answers (1.0.165): it stays up.
            raise ValueError('no other node answers now - not restarted, the service goes on here')
        if many and plan.get('order') != 'together' and not (maintenance_row(store) or {}).get('on'):
            maintenance_set(store, True, 'a %s asked by %s' % (
                'restart' if plan['how'] == 'reboot' else 'power-off', plan.get('by')),
                plan.get('by') or '')
            row['maint'] = True
            v = vip_conf(store)
            end = time.time() + 90
            while v.get('on') and vip_here(v.get('address')) and time.time() < end:
                time.sleep(1)
            if v.get('on') and vip_here(v.get('address')) and plan.get('keep_service'):
                # The VIP address did not move (1.0.165): not restarted under it.
                raise ValueError('the VIP address did not move to the other node in 90 s - not '
                                 'restarted')
        row['down_at'] = time.time() + 5
        _power_put(store, row, 'going', 'going down')
        net_root({'do': 'power', 'how': plan['how'], 'in': 5}, 30)
        log('starting and stopping: %s in 5 s, asked by %s' % (plan['how'], plan.get('by')),
            'warn')
    except Exception as e:                              # noqa: BLE001
        if row.get('maint'):
            try:
                maintenance_set(store, False, '', plan.get('by') or '')
            except Exception:                           # noqa: BLE001
                pass
        _power_put(store, row, 'failed', str(e))


def power_back(daemon, row):
    store = daemon.store
    if row.get('maint'):
        maintenance_set(store, False, '', 'after the restart')
    _power_put(store, row, 'back', 'up again')
    store.add_event('starting and stopping', '%s is up again after the restart' % node_name())


def power_tick(daemon):
    """This node's part of a restart or power-off: its turn, and after it."""
    store = daemon.store
    me = node_name()
    plan = power_plan(store)
    row = _meta_json(store, 'power:node:' + me) or {}
    if row.get('state') == 'going' and row.get('how') == 'reboot':
        if boot_time() > fnum(row.get('boot')) + 1:
            _net_thread(power_back, daemon, row)
            return True
        if time.time() - fnum(row.get('moved')) > 900:
            _power_put(store, row, 'failed', 'it did not restart in 15 minutes')
        return False
    if not plan or me not in (plan.get('targets') or []) or row.get('id') == plan.get('id'):
        return False
    if time.time() - fnum(plan.get('at')) > POWER_LIVE_S:
        return False
    if plan.get('order') == 'rolling':
        for t in plan['targets']:
            if t == me:
                break
            other = _meta_json(store, 'power:node:' + t) or {}
            if other.get('id') != plan['id'] or other.get('state') not in ('back', 'failed'):
                return False                # not my turn yet
            if other.get('state') == 'failed' and plan.get('keep_service'):
                # One before did not come back (1.0.165): the rest stays up.
                _power_put(store, {'id': plan['id'], 'how': plan['how'], 'at': time.time(),
                                   'boot': boot_time()}, 'failed',
                           'not restarted: %s did not restart and come back' % t)
                store.add_event('starting and stopping', '%s was not restarted: %s did not come '
                                'back - the service goes on here' % (me, t), 'bad')
                return False
    _net_thread(power_go, daemon, plan)
    return True


def power_view(store):
    plan = power_plan(store)
    nodes = []
    hb = {n['name']: n for n in ha_nodes(store)}
    names = [node_name()] + [n for n in hb if n != node_name()]
    for n in names:
        b = hb.get(n) or {}
        row = _meta_json(store, 'power:node:' + n) or {}
        nodes.append({'name': n, 'me': n == node_name(), 'alive': bool(b.get('alive', True)
                                                                      if n == node_name() else
                                                                      b.get('alive')),
                      'started': b.get('started'), 'age': b.get('age'),
                      'address': b.get('address') or '', 'version': b.get('version') or '',
                      'row': row if row.get('id') == plan.get('id') else {}})
    # Hidden from the page by whoever pressed Hide this (1.0.123).
    seen = store.get_meta('power:seen') == str(plan.get('id') or '')
    return {'plan': plan if plan and not seen and time.time() - fnum(plan.get('at')) < POWER_LIVE_S
            else {}, 'nodes': nodes, 'now': time.time(), 'cluster': len(nodes) > 1,
            'busy': power_busy(store)}


def net_vip_again(store, wait=120):
    """This node's part of the VIP address asked of root again, and waited
    for."""
    h = web_hash(web_desired(store))
    st = web_status()
    if st.get('hash') == h and st.get('state') == 'done':
        return True, 'as it was'
    store.set_meta('web:retry:' + node_name(), repr(time.time()))
    end = time.time() + wait
    while time.time() < end:
        st = web_status()
        if st.get('hash') == h and fnum(st.get('at')) > 0 and \
                st.get('state') in ('done', 'failed'):
            if st.get('state') == 'done':
                return True, 'in place'
            if float(store.get_meta('web:retry:' + node_name()) or 0) <= fnum(st.get('at')):
                said = st.get('said') or ['failed']
                return False, ('; '.join(said) if isinstance(said, list) else str(said))[:300]
        time.sleep(3)
    return False, 'root had not said yet'


def net_view(store):
    hb = {n['name']: n for n in ha_nodes(store)}
    names = [node_name()] + sorted(n for n in hb if n != node_name())
    out = []
    for n in names:
        b = hb.get(n) or {}
        job = _meta_json(store, 'net:job:' + n) or {}
        # A finished change is shown until somebody hides it (1.0.120), or for
        # 6 hours when it went through, a day when it did not.
        if job and job.get('state') in ('done', 'failed'):
            keep = 6 * 3600 if job.get('state') == 'done' else 86400
            if store.get_meta('net:seen:' + n) == str(job.get('id')) or \
                    time.time() - float(job.get('moved') or job.get('at') or 0) > keep:
                job = {}
        out.append({'name': n, 'me': n == node_name(),
                    'alive': True if n == node_name() else bool(b.get('alive')),
                    'address': b.get('address') or '', 'now': net_node_now(store, n),
                    'job': job if job and time.time() - fnum(job.get('moved')) < 86400
                    else {}})
    v = vip_conf(store)
    return {'nodes': out, 'cluster': len(out) > 1, 'now': time.time(),
            # One database shared by the nodes (1.0.211): an address changed is not
            # carried to the other node - said, and ticked by whoever changes it.
            'shared_db': in_cluster(store) and CONFIG.get('ha_mode') != 'replicated',
            'vip': {'on': bool(v.get('on')), 'address': v.get('address') or '',
                    'address6': v.get('address6') or ''} if CONFIG.get('ha_mode') else {}}
