
# ---------------------------------------------------------------------------
# Two servers, both answering: high availability, active/active (1.0.13)
# ---------------------------------------------------------------------------
# Both nodes open the same PostgreSQL and keep nothing that matters anywhere
# else, so that a load balancer may send any request - a RADIUS packet, a
# page, the second half of an enrolment - to either, round robin and without
# stickiness:
#
#   * every setting, client, realm, directory and token is in the database,
#     and a node that sees another node's change (`conf_serial`) reads it in
#     within five seconds;
#   * a sign-in is a row in the database, and so is what belongs to it (the
#     "Edit the columns" switch); a job's progress (a move, an erase) is in
#     the database too, so the bar keeps moving whichever node is asked;
#   * a code is used up with one conditional UPDATE, and a row of its own in
#     token_once that nothing ever writes over (1.0.101). With two
#     replicating databases (ha_mode "replicated") a node also looks in the
#     other node's database before it lets a code in - so the same code sent
#     to both nodes at the same moment is let in once, not once on each, and
#     a used recovery code does not come back when replication writes an
#     older copy of the token's row. Only while the other node's database
#     cannot be reached at all is a code checked against this node's rows
#     alone (said in the log);
#   * the nightly dump is claimed by one node, with one conditional UPDATE;
#   * the key that seals the tokens is the same file on both, carried to the
#     second node once in a bundle locked with a passphrase.
#
# Each node writes a heartbeat into the database every fifteen seconds; the
# pages show the nodes and how long since each was heard from.

HA_KIND = 'otp-ha-join'
HA_STORE = {'store': None}
HEARTBEAT_S = 15
# One subscription of this database by its name (1.0.170): pg_subscription is
# the whole server's catalog - a second database on the same PostgreSQL (or one
# left from before) has subscriptions of the same names, and they were taken
# for this one's: ALTER SUBSCRIPTION ... does not exist.
SUB_HERE_SQL = ('SELECT 1 FROM pg_subscription WHERE subdbid = (SELECT oid FROM pg_database '
                'WHERE datname = current_database()) AND subname = ?')


def node_name():
    return this_node_name()


def node_address():
    """The address this machine uses to reach the outside - what a peer would
    use to reach it."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(('192.0.2.1', 9))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return ''


# Set while this node is rebuilt from the other (1.0.44): it answers nothing
# and writes nothing until every row has come over.
HA_REBUILDING = threading.Event()
HA_REBUILD_LOCK = 7_011_959     # pg advisory lock: one rebuild in the cluster (1.0.59)
HA_REBUILDER = [None]          # the thread that rebuilds; the only one that writes meanwhile


FW_NOW_SENT = {}


def fw_now_publish(store, asked=False):
    """This node's whole firewall into its row for the other node's pages
    (1.0.71): when root read it again, and every 10 minutes all the same -
    a row lost on the way (a rebuild, a restore) was never written again.
    The other node's page may ask for it to be read again: 'fw:ask:<node>'."""
    me = node_name()
    try:
        ask = float(store.get_meta('fw:ask:' + me) or 0)
    except (TypeError, ValueError):
        ask = 0
    if ask and ask > FW_NOW_SENT.get('asked', 0):
        FW_NOW_SENT['asked'] = ask
        fw_now_ask(wait=0)              # root reads it within a second or two
    got = fw_now_read()
    at = got.get('full_at')
    if not at:
        return
    if FW_NOW_SENT.get('at') == at and time.time() - FW_NOW_SENT.get('when', 0) < 600:
        return
    store.set_meta('fw:now:' + me, json.dumps({'full': got.get('full') or {}, 'full_at': at}))
    FW_NOW_SENT.update(at=at, when=time.time())


def heartbeat(store, daemon=None):
    if HA_REBUILDING.is_set():
        return {}                       # nothing written while the rows come over (1.0.44)
    beat = {'at': time.time(), 'version': __version__, 'address': node_address(),
            'host': socket.gethostname(), 'started': daemon.started if daemon else None,
            'radius': list(getattr(getattr(daemon, 'radius', None), 'bound', []) or []),
            'engine': store.db.engine,
            'maintenance': bool(maintenance_now(store).get('on')),
            # What its own settings are in effect (1.0.67), its config.json's
            # among them, for the other node's pages to show as they are.
            'own': {k: (CONFIG.get(k) if not isinstance(CONFIG.get(k), bytes) else '')
                    for k in NODE_KEYS},
            'own_file': sorted(k for k in NODE_KEYS if k in (FILE_KEYS or ())),
            # The guard against writes to the database (1.0.234): a going back below it
            # refused while it is on on any node.
            'db_guard': bool(CONFIG.get('db_guard')),
            # High security as in effect here (1.0.244): its card shows each node's.
            'high_security': bool(CONFIG.get('high_security')),
            # The mark of the settings this node has read in, and when (1.0.246).
            'conf_seen': getattr(daemon, 'conf_serial', None) if daemon else None,
            'conf_seen_at': getattr(daemon, 'conf_loaded_at', None) if daemon else None}
    if not daemon:
        beat.pop('conf_seen'); beat.pop('conf_seen_at')
    else:
        daemon.conf_beaten = daemon.conf_serial
    try:
        beat['guard_refused'] = len(dbguard_view().get('refused') or [])
    except Exception:                                   # noqa: BLE001
        pass
    try:
        beat['software'] = software_info(store)  # for the other node's About (1.0.99)
    except Exception:                                   # noqa: BLE001
        pass
    try:
        beat['web'] = web_state(store)          # TLS and the VIP address (1.0.47)
        # The whole firewall goes in a row of its own, when it changed
        # (1.0.67) - not into a heartbeat written every 15 s.
        for k in ('full', 'full_at', 'full_backend'):
            odict(beat['web'].get('fw')).pop(k, None)
        fw_now_publish(store)
    except Exception:                                   # noqa: BLE001
        pass
    beat['mid'] = machine_id()
    name_clash_check(store, beat)
    # The chain that tells a node put back to a snapshot (1.0.360): one heartbeat at a time, so
    # that what goes over is a chain. Nothing of it with one node or one shared database.
    with REVERT_LOCK:
        try:
            link = revert_stamp(store, beat)
        except Exception as e:                          # noqa: BLE001
            link = None
            for k in ('tl', 'seen', 'fork', 'revert'):
                beat.pop(k, None)
            log_sparing('revert-stamp', 'the heartbeat\'s chain: %s' % e, 'warn', every=600)
        store.set_meta('node:' + node_name(), json.dumps(beat))
        revert_stamped(link)
    try:
        revert_check(store, daemon)
    except Exception as e:                              # noqa: BLE001
        log_sparing('revert-check', 'the check for a node put back to a snapshot: %s' % e,
                    'warn', every=600)
    return beat


# Two machines with one name (1.0.110): both wrote the same heartbeat row, so
# the other looked gone and the VIP address "on both". Each row now carries
# the machine it came from; a row from another machine, fresh, under this
# node's name is said loudly - in the log, on every page and in --ha-status.
NAME_CLASH = {}
NAME_CLASH_SEEN = []


def machine_id():
    """This installation: the machine's id, its host name and where its state
    is - a VM cloned with its machine-id still tells itself apart by its
    host name."""
    got = ''
    for f in ('/etc/machine-id', '/var/lib/dbus/machine-id'):
        try:
            got = Path(f).read_text().strip()
        except OSError:
            continue
        if got:
            break
    return hashlib.sha256(('%s|%s|%s' % (got, socket.gethostname(), STATE_DIR)).encode()
                          ).hexdigest()[:24]


def name_clash_check(store, beat):
    # Its own row of another shape taken as none (1.0.250): it raised here, before the beat was
    # written - the node beat no more, for good, and the other took it for gone.
    was = json_obj(store.get_meta('node:' + node_name())) or {}
    now = time.time()
    other = was.get('mid')
    if other and other != beat['mid'] and now - fnum(was.get('at')) < HEARTBEAT_S * 3:
        # Seen twice before it is said: once is this machine's own row from
        # before a new host name, overwritten by the beat after this one.
        NAME_CLASH_SEEN.append(now)
        del NAME_CLASH_SEEN[:-2]
        if len(NAME_CLASH_SEEN) < 2:
            return
        first = not NAME_CLASH
        NAME_CLASH.update(name=node_name(), address=was.get('address') or '?',
                          host=was.get('host') or '?', at=now)
        if first or now - NAME_CLASH.get('said', 0) > 600:
            NAME_CLASH['said'] = now
            log('two machines call themselves %s: this one (%s, %s) and %s (%s) - give '
                'one of them its own name: otp --set node_name=NAME on it, then systemctl '
                'restart otp (docs/renaming-and-readdressing.md)'
                % (node_name(), beat.get('address'), beat.get('host'), NAME_CLASH['address'],
                   NAME_CLASH['host']), 'error')
    elif now - (NAME_CLASH_SEEN or [0])[-1] > HEARTBEAT_S * 4:
        NAME_CLASH.clear()
        del NAME_CLASH_SEEN[:]


def name_clash_words():
    if not NAME_CLASH or NAME_CLASH.get('name') != node_name():
        return ''
    return ('two machines call themselves %s: this one and %s (%s) - each node needs a name '
            'of its own (otp --set node_name=NAME on one of them, then systemctl restart otp)'
            % (NAME_CLASH['name'], NAME_CLASH['address'], NAME_CLASH['host']))


def node_name_taken(store, want):
    """Another machine, answering now, already called want? (1.0.110)"""
    want = str(want or '').strip()
    if not want or want == node_name():
        return None
    mine = machine_id()
    for n in ha_nodes(store):
        if n['name'] == want and n.get('alive') and n.get('mid', '') != mine:
            return n
    return None


HB_SEEN = {}


def ha_slot_set():
    """This node's slot in the cluster, 1 or 2 - for a rebuild, which must not guess (1.0.271):
    taken as 2 when missing (and as 1 everywhere else), it dropped the wrong subscription and
    numbered this node's rows as the other's."""
    try:
        my = int(CONFIG.get('ha_slot') or 0)
    except (TypeError, ValueError):
        my = 0
    if my not in (1, 2):
        raise ValueError('ha_slot is not set (1 or 2) in %s - otp --set ha_slot=1 (or 2)'
                         % CONFIG_FILE)
    return my


def ha_nodes(store):
    out = []
    try:
        rows = store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'node:%'")
    except Exception:                                   # noqa: BLE001
        rows = []
    now = time.time()
    for r in rows:
        try:
            beat = json.loads(r['v'] or '{}')
            # A heartbeat of another shape left out (1.0.250): its .get() raised here, and with it
            # every page and tick that asks for the nodes - until the row was written again.
            if not isinstance(beat, dict) or isinstance(beat.get('at'), bool) or \
                    not isinstance(beat.get('at') or 0, (int, float)):
                continue
            at = fnum(beat.get('at'))
        except (ValueError, TypeError):
            continue
        name = r['k'][5:]
        # With clock_beat (1.0.222) judged by the measured difference of the clocks.
        age = clock_beat_age(store, name, at, now)
        alive = age < HEARTBEAT_S * 3
        if age < -2 * HEARTBEAT_S and name != node_name():
            # A heartbeat from ahead of this clock (1.0.248): a dead node whose clock ran ahead
            # read as alive for as long as it was ahead - and stayed the lead. Judged by when
            # this node last saw it change.
            was = HB_SEEN.get(name)
            if not was or was[0] != at:
                was = HB_SEEN[name] = (at, time.monotonic())
            alive = time.monotonic() - was[1] < HEARTBEAT_S * 3
        beat.update(name=name, age=age, me=name == node_name(), alive=alive)
        out.append(beat)
    out.sort(key=lambda b: (not b['me'], b['name']))
    return out


HA_JOINING_FILE = STATE_DIR / 'ha-joining.json'
HA_JOINING_S = 86400


def ha_joining():
    """The node a cluster is being made with, before it is one (1.0.213): its
    addresses, let in by the firewall of this node until the join is done or a day
    has gone by. In a file of this machine, not in the database - a join puts the
    other node's rows over this one's. [] when none."""
    try:
        got = json.loads(HA_JOINING_FILE.read_text())
    except (OSError, ValueError):
        return []
    if fnum(got.get('until')) < time.time():
        return []
    out = []
    for a in got.get('addrs') or []:
        try:
            out.append(str(plain_ip(str(a), 'address')))
        except ValueError:
            continue
    return out


def ha_joining_info():
    try:
        got = json.loads(HA_JOINING_FILE.read_text())
    except (OSError, ValueError):
        return {}
    if fnum(got.get('until')) < time.time():
        return {}
    return got


def ha_joining_set(addrs, by='', why=''):
    """Lets `addrs` in for a day (the firewall's "The other node", at once)."""
    good = []
    for a in addrs or []:
        if not a:
            continue
        try:
            good.append(str(plain_ip(str(a).split('/')[0], 'address')))
        except ValueError:
            # A host name: its addresses.
            good += [x for x in addresses_cached(str(a)) if x]
    if not good:
        return []
    write_replacing(HA_JOINING_FILE, json.dumps({'addrs': sorted(set(good)), 'by': by, 'why': why,
                                                  'at': time.time(),
                                                  'until': time.time() + HA_JOINING_S}) + '\n',
                    0o644, owner=service_ids() if os.geteuid() == 0 else None)
    return sorted(set(good))


def ha_joining_done():
    try:
        HA_JOINING_FILE.unlink()
    except OSError:
        pass


CLUSTER_WITH = set()


def in_cluster(store=None):
    """One of two nodes, whatever kind (1.0.211): a cluster of one shared database
    leaves ha_mode empty on both nodes - another node heard from in the last day
    says so. The guards that keep the service up looked at ha_mode alone, and were
    off there."""
    if CONFIG.get('ha_mode'):
        return True
    store = store or HA_STORE.get('store')
    if store is None:
        return False
    try:
        # Or one that once answered while this one did, until forgotten (1.0.227): heard
        # from in the last day only, a node dead for 25 h was no longer one - its alert
        # went, "back to normal" was mailed, its metrics vanished. Not a name this machine
        # had before, nor the machine a backup came from: never alive beside this one.
        out = False
        for n in ha_nodes(store):
            if n.get('me'):
                continue
            mark = 'cluster:with:' + n['name']
            if n.get('alive'):
                if mark not in CLUSTER_WITH:
                    if not store.get_meta(mark):
                        store.set_meta(mark, str(int(time.time())))
                    CLUSTER_WITH.add(mark)
                out = True
            elif float(n.get('age') or 1e9) < 86400 or mark in CLUSTER_WITH or store.get_meta(mark):
                out = True
        return out
    except Exception:                                   # noqa: BLE001
        return False


def ha_forget(store, name):
    if name == node_name():
        raise ValueError('this is the node answering: it would write itself back at once')
    try:
        alive = any(n['name'] == name and n.get('alive') for n in ha_nodes(store))
    except Exception:                                   # noqa: BLE001
        alive = True
    # Asked in its own database too (1.0.310): a node on a newer version, or with the replication
    # towards this one stopped, looks gone here while it answers - forgotten, its maintenance (kept
    # on purpose) went, and its upgrade row with it: the upgrade waited for it for good.
    if not alive:
        try:
            alive = bool(_peer_alive_there(name))
        except Exception:                               # noqa: BLE001
            pass
    store.drop_meta('node:' + name)
    store.drop_meta('cluster:with:' + name)
    # Its maintenance and its upgrade too, from the pages as on the command line (1.0.252): put in
    # again later under the name, it started in maintenance - RADIUS silent, the VIP never there.
    # Not of a node answering (it writes itself back): its maintenance is its own.
    if not alive:
        store.drop_meta('maint:' + name)
        store.drop_meta('upgrade:node:' + name)
        # Its database server's rows too (1.0.295): its tile, its pills on the cards, its
        # "does not answer" alert and its row of the meter stayed for good.
        try:
            db_agent_rows_drop(store.db, name)
        except Exception:                               # noqa: BLE001
            pass
    CLUSTER_WITH.discard('cluster:with:' + name)


def ha_lead(store):
    """Whether this node is the one of a replicated pair that does what one
    node does for both (1.0.147): the first by name of the nodes heard from,
    this one when it hears no other."""
    if CONFIG.get('ha_mode') != 'replicated':
        return True
    return lead_of(store)


LEAD_FAR = {}
LEAD_FAR_LOCK = threading.Lock()


def _alive_far(name):
    """A node whose heartbeat looks stale here, asked in its own database
    (1.0.207): with one way of the replication stopped (an error, a paused
    subscription, the rolling upgrade) the network is fine - the node that
    got nothing took the lead, and the other kept it too. Asked every 15 s
    while it answers, every 60 s while it does not; one asks at a time."""
    if CONFIG.get('ha_mode') != 'replicated':
        return False
    was = LEAD_FAR.get(name)
    if was and time.monotonic() - was[0] < (15 if was[1] else 60):
        return was[1]
    if not LEAD_FAR_LOCK.acquire(blocking=False):
        return bool(was and was[1])
    try:
        alive = bool(_peer_alive_there(name))
    except Exception:                                   # noqa: BLE001
        alive = False
    finally:
        LEAD_FAR_LOCK.release()
    LEAD_FAR[name] = (time.monotonic(), alive)
    return alive


def lead_of(store):
    """The first by name of the nodes heard from - this one when it hears no
    other. A node that sorts before this one and only looks stale here is
    asked in its own database first."""
    me = node_name()
    alive = sorted(n['name'] for n in ha_nodes(store)
                   if n.get('alive') or n.get('me') or (n['name'] < me and _alive_far(n['name'])))
    return not alive or alive[0] == me


def claim_once(store, key, value):
    """True for exactly one node: the one whose conditional UPDATE changed the
    row. A key not there yet is made first; two nodes making it at the same
    moment cannot both insert it (it is the primary key).

    Two replicated databases are two tables, though: each node's INSERT went
    in, and replication then stopped on the other's for good; each UPDATE
    took the day too. A key of both nodes (not one of this node's own,
    'NAME:NODE') is claimed by one node alone since 1.0.147 - see ha_lead -
    so only that one ever writes its row."""
    if CONFIG.get('ha_mode') == 'replicated' and not key.endswith(':' + node_name()) and \
            not ha_lead(store):
        return False
    signed = dbguard_meta_signed(key)
    if store.get_meta(key) is None:
        try:
            if signed:
                with store.db.transaction():
                    store.db.run('INSERT INTO meta (k, v) VALUES (?, ?)', (key, ''))
                    dbguard_sign(store.db, 'm', key, '')
            else:
                store.db.run('INSERT INTO meta (k, v) VALUES (?, ?)', (key, ''))
        except Exception:                               # noqa: BLE001
            pass
    if signed:
        # Signed with what it now holds (1.0.252): a row of the guard (fw_trial_back) claimed with
        # a bare UPDATE was otp's own row refused at its next read - a tamper alert at every
        # firewall trial run out.
        with store.db.transaction():
            won = bool(store.db.run('UPDATE meta SET v = ? WHERE k = ? AND (v IS NULL OR v <> ?)',
                                    (str(value), key, str(value))))
            if won:
                dbguard_sign(store.db, 'm', key, str(value))
        return won
    return bool(store.db.run('UPDATE meta SET v = ? WHERE k = ? AND (v IS NULL OR v <> ?)',
                             (str(value), key, str(value))))


def sub_connection_set(store, sub, conninfo):
    """ALTER SUBSCRIPTION ... CONNECTION, its password kept out of PostgreSQL's
    log (1.0.136) and the text as it is - a ? in a password was taken for a
    parameter (1.0.139). Raises ValueError, the password scrubbed."""
    for quiet in ("SET log_statement = 'none'", "SET log_min_error_statement = 'panic'"):
        try:
            store.db.run(quiet)
        except Exception:                               # noqa: BLE001
            pass
    try:
        store.db.run(RawSql("ALTER SUBSCRIPTION %s CONNECTION '%s'"
                            % (sub, conninfo.replace("'", "''"))))
    except Exception as e:                              # noqa: BLE001
        raise ValueError('the subscription %s could not be changed: %s'
                         % (sub, scrub_secret(str(e).split('\n')[0][:300])))
    finally:
        for back in ('RESET log_statement', 'RESET log_min_error_statement'):
            try:
                store.db.run(back)
            except Exception:                           # noqa: BLE001
                pass


# ---- a job's progress, where both nodes can read it ------------------------------
def job_publish(job):
    store = HA_STORE.get('store')
    if not store or HA_REBUILDING.is_set():
        return
    try:
        store.set_meta('db_job:' + node_name(), json.dumps(dict(job, node=node_name(),
                                                                at=time.time()),
                                                           default=str))
    except Exception:                                   # noqa: BLE001
        pass


def job_publish_apart(job, apart):
    """Said again every half minute - on a connection of its own while a copy is being loaded
    (1.0.348): the load holds the main one from its first row to its last, the word went stale after
    five minutes, and the other node took the job for dead and began one of its own."""
    store = HA_STORE.get('store')
    if not store or HA_REBUILDING.is_set():
        return
    db = store.db
    if db.engine == 'sqlite' or not getattr(db, 'restoring', False):
        return job_publish(job)
    try:
        if apart.get('db') is None:
            apart['db'] = open_db()
        apart['db'].upsert('meta', 'k', {'k': 'db_job:' + node_name(),
                                         'v': json.dumps(dict(job, node=node_name(), at=time.time()),
                                                         default=str)})
    except Exception as e:                              # noqa: BLE001
        log_sparing('job-apart', 'the job\'s word could not be said again: %s' % e, 'warn')


def job_apart_close(apart):
    d = apart.pop('db', None)
    if d is not None:
        try:
            d.close()
        except Exception:                               # noqa: BLE001
            pass


def job_read():
    """The job as the database has it - this node's, or the other's."""
    if DB_JOB.get('running') or DB_JOB.get('ended'):
        here = dict(DB_JOB, node=node_name())
    else:
        here = None
    store = HA_STORE.get('store')
    there = None
    if store:
        try:
            for r in store.db.rows("SELECT v FROM meta WHERE k LIKE 'db!_job:%' ESCAPE '!'"):
                one = json.loads(r['v'] or 'null')
                # Going on, by the word of a node that has not said so for
                # five minutes - or of this node, which is not running it:
                # it ended with the process that ran it (1.0.37).
                if one and one.get('running') and (
                        time.time() - float(one.get('at') or one.get('began') or 0) > 300 or
                        (one.get('node') == node_name() and not DB_JOB.get('running'))):
                    one = dict(one, running=False, ended=fnum(one.get('at')),
                               error=one.get('error') or 'it stopped with the service that '
                               'ran it (restarted, or the database was changed)')
                if one and (not there or fnum(one.get('began')) >
                            fnum(there.get('began'))):
                    there = one
        except Exception:                               # noqa: BLE001
            there = None
    if here and (not there or fnum(here.get('began')) >= fnum(there.get('began'))):
        return here
    return there or dict(DB_JOB)


# ---- the bundle that carries a cluster to its second node --------------------------
def _bundle_key(passphrase, salt):
    return hashlib.scrypt(str(passphrase).encode('utf-8'), salt=salt, n=2 ** 15, r=8, p=1,
                          maxmem=64 * 1024 * 1024, dklen=32)


def bundle_lock(data, passphrase, kind=None):
    salt = secrets.token_bytes(16)
    key = _bundle_key(passphrase, salt)
    raw = json.dumps(data).encode('utf-8')
    nonce = secrets.token_bytes(16)
    hide = hmac.new(key, b'hide', hashlib.sha256).digest()
    sign = hmac.new(key, b'sign', hashlib.sha256).digest()
    body = bytes(a ^ b for a, b in zip(raw, _seal_stream(hide, nonce, len(raw))))
    # Format 2 (1.0.101): what kind of bundle it is is signed too, so a
    # backup of tokens cannot be handed in as a cluster's bundle, nor the
    # other way round.
    tag = hmac.new(sign, (kind or HA_KIND).encode('utf-8') + b'\n' + salt + nonce + body,
                   hashlib.sha256).digest()
    return {'kind': kind or HA_KIND, 'format': 2, 'made': time.time(), 'from': node_name(),
            'version': __version__,
            'locked': base64.b64encode(salt + nonce + body + tag).decode('ascii')}


def bundle_open(bundle, passphrase, kinds=None):
    if isinstance(bundle, str):
        try:
            bundle = json.loads(bundle)
        except ValueError:
            raise ValueError('that is not a bundle made by otp --ha-bundle: it is not JSON')
    if not isinstance(bundle, dict) or bundle.get('kind') not in (kinds or (HA_KIND, 'opt-ha-join')):
        raise ValueError('that is not a bundle made by otp --ha-bundle')
    try:
        raw = base64.b64decode(bundle.get('locked') or '')
    except (ValueError, TypeError):
        raise ValueError('the bundle is damaged')
    if len(raw) < 16 + 16 + 32:
        raise ValueError('the bundle is damaged')
    salt, nonce, body, tag = raw[:16], raw[16:32], raw[32:-32], raw[-32:]
    key = _bundle_key(passphrase, salt)
    sign = hmac.new(key, b'sign', hashlib.sha256).digest()
    signed = salt + nonce + body
    if int(bundle.get('format') or 1) >= 2:
        signed = str(bundle.get('kind')).encode('utf-8') + b'\n' + signed
    if not hmac.compare_digest(tag, hmac.new(sign, signed, hashlib.sha256).digest()):
        raise ValueError('the passphrase is not the one the bundle was locked with')
    hide = hmac.new(key, b'hide', hashlib.sha256).digest()
    data = json.loads(bytes(a ^ b for a, b in zip(body, _seal_stream(hide, nonce, len(body))))
                      .decode('utf-8'))
    data['_from'] = bundle.get('from')
    data['_made'] = bundle.get('made')
    return data


def ha_passphrase():
    words = 'abcdefghijkmnopqrstuvwxyz23456789'
    return '-'.join(''.join(secrets.choice(words) for _ in range(5)) for _ in range(5))


def ha_checks(store):
    """What has to be true before a second node can join, each with its
    answer: the database, its address as the other node will see it, the
    key."""
    db = store.db
    host = str(CONFIG.get('db_host') or '')
    local = host in ('', 'localhost', '127.0.0.1', '::1')
    mode = CONFIG.get('ha_mode') or ''
    out = [
        {'key': 'engine', 'ok': db.engine == 'postgres',
         'says': 'the database is PostgreSQL' if db.engine == 'postgres' else
         'the database is %s: a cluster needs PostgreSQL, which both nodes open - move to it '
         'first (Settings → The database)' % ENGINE_WORDS.get(db.engine, db.engine)},
        {'key': 'key', 'ok': bool(sealing_key()),
         'says': 'the key that seals the tokens is there' if sealing_key() else
         'the key that seals the tokens is missing'},
    ]
    if mode == 'replicated' and db.engine == 'postgres':
        # Made two already (1.0.43): each node has its own PostgreSQL here,
        # and the other node never opens it - nothing to warn of.
        out.append({'key': 'address', 'ok': True,
                    'says': 'this node is one of two already: each has its own PostgreSQL '
                            'and they replicate to each other'})
        return out
    out += [
        {'key': 'address', 'ok': not local or db.engine != 'postgres',
         'warn': local and db.engine == 'postgres',
         'says': ('PostgreSQL is reached at %s, which the other node can use as well' % host)
         if not local else ('PostgreSQL is on this machine (%s): the other node reaches it at '
                            'this machine\'s address - it has to listen there and let the other '
                            'node in (otp --ha-setup does both, as root)' % (host or 'localhost'))},
    ]
    return out


def ha_bundle_data(store, peer_db_host='', with_tls=None):
    """What the second node needs and nothing else: how to open the
    database, the key that opens the tokens, and the name of the cluster."""
    if store.db.engine != 'postgres':
        raise ValueError('a cluster needs PostgreSQL: move to it first (Settings → The database)')
    key = sealing_key()
    if not key:
        raise ValueError('the key that seals the tokens is missing')
    db = {k: CONFIG.get(k) for k in DB_KEYS}
    host = str(db.get('db_host') or '')
    if peer_db_host:
        db['db_host'] = peer_db_host
    elif host in ('', 'localhost', '127.0.0.1', '::1'):
        db['db_host'] = node_address()
    data = {'db': db, 'key': key.hex(), 'cluster': CONFIG.get('site_name') or 'otp',
            'db_guard': bool(CONFIG.get('db_guard')),
            'peer': {'name': node_name(), 'address': node_address()}}
    if with_tls:
        data['tls'] = with_tls
    return data


def ha_replicated_bundle_data(store):
    """The bundle of a node already replicating: for the other one, made
    again after it was lost or reinstalled - its slot the other one's, and
    nothing on this node changed (1.0.207: the command line made this node
    the first one again, slot 1, and restarted it)."""
    me = int(CONFIG.get('ha_slot') or 1)
    key = sealing_key()
    if not key:
        # Not made here (1.0.227): a node that lost its key handed the other one a new
        # random key with the bundle - and after the join neither opened any token.
        raise ValueError('the key that seals the tokens is missing on this node - put it back '
                         'first (it is beside every backup)')
    data = {'mode': 'replicated', 'key': key.hex(),
            'db_guard': bool(CONFIG.get('db_guard')),   # as this node has it (1.0.247)
            'pg_major': int(store.db.value('SHOW server_version_num')) // 10000,
            'slot': 3 - me,
            'db': {'db_name': CONFIG.get('db_name'), 'db_user': CONFIG.get('db_user'),
                   'db_password': CONFIG.get('db_password')},
            'peer': {'name': node_name(), 'slot': me,
                     'address': CONFIG.get('ha_address') or node_address(),
                     'port': int(CONFIG.get('db_port') or 5432)},
            'cluster': CONFIG.get('site_name') or 'otp'}
    data['db']['db_host'] = data['peer']['address']
    if 'db_agent_layout_b' in globals() and db_agent_layout_b():
        # Layout B (1.0.290): the node itself, apart from its database server.
        data['peer']['node'] = ha_own_node()
    return data


def pg_reach_why(said, host='', port=5432):
    """What a failed connection to PostgreSQL means, and what to do (1.0.213): the join
    said only what psycopg2 said."""
    t = str(said or '')
    where = '%s:%s' % (host or 'the server', port or 5432)
    if re.search(r'Connection refused', t, re.I):
        return ('nothing takes connections at %s: PostgreSQL there listens on its own machine '
                'alone (listen_addresses), or a firewall refuses - on the first node make the '
                'bundle again on its pages (it lets PostgreSQL listen and opens its firewall), or '
                'as root there:  otp --ha-setup --ha-shared --ha-peer THIS-NODE' % where)
    if re.search(r'No route to host|Network is unreachable|host is unreachable', t, re.I):
        return ('%s cannot be reached: a firewall turns it away (on the first node, or between '
                'the nodes) - the first node lets this one in when its address is given as the '
                'bundle is made' % where)
    if re.search(r'timeout expired|timed out', t, re.I):
        return ('%s does not answer: a firewall drops it, or the address is not the server\'s'
                % where)
    if re.search(r'no pg_hba\.conf entry', t, re.I):
        return ('PostgreSQL at %s does not let this node in (pg_hba.conf): make the bundle again '
                'with this node\'s address, or add the line there' % where)
    if re.search(r'password authentication failed', t, re.I):
        return ('PostgreSQL at %s took another password: the bundle is older than the account\'s '
                'password - make it again' % where)
    return t


def ha_own_node_keys(store, me=None, by='otp (cluster made)'):
    """A node's own settings saved while it was alone (NODE_KEYS) made its own when it becomes
    the first of a cluster (1.0.206; for one shared database too since 1.0.252): kept as the plain
    key, they became the cluster's - the second node bound RADIUS to the first one's address
    and greeted mail servers by its name."""
    me = me or node_name()
    held = store.settings_saved()
    moved = 0
    for k in NODE_KEYS:
        if k in held and (k + '@' + me) not in held:
            store.save_setting(k + '@' + me, held[k], by)
            store.drop_setting(k)
            moved += 1
    return moved


def ha_mark_shared(peer='', store=None, me=None):
    """This node the first of a cluster of one shared database (1.0.213): ha_mode
    'shared' written, and the other node's address when it is known - let in by the
    firewall at once, for the join."""
    if CONFIG.get('ha_mode') == 'shared' and peer and str(peer).strip() != CONFIG.get('ha_peer'):
        # The other node's address said again, another one (1.0.252): a second bundle after a
        # typo let the right address in, and keepalived and the firewall went on with the old.
        write_file_settings({'ha_peer': str(peer).strip()})
        if os.geteuid() == 0:
            try:
                chown_to_service(CONFIG_FILE, 0o640)
            except Exception:                           # noqa: BLE001
                pass
        ha_joining_set([peer], 'bundle', 'the second node')
        daemon_hup()
        return
    if CONFIG.get('ha_mode'):
        return
    if store is not None:
        ha_own_node_keys(store, me)
    changes = {'ha_mode': 'shared', 'ha_address': CONFIG.get('ha_address') or node_address()}
    if peer:
        changes['ha_peer'] = str(peer).strip()
    write_file_settings(changes)
    if os.geteuid() == 0:
        try:
            chown_to_service(CONFIG_FILE, 0o640)
        except Exception:                               # noqa: BLE001
            pass
    if peer:
        ha_joining_set([peer], 'bundle', 'the second node')
    daemon_hup()


def daemon_pid():
    """The running daemon's process, as otp.lock says - only when it is one (1.0.248): the file is
    the otp account's, and root sent its signal to whatever number was in it (-1: every process)."""
    try:
        fd = os.open(str(STATE_DIR / 'otp.lock'), os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd) as f:
            pid = int((f.read(32) or '0').strip() or 0)
    except (OSError, ValueError):
        return 0
    if pid <= 1:
        return 0
    try:
        with open('/proc/%d/cmdline' % pid, 'rb') as f:
            cmd = f.read(4096).split(b'\0')
        if not any(c.endswith(b'otp.py') or c.endswith(b'/otp') for c in cmd):
            return 0
    except OSError:
        return 0
    return pid


def daemon_hup():
    pid = daemon_pid()
    if pid:
        try:
            os.kill(pid, signal.SIGHUP)
            return True
        except OSError:
            pass
    return False


def ha_join(data, name='', even_if_data=False, by=''):
    """This node into the cluster: the database's address into config.json and
    the key beside it. The daemon starts again on it afterwards."""
    db = data.get('db') or {}
    if db.get('db_engine') != 'postgres':
        raise ValueError('the bundle does not name a PostgreSQL')
    # Every value checked as the settings are (1.0.57) before it goes into
    # config.json: they reach command lines, option files and pg_hba.conf.
    try:
        db = {k: check_setting(k, v) for k, v in db.items() if k in DB_KEYS}
        if name:
            name = check_setting('node_name', name)
    except BadSetting as e:
        raise ValueError('the bundle or the name will not do: %s' % e)
    key_hex = str(data.get('key') or '')
    if not re.match(r'^[0-9a-f]{64}\Z', key_hex):
        raise ValueError('the bundle holds no key')
    first = str(odict(data.get('peer')).get('name') or '').strip()
    if first and (name or node_name()).lower() == first.lower():
        # Not under the first node's own name (1.0.252; the replicated join since 1.0.249): one
        # heartbeat, one maintenance, its own settings - RADIUS bound to the first one's address.
        raise ValueError('this node would be called %s, as the first node is - give it a name of '
                         'its own' % first)
    got = db_try(db)
    if not got.get('reached'):
        raise ValueError('the database in the bundle cannot be reached from here: %s'
                         % pg_reach_why(got.get('trouble') or 'no answer', db.get('db_host'),
                                        db.get('db_port')))
    now = sealing_key()
    if now and now.hex() != key_hex and not even_if_data:
        # This node has a key of its own: whatever it sealed would be lost.
        store = HA_STORE.get('store')
        mine = 0
        if store and store.db.engine == 'sqlite':
            try:
                mine = int(store.db.value('SELECT COUNT(*) FROM tokens') or 0)
            except Exception:                           # noqa: BLE001
                mine = 0
        if mine:
            raise ValueError('this node holds %d token(s) of its own, sealed with another key; '
                             'joining replaces both its database and its key. Say so to go on '
                             '(--discard-local, or tick it on the page)' % mine)
    if now and now.hex() != key_hex:
        backup = sealing_key_path().with_name('secrets.key.before-join')
        write_replacing(backup, now.hex() + '\n', 0o600)
    write_replacing(sealing_key_path(), key_hex + '\n', 0o600)
    changes = {k: db.get(k) for k in DB_KEYS if k in db}
    if name:
        changes['node_name'] = name
    # One of a cluster of one shared database, said so (1.0.213): ha_mode stayed empty
    # and both nodes ran as two servers alone - no VIP, no "The other node" in the
    # firewall, nothing asked of the other. The other node's address with it.
    if not CONFIG.get('ha_mode'):
        changes['ha_mode'] = 'shared'
        peer = str(odict(data.get('peer')).get('address') or '').strip()
        if peer:
            changes['ha_peer'] = peer
            ha_joining_set([peer], by or 'join', 'the node this one joined')
    # The guard of root's actions as the cluster has it (1.0.248): only the replicated join took
    # it - a node joining a shared database acted as root on rows nobody signed.
    if data.get('db_guard'):
        changes['db_guard'] = 1
    write_file_settings(changes)
    if True:
        # The counts of before are of another database (1.0.248) - whether the cluster's guard is
        # on or only this node's (1.0.249: kept, the cluster's rows were refused as older ones).
        # The guard itself from the file, at the start: the running service still has the
        # database it joins away from.
        try:
            dbguard_forget_seen('joined a cluster of one shared database')
            if os.geteuid() == 0 and DBGUARD_FILE.exists():
                chown_to_service(DBGUARD_FILE, 0o600)
        except Exception:                               # noqa: BLE001
            pass
    keep_mark_putback('join')   # what the cluster kept of this node's machine, put back at the start
    return {'where': db_where(db), 'rows': got.get('rows'), 'peer': data.get('peer') or {},
            'message': 'this node joins the cluster: it starts again on %s' % db_where(db)}


# ---- the PostgreSQL side, as root on the machine it runs on ------------------------
def pg_local_admin(sql, secret=False):
    """A statement run as the postgres account on this machine (root only).
    The SQL goes in on standard input, never on the command line, where
    every process on the machine could read it; `secret` marks one that
    carries a password, which is then kept out of PostgreSQL's own log."""
    for runner in (['runuser', '-u', 'postgres', '--'], ['su', '-s', '/bin/sh', 'postgres', '-c']):
        if not shutil.which(runner[0]):
            continue
        if runner[0] == 'su':
            args = runner + ['psql -XAtq -v ON_ERROR_STOP=1 -f -']
        else:
            args = runner + ['psql', '-XAtq', '-v', 'ON_ERROR_STOP=1', '-f', '-']
        got = subprocess.run(args, capture_output=True, text=True, timeout=30,
                             input=pg_script(sql, secret))
        if got.returncode == 0:
            return got.stdout.strip()
        raise ValueError(scrub_secret((got.stderr or got.stdout).strip()[:300]) or 'psql failed')
    raise ValueError('neither runuser nor su is here')


PG_QUIET = "SET log_statement = 'none'; SET log_min_error_statement = 'panic';\n"


def pg_script(sql, secret=False):
    """The statement as psql reads it from its standard input - for one with
    a password in it, after switching the logging of statements off for the
    session, so the password lands in no log."""
    return (PG_QUIET if secret else '') + str(sql).rstrip().rstrip(';') + ';\n'


def shlex_quote(s):
    import shlex
    return shlex.quote(s)


def peer_address(text):
    """The other node's address - one address, never a range: ValueError
    otherwise."""
    said = str(text or '').strip()
    if not said:
        raise ValueError('the other node\'s address is needed')
    try:
        return ipaddress.ip_address(said)
    except ValueError:
        raise ValueError('%s is not an address (one address, not a range or a name)' % said)


def peer_net(text):
    """That address as the one-address network pg_hba.conf takes."""
    a = peer_address(text)
    return '%s/%d' % (a, 32 if a.version == 4 else 128)



class HbaError(OSError, ValueError):
    """pg_hba.conf not read or written as root (1.0.278) - said, not a traceback: the callers catch
    ValueError (the steps of a cluster) or OSError."""


def _hba_said(path, e):
    if isinstance(e, HbaError):
        return e
    if getattr(e, 'errno', None) == errno.ELOOP:
        return HbaError('%s is a link - root writes no file through a link: point hba_file at the real '
                        'file (ALTER SYSTEM SET hba_file = ...) and run this again' % path)
    return HbaError('%s: %s' % (path, e))


def pg_hba_read(path):
    try:
        return _pg_hba_read(path)
    except OSError as e:
        raise _hba_said(path, e)


def _pg_hba_read(path):
    """pg_hba.conf read as root (1.0.278): never through a link - the path is what PostgreSQL says,
    and the file is in the postgres account's own folder."""
    import stat as _stat
    fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_CLOEXEC', 0))
    try:
        st = os.fstat(fd)
        if not _stat.S_ISREG(st.st_mode):
            raise HbaError('%s is not a plain file' % path)
        with os.fdopen(fd, 'r') as fh:
            fd = None
            return fh.read()
    finally:
        if fd is not None:
            os.close(fd)


def pg_hba_write(path, text, keep=None):
    try:
        return _pg_hba_write(path, text, keep)
    except OSError as e:
        raise _hba_said(path, e)


def _pg_hba_write(path, text, keep=None):
    """pg_hba.conf written as root (1.0.278) the way root's helper writes the postgres account's
    files: never through a link, only over a plain file, a new file renamed into place with the old
    one's owner and mode (keep: a copy of the old one there first, written the same way). Written
    through a link, the postgres account could have had root put lines into any file of root's."""
    import stat as _stat
    path = str(path)
    st = os.lstat(path)
    if not _stat.S_ISREG(st.st_mode):
        raise HbaError('%s is not a plain file (a link?) - not written: point hba_file at the real file' % path)
    folder = os.path.dirname(path) or '.'
    for target, body in (([keep, pg_hba_read(path)],) if keep else ()) + (([path, text],)):
        fd, tmp = tempfile.mkstemp(prefix='.otp-hba-', dir=folder)
        try:
            with os.fdopen(fd, 'w') as fh:
                fh.write(body)
            os.chmod(tmp, _stat.S_IMODE(st.st_mode))
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:
                pass
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

def pg_open_to(peer, db_name, db_user):
    """PostgreSQL on this machine listening beyond localhost and letting the
    other node's address in for this one database and account. Returns what
    was done, in words."""
    pg_names_otps(None, db_name, db_user)
    # Both go into pg_hba.conf as root: a name with a space or a new line
    # in config.json wrote a line of its own there (1.0.139).
    for what, v in (('db_name', db_name), ('db_user', db_user)):
        if not DB_IDENT.fullmatch(str(v or '')):
            raise ValueError('%s is letters, digits and _ only, starting with a letter' % what)
    done = []
    listen = pg_local_admin('SHOW listen_addresses')
    if listen not in ('*', '0.0.0.0') and '*' not in listen.split(','):
        pg_local_admin("ALTER SYSTEM SET listen_addresses = '*'")
        done.append("listen_addresses = '*' (was %s) - takes effect at the next start" % listen)
    hba = pg_local_admin('SHOW hba_file')
    line = 'host    %s    %s    %s    scram-sha-256' % (db_name, db_user, peer_net(peer))
    try:
        text = pg_hba_read(hba)
    except OSError as e:
        raise ValueError('%s could not be read: %s' % (hba, e))
    if line not in text:
        # In front of whatever is there: pg_hba.conf is read top down, and a
        # "reject" or an "ident" line further up would win otherwise.
        pg_hba_write(hba, '# otp high availability: the other node (%s)\n%s\n%s'
                             % (datetime.now().strftime('%Y-%m-%d'), line, text))
        done.append('%s: %s' % (hba, line))
    pg_local_admin('SELECT pg_reload_conf()')
    return done


# ---------------------------------------------------------------------------
# Replicated: a PostgreSQL on each node, each replicating to the other (1.0.14)
# ---------------------------------------------------------------------------
# Each node opens only its own PostgreSQL, on this machine, and goes on alone
# when the other is gone. The two replicate both ways with PostgreSQL's own
# logical replication: a publication of every table on each (inserts, updates
# and deletes - never TRUNCATE, so that a node being rebuilt cannot empty the
# other), and on each a subscription to the other with `origin = none`, so
# that what came from the other is not sent back to it. PostgreSQL 16 or
# later on both.
#
# Rows made on both at once never collide: the numbering of every table goes
# up in twos, odd on node 1 and even on node 2.
#
# A node that was away comes back by itself: what it missed waited in its
# replication slot on the other (up to max_slot_wal_keep_size). A node that
# was lost - or reinstalled - is rebuilt from the living one: its tables
# emptied, every row copied over by the subscription, and the other node's
# subscription to it made afresh.

HA_PUB = 'otp_pub'
# Before 1.0.37 the program was called opt, and its replication objects so:
# a publication and subscriptions are renamed at the upgrade, a slot keeps
# its name until it is next made (a rebuild) - so both are looked for.
HA_PUB_OLD = 'opt_pub'
HA_SLOT_KEEP = '16GB'


def ha_sub_name(slot):
    """The subscription that brings node `slot`'s rows in (and its slot on
    node `slot`)."""
    return 'otp_from_%d' % int(slot)


def ha_sub_names(slot):
    return ['otp_from_%d' % int(slot), 'opt_from_%d' % int(slot)]


def ha_sub_here(db, slot):
    """The subscription for node `slot` as it is called in `db`."""
    for name in ha_sub_names(slot):
        if db.value(SUB_HERE_SQL, (name,)):
            return name
    return ha_sub_name(slot)


def pg_admin(sql, port=5432, db='postgres', secret=False):
    """A statement as the postgres account on this machine (root only). As
    pg_local_admin: the SQL on standard input, a `secret` one unlogged."""
    for runner in (['runuser', '-u', 'postgres', '--'], ['sudo', '-u', 'postgres']):
        if shutil.which(runner[0]):
            got = subprocess.run(runner + ['psql', '-XAtq', '-p', str(int(port)), '-d', db,
                                           '-v', 'ON_ERROR_STOP=1', '-f', '-'],
                                 capture_output=True, text=True, timeout=120,
                                 input=pg_script(sql, secret))
            if got.returncode == 0:
                return got.stdout.strip()
            raise ValueError(scrub_secret((got.stderr or got.stdout).strip()[:400])
                             or 'psql failed')
    raise ValueError('neither runuser nor sudo is on this machine')


def pg_local_running(port=5432):
    if db_agent_here():
        return db_agent_running()       # on a server of its own (1.0.289)
    try:
        return pg_admin('SELECT 1', port) == '1'
    except Exception:                                   # noqa: BLE001
        return False


def pg_install_local(major, say):
    """PostgreSQL `major` on this machine, installed, initialised and running."""
    if db_agent_here():
        # The agent first (1.0.289): away, it was said that PostgreSQL was not installed.
        try:
            db_agent_call('status', timeout=20)
        except ValueError as e:
            raise ValueError('%s - start it on the database server %s (systemctl start '
                             'otp-db-agent), then run this again' % (e, db_agent_db_host()))
        raise ValueError('PostgreSQL does not answer on the database server %s (its agent does): '
                         'install it there (install.sh --db-server postgres) and start it'
                         % db_agent_db_host())
    if shutil.which('dnf'):
        say('installing PostgreSQL %s (dnf)' % major)
        subprocess.run(['dnf', '-y', 'module', 'reset', 'postgresql'], capture_output=True)
        subprocess.run(['dnf', '-y', 'module', 'enable', 'postgresql:%s' % major],
                       capture_output=True)
        got = subprocess.run(['dnf', '-y', 'install', 'postgresql-server', 'postgresql',
                              'postgresql-contrib'], capture_output=True, text=True)
        if got.returncode != 0:
            raise ValueError('dnf could not install PostgreSQL %s: %s'
                             % (major, (got.stderr or got.stdout).strip()[-300:]))
        if not Path('/var/lib/pgsql/data/PG_VERSION').exists():
            subprocess.run(['postgresql-setup', '--initdb'], capture_output=True)
        subprocess.run(['systemctl', 'enable', '--now', 'postgresql'], capture_output=True)
    elif shutil.which('apt-get'):
        say('installing PostgreSQL %s (apt)' % major)
        got = subprocess.run(['apt-get', 'install', '-y', 'postgresql-%s' % major,
                              'postgresql-client-%s' % major], capture_output=True, text=True)
        if got.returncode != 0:
            got = subprocess.run(['apt-get', 'install', '-y', 'postgresql'],
                                 capture_output=True, text=True)
        if got.returncode != 0:
            raise ValueError('apt could not install PostgreSQL: %s'
                             % (got.stderr or got.stdout).strip()[-300:])
    else:
        raise ValueError('install PostgreSQL %s on this machine first' % major)
    for _ in range(30):
        if pg_local_running():
            return
        time.sleep(1)
    raise ValueError('PostgreSQL was installed but does not answer')


def pg_restart_local(port=5432):
    if db_agent_here():
        db_agent_restart()              # through the agent of its server (1.0.289)
        return
    unit = tune_restart_unit()
    if unit:
        subprocess.run(['systemctl', 'restart', unit], capture_output=True)
    elif shutil.which('pg_lsclusters'):
        for line in subprocess.run(['pg_lsclusters', '-h'], capture_output=True,
                                   text=True).stdout.splitlines():
            f = line.split()
            if len(f) >= 3 and f[2] == str(port):
                subprocess.run(['pg_ctlcluster', f[0], f[1], 'restart'], capture_output=True)
    else:
        raise ValueError('PostgreSQL could not be restarted: no service of it was found')
    for _ in range(60):
        if pg_local_running(port):
            return
        time.sleep(1)
    raise ValueError('PostgreSQL did not come back after its restart')


def pg_names_otps(port, name, user):
    """Refused unless `name` / `user` are otp's own (1.0.249, as the root helper since 1.0.248):
    config.json is the otp account's to write, and root's --ha-setup gave the role postgres a
    password it chose and let it in from the network."""
    for v in (name, user):
        if str(v or '').lower() in ('all', 'sameuser', 'samerole', 'samegroup', 'replication'):
            raise ValueError('%s is a word of pg_hba.conf, not otp\'s database or account' % v)
    if str(name or '').lower() in ('postgres', 'template0', 'template1') or \
            str(user or '').lower() == 'postgres':
        raise ValueError('%s / %s is PostgreSQL\'s own, not otp\'s database and account' % (name, user))
    if port is not None:
        try:
            sup = pg_admin("SELECT rolsuper FROM pg_roles WHERE rolname = '%s'"
                           % str(user).replace("'", "''"), port)
        except Exception:                               # noqa: BLE001
            sup = ''
        if str(sup).strip() == 't':
            raise ValueError('%s is a superuser of PostgreSQL - not otp\'s account' % user)


def pg_prepare_local(port, peer, name, user, password, say, own_address=''):
    """PostgreSQL on this machine ready to replicate with `peer`: logical
    WAL, listening on the network, the peer let in, the account able to
    replicate and to subscribe, the database there. True when it has to be
    restarted for it."""
    if db_agent_here():
        # The same on a server of its own, by its agent (1.0.289).
        return db_agent_prepare(peer, name, user, password, say,
                                extra=[own_address] if own_address else ())
    pg_names_otps(port, name, user)
    major = int(pg_admin('SHOW server_version_num', port)) // 10000
    if major < 16:
        raise ValueError('PostgreSQL %d is here; replicating both ways needs 16 or later '
                         '(dnf module enable postgresql:16, then upgrade it)' % major)
    restart = False
    for key, want in (('wal_level', 'logical'), ('listen_addresses', '*'),
                      ('max_slot_wal_keep_size', HA_SLOT_KEEP)):
        now = pg_admin('SHOW %s' % key, port)
        if key == 'max_slot_wal_keep_size' and now not in ('-1',) and now.upper() == want:
            continue
        if now != want:
            pg_admin("ALTER SYSTEM SET %s = '%s'" % (key, want), port)
            say('%s = %s (was %s)' % (key, want, now))
            if key != 'max_slot_wal_keep_size':
                restart = True
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,62}', user) or \
            not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,62}', name):
        raise ValueError('the database and its account are letters, digits and _')
    lit = "'%s'" % str(password).replace("'", "''")
    if pg_admin("SELECT 1 FROM pg_roles WHERE rolname = '%s'" % user, port) != '1':
        pg_admin('CREATE ROLE %s LOGIN PASSWORD %s' % (user, lit), port, secret=True)
        say('the account %s was made' % user)
    else:
        pg_admin('ALTER ROLE %s LOGIN PASSWORD %s' % (user, lit), port, secret=True)
    pg_admin('ALTER ROLE %s REPLICATION' % user, port)
    pg_admin('GRANT pg_create_subscription TO %s' % user, port)
    if pg_admin("SELECT 1 FROM pg_database WHERE datname = '%s'" % name, port) != '1':
        # UTF-8 whatever the cluster was made with: one made under LANG=C is
        # SQL_ASCII, and every name with an accent would come back unreadable.
        pg_admin("CREATE DATABASE %s OWNER %s ENCODING 'UTF8' TEMPLATE template0 "
                 "LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8'" % (name, user), port)
        say('the database %s was made' % name)
    pg_admin('GRANT CREATE ON DATABASE %s TO %s' % (name, user), port)
    hba = pg_admin('SHOW hba_file', port)
    text = pg_hba_read(hba)
    added = []
    # This node's own address too (1.0.212): before the other node is told to take
    # this one's rows, that subscription's connection - to this address - is tried
    # from here, and without a line of its own PostgreSQL turned this machine away
    # from itself ("no pg_hba.conf entry for host <own address>"); the join stopped
    # with one direction of the replication only.
    own = []
    for a in (own_address, CONFIG.get('ha_address'), node_address()):
        try:
            if a:
                own.append(str(plain_ip(str(a).split('/')[0], 'address')))
        except ValueError:
            pass
    for who in sorted(set(([peer] if peer else []) + ['127.0.0.1'] + own)):
        line = 'host    %s    %s    %s    scram-sha-256' % (name, user, peer_net(who))
        # Taken over TLS only already (1.0.104): no plain line put back in front.
        if line not in text and ('hostssl' + line[4:]) not in text:
            added.append(line)
    if added:
        # In front of whatever is there: pg_hba.conf is read top down, and a
        # "reject" or an "ident" line further up would win otherwise.
        pg_hba_write(hba, '# otp high availability (%s)\n%s\n%s'
                             % (datetime.now().strftime('%Y-%m-%d'), '\n'.join(added), text))
        say('%s: %s' % (hba, '; '.join(added)))
    pg_admin('SELECT pg_reload_conf()', port)
    return restart, major


def pg_publication(port, name):
    if db_agent_here():
        db_agent_publication(name)      # FOR ALL TABLES needs a superuser: the agent's (1.0.289)
        return
    if pg_admin("SELECT 1 FROM pg_publication WHERE pubname = '%s'" % HA_PUB_OLD, port, name) == '1':
        pg_admin('ALTER PUBLICATION %s RENAME TO %s' % (HA_PUB_OLD, HA_PUB), port, name)
    if pg_admin("SELECT 1 FROM pg_publication WHERE pubname = '%s'" % HA_PUB, port, name) != '1':
        pg_admin("CREATE PUBLICATION %s FOR ALL TABLES WITH (publish = 'insert, update, delete')"
                 % HA_PUB, port, name)


def ha_conninfo(host, port, name, user, password):
    def q(v):
        return "'%s'" % str(v).replace('\\', '\\\\').replace("'", "\\'")
    tls = ''
    mode, ca = ha_link_tls()
    if mode:
        # The other node's link encrypted as the database's own is (1.0.33),
        # or as its own setting says (1.0.104).
        tls = ' sslmode=%s' % q(mode)
        if ca:
            tls += ' sslrootcert=%s' % q(ca)
    return 'host=%s port=%d dbname=%s user=%s password=%s connect_timeout=10%s' % (
        q(host), int(port), q(name), q(user), q(password), tls)


def ha_conninfo_self(port, name, user, password):
    """This node's own database over 127.0.0.1 (1.0.370): what the other node's subscription to it
    is tried with from here - the account's password and the database, not the way to it."""
    def q(v):
        return "'%s'" % str(v).replace('\\', '\\\\').replace("'", "\\'")
    return 'host=127.0.0.1 port=%d dbname=%s user=%s password=%s sslmode=prefer' % (
        int(port), q(name), q(user), q(password))


def ha_drop_sub(db, sub):
    """A subscription taken away without asking the other side for its slot
    (which may be gone with a lost node) - under its name now or before."""
    names = ha_sub_names(sub.rsplit('_', 1)[1]) if sub[:9] in ('otp_from_', 'opt_from_') \
        else [sub]
    for one in names:
        if db.value(SUB_HERE_SQL, (one,)):
            db.run('ALTER SUBSCRIPTION %s DISABLE' % one)
            db.run('ALTER SUBSCRIPTION %s SET (slot_name = NONE)' % one)
            db.run('DROP SUBSCRIPTION %s' % one)


def ha_drop_slot(db, slot_name):
    if slot_name[:9] in ('otp_from_', 'opt_from_'):
        gone = False
        for one in ha_sub_names(slot_name.rsplit('_', 1)[1]):
            gone = _ha_drop_slot(db, one) or gone
        return gone
    return _ha_drop_slot(db, slot_name)


def _ha_drop_slot(db, slot_name):
    # This database's only (1.0.170): the catalog is the server's, and a slot
    # of the same name may be another database's - in use by it.
    got = db.row('SELECT active, active_pid FROM pg_replication_slots WHERE slot_name = ? '
                 'AND database = current_database()', (slot_name,))
    if not got:
        return False
    if got.get('active') and got.get('active_pid'):
        db.value('SELECT pg_terminate_backend(?)', (int(got['active_pid']),))
        time.sleep(1)
    db.value('SELECT pg_drop_replication_slot(?)', (slot_name,))
    return True


def ha_sequences(db, slot):
    """Every table numbered in twos: odd on node 1, even on node 2."""
    slot = int(slot)
    for table in TABLES:
        if table in ('meta', 'settings'):
            continue                    # keyed by name, not numbered
        seq = db.value("SELECT pg_get_serial_sequence(?, 'id')", (table,))
        if not seq:
            continue
        top = int(db.value('SELECT COALESCE(MAX(id), 0) FROM %s' % table) or 0)
        start = top + 1
        while start % 2 != slot % 2:
            start += 1
        db.run('ALTER SEQUENCE %s INCREMENT BY 2' % seq)
        # The next nextval() is `start`.
        db.value('SELECT setval(?, ?, false)', (seq, start))


def ha_sequences_check(db, slot):
    """Every hour, and once at start (1.0.59): a table whose next number is
    not above every row in it - rows put back on the other node, a database
    restored from an older snapshot - would hand out a number the other
    node already has, and replication stops on it. Moved past them, on this
    node's side of odd and even."""
    fixed = []
    for table in TABLES:
        if table in ('meta', 'settings'):
            continue
        seq = db.value("SELECT pg_get_serial_sequence(?, 'id')", (table,))
        if not seq:
            continue
        st = db.row('SELECT last_value, is_called FROM %s' % seq)
        inc = int(db.value('SELECT increment_by FROM pg_sequences WHERE '
                           "schemaname || '.' || sequencename = ? OR sequencename = ?",
                           (seq, seq.split('.')[-1])) or 1)
        nxt = int(st['last_value']) + (inc if st['is_called'] else 0)
        top = int(db.value('SELECT COALESCE(MAX(id), 0) FROM %s' % table) or 0)
        if nxt > top and inc == 2 and nxt % 2 == int(slot) % 2:
            continue
        if inc == 2 and nxt % 2 == int(slot) % 2:
            # (1.0.61) Only behind the other node's rows - the usual thing where one
            # node takes more of the traffic, and harmless: moved past them
            # quietly, so no number of its own can ever meet a row put back.
            start = top + 1 + ((int(slot) - top - 1) % 2)
            db.value('SELECT setval(?, ?, false)', (seq, start))
            continue
        start = top + 1
        while start % 2 != int(slot) % 2:
            start += 1
        db.run('ALTER SEQUENCE %s INCREMENT BY 2' % seq)
        db.value('SELECT setval(?, ?, false)', (seq, max(start, nxt if nxt % 2 == int(slot) % 2
                                                      else start)))
        fixed.append(table)
    if fixed:
        log('the numbering of %s was behind the rows in it, or on the other node\'s side: '
            'moved on' % ', '.join(fixed), 'warn')
    return fixed


def ha_wait_copied(db, sub, say, seconds=3600):
    t0 = time.time()
    while time.time() - t0 < seconds:
        left = db.rows("SELECT c.relname AS t, r.srsubstate AS s FROM pg_subscription_rel r "
                       "JOIN pg_subscription s ON s.oid = r.srsubid "
                       "JOIN pg_class c ON c.oid = r.srrelid WHERE s.subname = ? "
                       "AND r.srsubstate <> 'r'", (sub,))
        if not left and db.value('SELECT COUNT(*) FROM pg_subscription_rel r JOIN '
                                 'pg_subscription s ON s.oid = r.srsubid WHERE s.subname = ?',
                                 (sub,)):
            return True
        say('copying: %s still to come' % ', '.join(sorted(x['t'] for x in left)[:6]))
        time.sleep(2)
    raise ValueError('the copy from the other node did not finish in %d s' % seconds)


def ha_subscribe(db, sub, conninfo, copy_data, probe=None):
    """A subscription made on `db`. The statement carries the password of
    the account in its conninfo, so it is kept out of PostgreSQL's log for
    the session, and out of any error that comes back. `probe` (1.0.370): the
    connection tried first, when the subscription is the other node's - made
    there, it connects from there, never from here."""
    # Tried from here first (1.0.44): the SETs below need a superuser, which
    # the otp account is not, so a CREATE SUBSCRIPTION that fails - the
    # other node unreachable, a wrong password - would be written to
    # PostgreSQL's log with the password in it. What fails here is never
    # sent.
    try:
        import psycopg2
        c = psycopg2.connect((probe or conninfo) + ' connect_timeout=10')
        c.close()
    except ImportError:
        pass
    except Exception as e:                              # noqa: BLE001
        said = scrub_secret(' '.join(str(e).split())[:400])
        # This node's own database tried for the other node's subscription (1.0.370): only the
        # account's password and the database count - how this machine reaches itself does not
        # say how the other one will.
        if probe and not re.search(r'password authentication failed|does not exist|'
                                   r'role .* is not permitted', said, re.I):
            said = ''
        if said:
            why = pg_reach_why(said)
            raise ValueError('the %s database cannot be reached%s, so the subscription %s was not '
                             'made: %s%s' % ('this node\'s own' if probe else 'other node\'s',
                                             '' if probe else ' from here', sub, said,
                                             '' if why == said else ' - ' + why))
    for quiet in ("SET log_statement = 'none'", "SET log_min_error_statement = 'panic'"):
        try:
            db.run(quiet)
        except Exception:                               # noqa: BLE001
            pass                                        # not a superuser: logged as usual
    try:
        db.run(RawSql("CREATE SUBSCRIPTION %s CONNECTION '%s' PUBLICATION %s WITH (copy_data = %s, "
                      "origin = none)" % (sub, conninfo.replace("'", "''"), HA_PUB,
                                          'true' if copy_data else 'false')))
    except Exception as e:                              # noqa: BLE001
        raise ValueError('the subscription %s could not be made: %s'
                         % (sub, scrub_secret(str(e).split('\n')[0][:300])))
    finally:
        for back in ('RESET log_statement', 'RESET log_min_error_statement'):
            try:
                db.run(back)
            except Exception:                           # noqa: BLE001
                pass


HA_REBUILD_FAILED_WHY = ('a rebuild from the other node failed half way - its tables are '
                         'not whole: rebuild it again (Settings → High availability)')


def ha_rebuild(local, remote, *args):
    """Never two at once (1.0.59): both nodes rebuilding from each other
    emptied both. The same lock is taken in both databases - the other
    node's rebuild holds it in its own and in this one."""
    held = []
    try:
        for db in (local, remote):
            if not db.value('SELECT pg_try_advisory_lock(?)', (HA_REBUILD_LOCK,)):
                raise ValueError('a rebuild is running already (on this node or the other one)')
            held.append(db)
        return _ha_rebuild(local, remote, *args)
    finally:
        for db in held:
            try:
                db.value('SELECT pg_advisory_unlock(?)', (HA_REBUILD_LOCK,))
            except Exception:                           # noqa: BLE001
                pass


def _ha_rebuild(local, remote, my_slot, peer_slot, my_host, my_port, peer_host, peer_port,
                name, user, password, say):
    """This node rebuilt from the other: both subscriptions made afresh, this
    node's tables emptied and every row copied over. What this node held is
    replaced by what the other holds."""
    mine_on_peer = ha_sub_name(my_slot)       # on the peer: brings my rows to it
    theirs_here = ha_sub_name(peer_slot)      # here: brings the peer's rows to me
    # Out of service first (1.0.225), and the sign-ins in hand let finish: answered between
    # the other node no longer taking rows and the flag, a code used here was never known
    # there - let in again on the other node - and a request reading the emptied table was
    # refused as having no token.
    HA_REBUILDER[0] = threading.get_ident()
    HA_REBUILDING.set()
    MAINT_CACHE['at'] = 0
    time.sleep(3)
    # The codes used up here kept (1.0.225): replication paused or broken - the usual reason
    # for a rebuild - the rows of this node alone were emptied with the rest, and a recovery
    # code used here was good again on both nodes.
    try:
        kept_once = local.rows('SELECT k, node, ts FROM token_once')
    except Exception:                                   # noqa: BLE001
        kept_once = []
    try:
        say('the other node stops taking rows from this one')
        ha_drop_sub(remote, mine_on_peer)
        ha_drop_slot(local, mine_on_peer)
        say('this node stops taking rows from the other')
        ha_drop_sub(local, theirs_here)
        ha_drop_slot(remote, theirs_here)
        say('this node\'s tables emptied')
        local.make_tables()
    except BaseException:
        HA_REBUILDER[0] = None          # nothing emptied yet: back in service
        HA_REBUILDING.clear()
        MAINT_CACHE['at'] = 0
        raise
    # Nothing written here while the rows come over (1.0.44): the heartbeat
    # and the job's own progress wrote rows the copy then met again, and it
    # stopped on a duplicate key for good.
    HA_REBUILDER[0] = threading.get_ident()    # before the flag (1.0.59)
    HA_REBUILDING.set()
    done = False
    try:
        local.run('TRUNCATE %s RESTART IDENTITY' % ', '.join(TABLES))
        say('every row copied from the other node')
        ha_subscribe(local, theirs_here, ha_conninfo(peer_host, peer_port, name, user, password),
                     copy_data=True)
        ha_wait_copied(local, theirs_here, say)
        ha_sequences(local, my_slot)
        # The other node's subscription - and with it the point it starts
        # from - made before this node writes anything again (1.0.57): what
        # was written in between never went over.
        say('the other node takes this one\'s rows from now on')
        ha_subscribe(remote, mine_on_peer, ha_conninfo(my_host, my_port, name, user, password),
                     copy_data=False, probe=ha_conninfo_self(my_port, name, user, password))
        if kept_once:
            # Written after the other node takes this one's rows again: they reach it too.
            sql = 'INSERT INTO token_once (k, node, ts) VALUES (?, ?, ?) ON CONFLICT DO NOTHING'
            for r in kept_once:
                try:
                    local.run(sql, (r['k'], r['node'], r['ts']))
                except Exception:                       # noqa: BLE001
                    pass
            say('the codes used up on this node kept')
        done = True
    finally:
        # Odd or even again whatever happened (1.0.57): RESTART IDENTITY
        # left them at 1 with the other node's numbering.
        try:
            ha_sequences(local, my_slot)
        except Exception as e:                          # noqa: BLE001
            log('the numbering could not be set again: %s' % e, 'warn')
        # Failed after its tables were emptied (1.0.94): the node stays out of
        # service, not back answering every person "no such token" with
        # nothing replicating - until a rebuild goes through. Written before the
        # flag is cleared (1.0.255): after it, RADIUS answered from the emptied
        # tables until the row was in - by this thread, the one the write guard
        # lets through while the flag is up.
        store = HA_STORE.get('store')
        failed_row = None
        if store is not None and not done:
            try:
                failed_row = maintenance_set(store, True, HA_REBUILD_FAILED_WHY, 'the rebuild')
                MAINT_CACHE['row'] = failed_row     # what RADIUS reads at once once the flag is down
                MAINT_CACHE['at'] = time.monotonic()
            except Exception as e:                      # noqa: BLE001
                log('maintenance after the rebuild could not be written: %s' % e, 'error')
        if done:
            try:
                revert_rebuilt(local)                           # 1.0.362
            except Exception as e:                      # noqa: BLE001
                log('the heartbeat\'s chain after the rebuild: %s' % e, 'warn')
            try:
                revert_reset('rebuilt from the other node')     # 1.0.360
            except Exception:                           # noqa: BLE001
                pass
        HA_REBUILDER[0] = None
        HA_REBUILDING.clear()
        if store is not None:
            try:
                if failed_row is not None:
                    # Its event was not written with the flag up (add_event writes none then).
                    store.add_event('starting and stopping', '%s: in maintenance - %s' % (
                        node_name(), HA_REBUILD_FAILED_WHY), 'warn', who='the rebuild')
                elif done:
                    row = maintenance_row(store)
                    if row.get('on') and row.get('why') == HA_REBUILD_FAILED_WHY:
                        maintenance_set(store, False, '', 'the rebuild')
            except Exception as e:                      # noqa: BLE001
                log('maintenance after the rebuild could not be written: %s' % e, 'error')
    rows = sum(int(local.value('SELECT COUNT(*) FROM %s' % t) or 0) for t in TABLES)
    return {'rows': rows}


def ha_repl_state(store):
    """Both directions, as this node's PostgreSQL sees them."""
    db = store.db
    out = {'mode': CONFIG.get('ha_mode') or '', 'slot': CONFIG.get('ha_slot') or 0,
           'peer': CONFIG.get('ha_peer') or '', 'incoming': [], 'outgoing': []}
    if out['mode'] != 'replicated' or db.engine != 'postgres':
        return out
    try:
        for r in db.rows(
                'SELECT s.subname AS name, s.subenabled AS enabled, st.pid AS pid, '
                'EXTRACT(EPOCH FROM st.last_msg_receipt_time) AS last_msg, '
                'EXTRACT(EPOCH FROM st.latest_end_time) AS latest_end, '
                'COALESCE(ss.apply_error_count, 0) AS apply_errors, '
                'COALESCE(ss.sync_error_count, 0) AS sync_errors '
                'FROM pg_subscription s LEFT JOIN pg_stat_subscription st '
                'ON st.subid = s.oid AND st.relid IS NULL '
                'LEFT JOIN pg_stat_subscription_stats ss ON ss.subid = s.oid '
                # Only this database's (1.0.57): the catalog is the server's.
                'WHERE s.subdbid = (SELECT oid FROM pg_database WHERE datname = '
                'current_database())'):
            r['running'] = bool(r.get('pid'))
            out['incoming'].append(r)
        for r in db.rows(
                "SELECT slot_name AS name, active, wal_status, "
                "pg_wal_lsn_diff(pg_current_wal_lsn(), confirmed_flush_lsn) AS behind "
                "FROM pg_replication_slots WHERE slot_name LIKE 'o__!_from!_%' ESCAPE '!' "
                "AND database = current_database()"):
            r['behind'] = int(fnum(r.get('behind')))
            out['outgoing'].append(r)
    except Exception as e:                              # noqa: BLE001
        out['trouble'] = str(e).split('\n')[0][:300]
    healthy = bool(out['incoming']) and all(x['enabled'] and x['running'] for x in
                                            out['incoming']) and bool(out['outgoing']) and \
        all(x['wal_status'] not in ('lost',) for x in out['outgoing'])
    # What goes out and is not taken (1.0.370): counted after a grace - the other node restarting is
    # not it - and a slot PostgreSQL itself cannot read from is broken, whatever the rest says.
    stalled = []
    # The other node by its name in what is said (1.0.370): "rebuild 192.168.42.33" reads worse.
    try:
        out['peer_name'] = next((n['name'] for n in ha_nodes(store) if not n.get('me')), '') or out['peer']
    except Exception:                                   # noqa: BLE001
        out['peer_name'] = out['peer']
    try:
        now_m = time.monotonic()
        broken = repl_broken_known(store)
        for x in out['outgoing']:
            nm = x.get('name') or ''
            if x.get('active'):
                REPL_IDLE.pop(nm, None)
            elif not out.get('trouble'):
                REPL_IDLE.setdefault(nm, now_m)
            x['idle_s'] = int(now_m - REPL_IDLE[nm]) if nm in REPL_IDLE else 0
            if broken.get(nm):
                x['broken'] = broken[nm]
                stalled.append({'dir': 'out', 'name': nm, 'broken': True,
                                'words': 'what this node writes cannot be read for %s: %s'
                                         % (out['peer_name'] or 'the other node', broken[nm].get('why') or '')})
            elif x['idle_s'] >= REPL_IDLE_GRACE_S:
                stalled.append({'dir': 'out', 'name': nm,
                                'words': '%s has not taken what this node writes for %s'
                                         % (out['peer_name'] or 'the other node', human_span(x['idle_s']))})
        for x in out['incoming']:
            nm = x.get('name') or ''
            if broken.get(nm):
                x['broken'] = broken[nm]
            # broken, it is stalled though its worker runs a moment every few seconds (1.0.372)
            if broken.get(nm) or not (x.get('enabled') and x.get('running')):
                stalled.append({'dir': 'in', 'name': nm, 'broken': bool(broken.get(nm)),
                                'words': ('what %s writes does not come here: %s' % (
                                    out['peer_name'] or 'the other node', broken[nm].get('why') or ''))
                                if broken.get(nm) else
                                ('what %s writes does not come here (%s)' % (
                                    out['peer_name'] or 'the other node',
                                    'paused' if not x.get('enabled') else 'not running'))})
    except Exception:                                   # noqa: BLE001
        pass
    out['stalled'] = stalled
    out['broken'] = [x for x in stalled if x.get('broken')]
    out['healthy'] = healthy and not stalled
    out['lost'] = any(x.get('wal_status') == 'lost' for x in out['outgoing'])
    return out


# ---- a slot not taken, and one PostgreSQL cannot read from (1.0.370) ------------------------------
REPL_IDLE = {}                    # slot: when it was first seen not taken (monotonic), this process
REPL_IDLE_GRACE_S = int(os.environ.get('OTP_REPL_IDLE_GRACE_S') or 180)
REPL_PROBE_EVERY_S = int(os.environ.get('OTP_REPL_PROBE_EVERY_S') or 600)
REPL_PROBE = {'at': {}, 'last': 0.0}
REPL_BROKEN = {}                  # slot: {'slot', 'at', 'why', 'publisher', 'subscriber'} - found here
# What PostgreSQL says when the write-ahead log a slot stands in is gone or cannot be read: nothing
# but a rebuild of the node that takes from it ends it.
REPL_BROKEN_RE = re.compile(
    r'could not find record (?:while sending logically-decoded data|for logical decoding)|invalid record length at|'
    r'invalid magic number|incorrect resource manager data checksum|invalid resource manager ID|'
    r'record with incorrect prev-link|unexpected pageaddr|contrecord is requested|'
    r'requested WAL segment \S+ has already been removed|could not read from (?:log segment|file)|'
    r'can no longer get changes from replication slot|cannot read from logical replication slot',
    re.I)


def repl_broken_known(store=None):
    """The broken slots known here: found by this node (its own slots), or said by the other node in
    its health row (1.0.370) - the subscription here takes from a slot there."""
    out = {k: dict(v) for k, v in REPL_BROKEN.items()}
    if store is None:
        return out
    try:
        me = node_name()
        for nm, b in REPL_BROKEN_FAR.items():
            if nm not in out and time.time() - fnum(b.get('read_at')) < 900:
                out[nm] = dict(b)
        for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
            if r['k'] == 'host:health:' + me and REPL_PROBE['last']:
                continue                # the daemon: its own word is REPL_BROKEN, fresher
            row = json_obj(r.get('v')) or {}
            for nm, b in (odict(row.get('repl_broken')) or {}).items():
                if isinstance(b, dict) and nm not in out:
                    out[nm] = dict(b)
    except Exception:                                   # noqa: BLE001
        pass
    return out


def repl_slot_probe(store, force=False):
    """This node's slots looked at, every minute at most (the daemon's loop): one not taken for
    REPL_IDLE_GRACE_S, with the other node alive, has its first change read - peeked, so nothing is
    moved on - every REPL_PROBE_EVERY_S. PostgreSQL refusing it with one of REPL_BROKEN_RE makes it
    broken; read, or taken again, makes it well. Returns REPL_BROKEN."""
    if CONFIG.get('ha_mode') != 'replicated' or store.db.engine != 'postgres':
        return REPL_BROKEN
    now_m = time.monotonic()
    if not force and now_m - REPL_PROBE['last'] < 60:
        return REPL_BROKEN
    REPL_PROBE['last'] = now_m
    rows = store.db.rows("SELECT slot_name AS name, active, wal_status, "
                         "confirmed_flush_lsn::text AS flushed FROM pg_replication_slots "
                         "WHERE slot_name LIKE 'o__!_from!_%' ESCAPE '!' "
                         "AND database = current_database()")
    names = set()
    peer = (CONFIG.get('ha_peer') or '')
    try:
        others = [n for n in ha_nodes(store) if not n.get('me')]
    except Exception:                                   # noqa: BLE001
        others = []
    alive = any(n.get('alive') for n in others)
    peer_name = (others[0].get('name') if others else '') or peer or 'the other node'
    for r in rows:
        nm = r['name']
        names.add(nm)
        if r.get('active'):
            REPL_IDLE.pop(nm, None)
            # A broken slot is taken a moment every few seconds - the other node's worker tries
            # again and fails at the same record (1.0.372): well only once it moved on from there.
            if nm in REPL_BROKEN and str(r.get('flushed') or '') != \
                    str(REPL_BROKEN[nm].get('flushed') or ''):
                repl_broken_clear(store, nm, 'taken again')
            continue
        REPL_IDLE.setdefault(nm, now_m)
        if not force and now_m - REPL_IDLE[nm] < REPL_IDLE_GRACE_S:
            continue
        if not force and now_m - REPL_PROBE['at'].get(nm, -1e12) < REPL_PROBE_EVERY_S:
            continue
        if not alive and not force:
            continue                    # nobody there to take it: not taken is no wonder
        REPL_PROBE['at'][nm] = now_m
        err = ''
        try:
            # Read through, from where the other stands up to 64 MB on: stopped at the first change
            # (upto_nchanges 1) it never reached the record the storage lost, and said all was well.
            store.db.value("SELECT count(*) FROM pg_logical_slot_peek_binary_changes(?, "
                           "(SELECT LEAST(pg_current_wal_lsn(), restart_lsn + 67108864) "
                           "FROM pg_replication_slots WHERE slot_name = ?), NULL, "
                           "'proto_version', '1', 'publication_names', ?)", (nm, nm, HA_PUB))
        except Exception as e:                          # noqa: BLE001
            err = ' '.join(str(e).split())[:400]
        if err and REPL_BROKEN_RE.search(err):
            repl_broken_set(store, nm, scrub_secret(err), peer_name, r.get('flushed'))
        elif not err and nm in REPL_BROKEN:
            repl_broken_clear(store, nm, 'read again')
    for nm in [k for k in REPL_BROKEN if k not in names]:
        repl_broken_clear(store, nm, 'the slot is gone (made afresh)')
    try:
        repl_far_look(store)
    except Exception:                                   # noqa: BLE001
        pass
    return REPL_BROKEN


REPL_BROKEN_FAR = {}              # subscription: what the other node found, read from its database
REPL_FAR = {'at': -1e12}


def repl_far_look(store, force=False):
    """What comes in does not go for REPL_IDLE_GRACE_S (1.0.370): the other node's health row read
    from its own database - replication from it is what does not bring it - every 2 min at most."""
    inc = store.db.rows('SELECT s.subname AS name, st.pid AS pid FROM pg_subscription s '
                        'LEFT JOIN pg_stat_subscription st ON st.subid = s.oid AND st.relid IS NULL '
                        'WHERE s.subdbid = (SELECT oid FROM pg_database WHERE datname = current_database())')
    now_m = time.monotonic()
    down = []
    for r in inc:
        k = 'in:' + r['name']
        if r.get('pid'):
            REPL_IDLE.pop(k, None)
            if r['name'] in REPL_BROKEN_FAR:
                # the worker is up a moment between its failures (1.0.372): what the other node
                # says is read again, not dropped because a pid was there this second
                down.append(r['name'])
        else:
            REPL_IDLE.setdefault(k, now_m)
            if force or now_m - REPL_IDLE[k] >= REPL_IDLE_GRACE_S:
                down.append(r['name'])
    if not down or (not force and now_m - REPL_FAR['at'] < 120):
        return REPL_BROKEN_FAR
    REPL_FAR['at'] = now_m
    far = ha_peer_db()
    try:
        far_rows = far.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'")
        for nm in down:
            REPL_BROKEN_FAR.pop(nm, None)               # as the other node says it now
        for r in far_rows:
            row = json_obj(r.get('v')) or {}
            for nm, b in (odict(row.get('repl_broken')) or {}).items():
                if nm in down and isinstance(b, dict):
                    REPL_BROKEN_FAR[nm] = dict(b, read_at=time.time())
    finally:
        far.close()
    for nm in list(REPL_BROKEN_FAR):
        if nm not in down:
            REPL_BROKEN_FAR.pop(nm, None)
    return REPL_BROKEN_FAR


# ---- the other node rebuilt from this one's pages (1.0.370) ------------------------------------
REBUILD_ASK_S = 180


def ha_rebuild_ask(store, by):
    """The other node asked to rebuild itself from this one: written straight into its database -
    the very replication that would bring it may be what does not go. It is taken there only when
    what comes into it does not go (ha_rebuild_serve)."""
    if CONFIG.get('ha_mode') != 'replicated':
        raise ValueError('this node does not replicate')
    others = [n for n in ha_nodes(store) if not n.get('me')]
    if not others:
        raise ValueError('there is no other node to rebuild')
    peer = others[0]['name']
    if not others[0].get('alive'):
        raise ValueError('%s has not been heard from - it cannot rebuild itself now; when it is back, '
                         'or on it: otp --ha-resync --yes' % peer)
    ident = '%d-%s' % (int(time.time()), secrets.token_hex(4))
    ask = {'by': str(by)[:100], 'from': node_name(), 'at': time.time(), 'ident': ident}
    far = ha_peer_db()
    try:
        far.run('INSERT INTO meta (k, v) VALUES (?, ?)',
                ('ha:rebuild:ask:%s:%s' % (peer, ident), json.dumps(ask)))
    finally:
        far.close()
    said = {'ident': ident, 'node': peer, 'state': 'asked', 'at': time.time(), 'by': by,
            'words': 'asked - %s takes it up within a few seconds' % peer}
    store.set_meta('ha:rebuild:said:' + ident, json.dumps(said))
    store.add_event('ha', '%s asked %s to rebuild itself from %s' % (by, peer, node_name()), 'warn', who=by)
    return said


def ha_rebuild_said(store):
    """The latest rebuild this node asked of the other, the last hour (for the pages)."""
    best = None
    try:
        for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 16) = 'ha:rebuild:said:'"):
            one = json_obj(r.get('v')) or {}
            if time.time() - fnum(one.get('at')) > 3600:
                continue
            if best is None or fnum(one.get('asked_at') or one.get('at')) > fnum(best.get('asked_at') or best.get('at')):
                best = one
    except Exception:                                   # noqa: BLE001
        return None
    return best


def _rebuild_tell(ident, said):
    """How the rebuild goes, written into the asking node's database (it is the other node)."""
    try:
        far = ha_peer_db()
    except Exception:                                   # noqa: BLE001
        return
    try:
        far.upsert('meta', 'k', {'k': 'ha:rebuild:said:' + ident, 'v': json.dumps(said, default=str)})
    except Exception:                                   # noqa: BLE001
        pass
    finally:
        try:
            far.close()
        except Exception:                               # noqa: BLE001
            pass


def ha_rebuild_serve(daemon):
    """A rebuild the other node asked of this one: taken once, fresh, and only when what comes in
    here does not go - a node that takes the other's rows as it should is not emptied on a word
    from the other's database."""
    store = daemon.store
    me = node_name()
    lo = 'ha:rebuild:ask:%s:' % me
    rows = [r for r in store.db.rows('SELECT k, v FROM meta WHERE substr(k, 1, %d) = ?' % len(lo), (lo,))
            if r['k'].startswith(lo)]
    for r in rows:
        store.drop_meta(r['k'])
        ask = json_obj(r.get('v')) or {}
        ident = str(ask.get('ident') or r['k'].rsplit(':', 1)[1])[:40]
        base = {'ident': ident, 'node': me, 'by': ask.get('by'), 'asked_at': fnum(ask.get('at'))}
        if time.time() - fnum(ask.get('at')) > REBUILD_ASK_S:
            # answered all the same (1.0.372): the page said "asked" for an hour
            _rebuild_tell(ident, dict(base, state='failed', at=time.time(),
                                      words='the ask came too late (the clocks of the nodes differ by '
                                            'minutes?) - ask again, or on %s: otp --ha-resync --yes' % me))
            continue
        rep = ha_repl_state(store)
        inc = rep.get('incoming') or []
        flowing = inc and all(x.get('enabled') and x.get('running') and not x.get('broken') for x in inc)
        if flowing:
            _rebuild_tell(ident, dict(base, state='refused', at=time.time(),
                                      words='%s takes the rows of %s as it should - not rebuilt on a word '
                                            'from there. If it is meant, rebuild it on its own pages.'
                                            % (me, ask.get('from') or 'the other node')))
            store.add_event('ha', 'a rebuild of %s asked by %s on %s was not done: what comes in from it '
                                  'goes as it should' % (me, ask.get('by'), ask.get('from')), 'warn')
            continue
        who = '%s on %s' % (ask.get('by') or '?', ask.get('from') or 'the other node')
        try:
            ha_resync_job(store, who)
        except ValueError as e:
            _rebuild_tell(ident, dict(base, state='failed', at=time.time(), words=str(e)[:300]))
            continue
        _rebuild_tell(ident, dict(base, state='running', at=time.time(), words='begun on %s' % me))

        def follow(ident=ident, base=base):
            last = None
            while True:
                time.sleep(2)
                j = dict(DB_JOB)
                said = dict(base, at=time.time(),
                            state='running' if j.get('running') else ('failed' if j.get('error') else 'done'),
                            done=int(j.get('done') or 0), whole=int(j.get('whole') or 0),
                            words=str(j.get('error') or j.get('says') or '')[:300])
                if said != last:
                    _rebuild_tell(ident, said)
                    last = said
                if not j.get('running'):
                    return
        threading.Thread(target=follow, name='rebuild-tell', daemon=True).start()


# ---- the data checksums of PostgreSQL (1.0.370) ------------------------------------------------
PG_SUMS = {'at': -1e12, 'v': None}


def pg_checksums_state(store):
    """Whether this node's PostgreSQL checks each page it reads against a checksum: a page the
    storage changed under it is said as an error instead of read as it is. Every 10 min at most."""
    if store.db.engine != 'postgres':
        return None
    if time.monotonic() - PG_SUMS['at'] < 600 and PG_SUMS['v']:
        return PG_SUMS['v']
    on = str(store.db.value('SHOW data_checksums') or '').strip().lower() == 'on'
    try:
        size = int(store.db.value('SELECT pg_database_size(current_database())') or 0)
    except Exception:                                   # noqa: BLE001
        size = 0
    try:
        fails = int(store.db.value('SELECT COALESCE(checksum_failures, 0) FROM pg_stat_database '
                                   'WHERE datname = current_database()') or 0)
    except Exception:                                   # noqa: BLE001
        fails = 0
    PG_SUMS.update(at=time.monotonic(), v={'on': on, 'size': size, 'failures': fails,
                                           'here': not db_agent_here(), 'at': time.time()})
    return PG_SUMS['v']


def repl_broken_set(store, slot, why, peer_name, flushed=None):
    first = slot not in REPL_BROKEN
    was = REPL_BROKEN.get(slot) or {}
    REPL_BROKEN[slot] = {'slot': slot, 'at': was.get('at') or time.time(),
                         'seen': time.time(), 'why': str(why)[:400], 'publisher': node_name(),
                         'subscriber': peer_name,
                         # where the other node stood when it was found: taken past it is well
                         'flushed': was.get('flushed') if was else (flushed or '')}
    if first:
        log('replication to %s is broken: %s' % (peer_name, why), 'error')
        try:
            store.add_event('ha', 'the replication from %s to %s is broken: PostgreSQL on %s cannot '
                                  'read its own log where %s stands (%s) - nothing comes over until '
                                  '%s is rebuilt from %s (Settings → High availability, or on %s: '
                                  'otp --ha-resync --yes)' % (
                                      node_name(), peer_name, node_name(), peer_name, why[:200],
                                      peer_name, node_name(), peer_name), 'bad')
        except Exception:                               # noqa: BLE001
            pass


def repl_broken_clear(store, slot, how):
    was = REPL_BROKEN.pop(slot, None)
    if was:
        log('replication to %s is well again (%s)' % (was.get('subscriber'), how), 'info')
        try:
            store.add_event('ha', 'the replication from %s to %s goes again (%s)' % (
                node_name(), was.get('subscriber') or '?', how), 'info')
        except Exception:                               # noqa: BLE001
            pass


def ha_peer_columns():
    """Columns of a later version added to the other node's tables too. True once none is
    missing there. The other node's RADIUS is answering: each ALTER waits only a moment
    for its table (1.0.255) - its 10 s held every sign-in there queued behind it; one not
    added is tried again (the start's thread a few times, then hourly)."""
    try:
        far = ha_peer_db()
    except Exception as e:                              # noqa: BLE001
        log('the other node\'s database could not be reached to add new columns: %s'
            % str(e).split('\n')[0][:200], 'warn')
        return False
    try:
        far.add_missing_columns(short_wait=True)
        return not getattr(far, 'columns_missing', False)
    except Exception as e:                              # noqa: BLE001
        log('new columns could not be added on the other node: %s' % e, 'warn')
        return False
    finally:
        try:
            far.close()
        except Exception:                               # noqa: BLE001
            pass


def ha_peer_columns_start(tries=5, gap_s=30):
    """The start's ha_peer_columns, tried again a few times (1.0.255): with the short wait
    for a table, one busy a moment no longer leaves replication to the other node stalled
    until the hourly try."""
    for i in range(max(1, int(tries))):
        if ha_peer_columns():
            return True
        if i + 1 < tries:
            time.sleep(gap_s)
    return False


# ---- used once, on either node (1.0.101) -------------------------------------
# A code's time step, a recovery code, an answered question: each is written
# as a row of its own in token_once, by this node under its own number, and
# never changed - so replication, which writes whole rows, cannot write an
# older copy over it. And with two replicating databases, a node that takes
# one also looks in the other node's database for that node's row, after
# writing its own: of two nodes asked for the same code at the same moment,
# at least one sees the other's row - so it is never let in twice. (One may
# refuse it when both see each other; the next code then goes through.)
ONCE_PEER = {'pool': [], 'made': 0, 'down_until': 0.0, 'said': 0.0, 'fails': 0, 'gen': 0}
ONCE_PEER_LOCK = threading.Lock()
ONCE_PEER_MOST = 4               # connections to the other node's database, at most
ONCE_KEEP_S = {'step': 3 * 86400, 'chal': 3 * 86400, 'scratch': 800 * 86400,
               'push': 3600,          # acme push's nonces (1.0.217), seen for 900 s
               'krb': 86400}          # Kerberos tickets of the pages (1.0.274), each node's 5 min apart


def once_node():
    return int(CONFIG.get('ha_slot') or 1) if CONFIG.get('ha_mode') == 'replicated' else 0


def once_key(kind, name, value):
    h = hashlib.sha256(('%s\n%s' % (norm_name(name), value)).encode('utf-8')).hexdigest()
    return '%s:%s' % (kind, h[:48])


def once_peer_forget():
    """The connections to the other node closed - its address or TLS changed."""
    with ONCE_PEER_LOCK:
        pool, ONCE_PEER['pool'] = ONCE_PEER['pool'], []
        ONCE_PEER['made'] = 0
        ONCE_PEER['gen'] += 1           # one out on a question now is not taken back (1.0.206)
        ONCE_PEER['down_until'] = 0.0
        ONCE_PEER['fails'] = 0
    for db in pool:
        try:
            db.close()
        except Exception:                               # noqa: BLE001
            pass


ONCE_PEER_RETRY_S = 2.5


def _once_peer_has(k, me, store=None):
    """Whether the other node's database has the other node's row for `k`:
    True, False, or None when it cannot be asked just now. Asked on a
    connection of its own with a 2 s limit, and waited for 1.5 s at most
    (1.0.101; 1.0.186): a peer that drops packets without a word must not hold
    every sign-in that was let in. A few connections (1.0.186): with one, the
    sign-ins of a busy morning asked one after the other and timed out on each
    other - and the peer was taken for gone. Not asked again for 20 s, then
    longer each time it does not answer, up to 5 minutes."""
    # Asked whatever its heartbeat says (1.0.205): the heartbeat comes through
    # replication, and a replication stopped while the other node still lets
    # people in made it look gone - a code used there was let in here again. A
    # node really gone costs one sign-in 1.5 s now and then: not asked again
    # for 20 s, then longer each time, up to 5 minutes (down_until below).
    with ONCE_PEER_LOCK:
        if ONCE_PEER['down_until'] > time.time():
            if debugging('radius'):
                log('once-peer: not asked - held off %.1f s more' % (ONCE_PEER['down_until'] - time.time()),
                    'debug')
            return None
        if ONCE_PEER['pool']:
            db = ONCE_PEER['pool'].pop()
        elif ONCE_PEER['made'] < ONCE_PEER_MOST:
            db = None
            ONCE_PEER['made'] += 1
        else:
            db = 'wait'
    if db == 'wait':
        # Every connection in use: one comes back within a moment.
        for _ in range(30):
            time.sleep(0.05)
            with ONCE_PEER_LOCK:
                if ONCE_PEER['pool']:
                    db = ONCE_PEER['pool'].pop()
                    break
        if db == 'wait':
            return None
    got = {'db': db}
    gen = ONCE_PEER['gen']

    def ask():
        # Its database starting or stopping, the machine there (1.0.226): asked again for a
        # moment rather than let in on this node's rows alone - a code used there a moment
        # before was let in here again during a routine restart of its PostgreSQL.
        began = time.monotonic()
        while True:
            try:
                return ask_once()
            except Exception as e:                      # noqa: BLE001
                # 2.5 s at most from the start of the question (1.0.227: 8 s, longer than a
                # NAS waits - it gave up, the code was used by then, and its next try was
                # refused as used); a database stopped for longer is not waited for at every
                # sign-in.
                restarting = peer_db_restarting(e)
                # A bare refusal is the gap between its stop and its start, under a second -
                # or a database stopped for good: 1.2 s for it.
                limit = ONCE_PEER_RETRY_S if restarting == 'restarting' else 1.2
                if restarting and time.monotonic() - began < limit:
                    got['retrying'] = True
                    try:
                        if got.get('db') is not None:
                            got['db'].close()
                    except Exception:                   # noqa: BLE001
                        pass
                    got['db'] = None
                    time.sleep(0.25)
                    continue
                got['e'] = e
                return

    def ask_once():
        sql = 'SELECT 1 FROM token_once WHERE k = ? AND node <> ?'
        if got['db'] is None:
            got['db'] = db_open(ha_peer_conf(timeout=2), statement_s=2)
            got['v'] = bool(got['db'].value(sql, (k, me)))
            return
        try:
            got['v'] = bool(got['db'].value(sql, (k, me)))
        except Exception:                           # noqa: BLE001
            # One kept from before is dead (1.0.222: the link broke and came back):
            # asked again on a new one before the other node is taken for gone.
            try:
                got['db'].close()
            except Exception:                       # noqa: BLE001
                pass
            got['db'] = None
            got['db'] = db_open(ha_peer_conf(timeout=2), statement_s=2)
            got['v'] = bool(got['db'].value(sql, (k, me)))
    t = threading.Thread(target=ask, name='once-peer', daemon=True)
    t.start()
    t0 = time.monotonic()
    t.join(1.5)
    if got.get('retrying') and t.is_alive():
        t.join(max(0.0, ONCE_PEER_RETRY_S + 0.3 - (time.monotonic() - t0)))
    if debugging('radius'):
        log('once-peer: %s' % ('answered %s' % got['v'] if 'v' in got else 'no answer: %s' % got.get('e')),
            'debug')
    if 'v' in got:
        with ONCE_PEER_LOCK:
            if gen == ONCE_PEER['gen']:
                ONCE_PEER['pool'].append(got['db'])
            else:
                # Made before the address or the TLS of the link changed (1.0.206):
                # closed, not kept for good in the new pool.
                try:
                    got['db'].close()
                except Exception:                       # noqa: BLE001
                    pass
            ONCE_PEER['fails'] = 0
        return got['v']
    e = got.get('e') or TimeoutError('no answer within 1.5 s')
    with ONCE_PEER_LOCK:
        ONCE_PEER['made'] = max(0, ONCE_PEER['made'] - 1)
        ONCE_PEER['fails'] += 1
        ONCE_PEER['down_until'] = time.time() + min(300, 20 * 2 ** (ONCE_PEER['fails'] - 1))
        say = ONCE_PEER['said'] < time.time() - 300
        if say:
            ONCE_PEER['said'] = time.time()
    if got.get('db') is not None and not t.is_alive():
        try:
            got['db'].close()
        except Exception:                               # noqa: BLE001
            pass
    if say:
        log('the other node\'s database cannot be asked whether a code was used there '
            '(%s): codes are checked against this node\'s rows alone until it can'
            % str(e).split('\n')[0][:200], 'warn')
    return None


def peer_db_restarting(e):
    """Whether the other node's database refused because it is starting or stopping - its
    machine there, its PostgreSQL not taking questions this moment."""
    words = str(e).lower()
    if any(w in words for w in ('shutting down', 'starting up', '57p01', '57p03', 'not yet accepting',
                                'terminating connection', 'closed the connection unexpectedly',
                                'in recovery mode')):
        return 'restarting'
    if 'connection refused' in words:
        return 'refused'
    return ''


def once_take(store, kind, name, value, peer=True):
    """True if this is the first use of it anywhere; False if it was used
    before, here or on the other node. A database error here raises: the
    request then goes unanswered, never let in. peer=False: this database only,
    the other node asked after by once_peer_free (1.0.214: inside a transaction,
    never waited for the other node with the row held)."""
    k = once_key(kind, name, value)
    me = once_node()
    db = store.db
    if db.engine == 'mariadb':
        sql = 'INSERT IGNORE INTO token_once (k, node, ts) VALUES (?, ?, ?)'
    elif db.engine == 'sqlite':
        sql = 'INSERT OR IGNORE INTO token_once (k, node, ts) VALUES (?, ?, ?)'
    else:
        sql = 'INSERT INTO token_once (k, node, ts) VALUES (?, ?, ?) ON CONFLICT DO NOTHING'
    ts = time.time()
    try:
        took = db.run(sql, (k, me, ts))
    except Exception:
        # The answer to the write lost (1.0.224), as for a code from the app: written all
        # the same, the request went unanswered and the VPN's retry was refused as used -
        # a code by mail or SMS, the administrators' second factor, the SSH gate. Its own
        # row looked for (by its exact time); not inside a transaction, which is put back whole.
        if getattr(db, 'in_tx', False):
            raise
        try:
            got = db.value('SELECT ts FROM token_once WHERE k = ? AND node = ?', (k, me))
        except Exception:                               # noqa: BLE001
            got = None
        if got is None or abs(float(got) - ts) > 1e-6:
            raise
        took = True
    if not took:
        return False                    # this node took it already
    if db.value('SELECT 1 FROM token_once WHERE k = ? AND node <> ?', (k, me)):
        return False                    # the other node took it, and it came over
    if peer and not once_peer_free(store, kind, name, value):
        return False                    # the other node took it, not over yet
    return True


def once_peer_state(store, kind, name, value):
    """The other node's word on it: True (used there), False (not), None (it cannot be
    asked now). Not a cluster of two databases: False."""
    me = once_node()
    if me and CONFIG.get('ha_mode') == 'replicated' and CONFIG.get('ha_peer'):
        return _once_peer_has(once_key(kind, name, value), me, store)
    return False


def once_peer_free(store, kind, name, value):
    """False when the other node's database has its own row for it - used
    there, not come over yet. Let in without its word (it cannot be asked): written
    down for the report of the time apart (1.0.218)."""
    got = once_peer_state(store, kind, name, value)
    if got is None:
        split_took(store, kind, name, once_key(kind, name, value))
    return not got


def once_tidy(store):
    """Rows no longer needed: a time step or a question long past."""
    t = time.time()
    for r in store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'scratchguard:%'"):
        # Each node its own rows (1.0.334), as the codes' and the questions' (1.0.327): the other's
        # deleted here as it added a time to it lost that count.
        if not _tidy_mine(store, r['k']):
            continue
        try:
            last = max([float(x) for x in json.loads(r['v'] or '[]')] or [0])
        except (ValueError, TypeError):
            last = 0
        if t - last > 86400:
            store.db.run('DELETE FROM meta WHERE k = ? AND v = ?', (r['k'], r['v']))
    for r in store.db.rows("SELECT k, v FROM meta WHERE k LIKE 'scratchclear:%'"):
        try:
            if t - float(r['v'] or 0) > 86400:      # older than every place it hides (1.0.187)
                store.db.run('DELETE FROM meta WHERE k = ? AND v = ?', (r['k'], r['v']))
        except (ValueError, TypeError):
            store.db.run('DELETE FROM meta WHERE k = ? AND v = ?', (r['k'], r['v']))
    for kind, keep in ONCE_KEEP_S.items():
        store.db.run('DELETE FROM token_once WHERE substr(k, 1, ?) = ? AND ts < ?',
                     (len(kind) + 1, kind + ':', t - keep))


def ha_peer_db():
    return db_open(ha_peer_conf())


def ha_control(store, act, by=''):
    """Replication worked by hand: paused, resumed, switched off, refreshed.
    `in` is what this node takes from the other (its own subscription);
    `out` is what the other takes from this one (the other's subscription,
    reached over its PostgreSQL). (1.0.14)"""
    if CONFIG.get('ha_mode') != 'replicated':
        raise ValueError('this node does not replicate')
    slot = int(CONFIG.get('ha_slot') or 1)
    peer_slot = 3 - slot
    here = store.db
    sub_in = ha_sub_here(here, peer_slot)
    said = []

    def on_peer(fn):
        try:
            far = ha_peer_db()
        except Exception as e:                          # noqa: BLE001
            raise ValueError('the other node\'s PostgreSQL cannot be reached: %s'
                             % str(e).split('\n')[0][:200])
        try:
            return fn(far)
        finally:
            far.close()

    def has(db, sub):
        return bool(db.value(SUB_HERE_SQL, (sub,)))

    if act in ('pause_in', 'pause'):
        if has(here, sub_in):
            here.run('ALTER SUBSCRIPTION %s DISABLE' % sub_in)
            said.append('this node takes nothing from the other for now')
    if act in ('pause_out', 'pause'):
        def p(far):
            sub_out = ha_sub_here(far, slot)
            if has(far, sub_out):
                far.run('ALTER SUBSCRIPTION %s DISABLE' % sub_out)
                said.append('the other node takes nothing from this one for now')
        try:
            on_peer(p)
        except ValueError as e:
            # Half done is said (1.0.211): this node's side was paused, then the
            # other could not be reached - a bare error, and the page not drawn again.
            if not said:
                raise
            said.append('%s - its side as it was' % e)
    if act in ('resume_in', 'resume'):
        if has(here, sub_in):
            here.run('ALTER SUBSCRIPTION %s ENABLE' % sub_in)
            said.append('this node takes the other\'s rows again, from where it stopped')
    if act in ('resume_out', 'resume'):
        def r(far):
            sub_out = ha_sub_here(far, slot)
            if has(far, sub_out):
                far.run('ALTER SUBSCRIPTION %s ENABLE' % sub_out)
                said.append('the other node takes this one\'s rows again, from where it '
                            'stopped')
        try:
            on_peer(r)
        except ValueError as e:
            if not said:
                raise
            said.append('%s - its side as it was' % e)
    if act == 'refresh':
        if has(here, sub_in):
            here.run('ALTER SUBSCRIPTION %s REFRESH PUBLICATION WITH (copy_data = false)'
                     % sub_in)
        said.append('the list of tables taken from the other was read again')
    if act == 'stop':
        # Both directions taken away; both nodes go on alone, each with what
        # it has. Joining them again is a rebuild of one from the other.
        ha_drop_sub(here, sub_in)
        try:
            on_peer(lambda far: (ha_drop_sub(far, ha_sub_name(slot)), ha_drop_slot(far, sub_in)))
        except ValueError as e:
            said.append('the other node could not be reached (%s): take its subscription '
                        'away there with otp --ha-stop' % e)
        ha_drop_slot(here, ha_sub_name(slot))
        said.append('replication is off: each node goes on alone with what it has')
    if not said:
        raise ValueError('nothing to do: %s' % act)
    store.add_event('settings', '%s: replication - %s' % (by or 'command line', '; '.join(said)),
                    'warn', who=by or 'command line')
    return {'message': '; '.join(said)}


def ha_resync_job(store, by):
    """This node rebuilt from the other, as a job the pages can follow."""
    if CONFIG.get('ha_mode') != 'replicated':
        raise ValueError('this node does not replicate')
    ha_slot_set()                       # said before anything is stopped or copied

    def work(progress):
        steps = []

        def say(t):
            steps.append(t)
            progress(len(steps), 8, t)
        progress(0, 8, 'making a copy of what is here first')
        copy = make_backup(store, 'before rebuilding from the other node, by %s' % by, by=by)
        remote = ha_peer_db()
        try:
            got = ha_rebuild(store.db, remote, ha_slot_set(),
                             3 - ha_slot_set(),
                             CONFIG.get('ha_address') or node_address(),
                             int(CONFIG.get('db_port') or 5432), CONFIG.get('ha_peer'),
                             int(CONFIG.get('ha_peer_port') or 5432), CONFIG.get('db_name'),
                             CONFIG.get('db_user'), CONFIG.get('db_password'), say)
        finally:
            remote.close()
        store._clients = store._realms = None
        # What this node had seen forgotten (1.0.234): the rows taken from the other node carry
        # its signatures, older than the ones seen here, and were refused as put back. Never
        # signed again here: that would make otp's word of whatever the other node's database
        # holds - rows somebody wrote there included.
        dbguard_forget_seen('%s rebuilt this node from the other' % by)
        store.set_meta('conf_serial', '%.6f:%s' % (time.time(), node_name()))
        store.add_event('settings', '%s rebuilt this node from the other: %d row(s); what it '
                        'held is in %s' % (by, got['rows'], copy.name), 'warn', who=by)
        progress(8, 8, 'done')
        return {'rows': got['rows'], 'copy': copy.name, 'where': CONFIG.get('ha_peer')}
    return db_job('rebuilding this node from the other', work)


def bytes_words(n):
    n = float(n or 0)
    for unit in ('B', 'kB', 'MB', 'GB', 'TB'):
        if n < 1024 or unit == 'TB':
            return ('%d %s' % (n, unit)) if unit == 'B' else ('%.1f %s' % (n, unit))
        n /= 1024.0
