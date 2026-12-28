

# ---- root's SSH keys and the updates of the system (1.0.158) ------------------------
# Both done by each node's root helper (otp_web.py), asked through the
# database so a page on either node reaches both. One writer a row, as
# replication wants: what is asked of a node is in a row of the asking node's
# own ('host:sshkeys:want:NODE@@ASKER', node_key) and the node answers in rows
# of its own ('host:sshkeys:now:NODE', 'host:osup:node:NODE').
HOST_WORK = {'ssh': False, 'ssh_seen': 0.0, 'ssh_since': 0.0, 'osup': False, 'osup_read': 0.0}


def host_nodes(store):
    return [node_name()] + [n['name'] for n in ha_nodes(store) if n['name'] != node_name()]


def host_alive(store):
    """{node: whether it is heard from}."""
    out = {node_name(): True}
    for n in ha_nodes(store):
        if n['name'] != node_name():
            out[n['name']] = bool(n.get('alive'))
    return out


# -- the keys --------------------------------------------------------------------------
def sshkeys_view(store):
    alive = host_alive(store)
    nodes = []
    for n in host_nodes(store):
        now = _meta_json(store, 'host:sshkeys:now:' + n) or {}
        done = set(now.get('done') or [])
        pending = late = 0
        for r in node_key_rows(store, 'host:sshkeys:want', n):
            try:
                asks = json.loads(r['v'] or '[]')
            except ValueError:
                continue
            for a in asks if isinstance(asks, list) else [asks]:
                # A change still to be written - a read again is no change,
                # and one not done in five minutes is not still coming (1.0.159).
                if isinstance(a, dict) and a.get('id') and a['id'] not in done and \
                        a.get('do') in ('add', 'drop') and time.time() - fnum(a.get('at')) < 300:
                    pending += 1
                elif isinstance(a, dict) and a.get('id') and a['id'] not in done and \
                        a.get('do') in ('add', 'drop') and time.time() - fnum(a.get('at')) < 3600:
                    late += 1
        nodes.append({'name': n, 'me': n == node_name(), 'alive': alive.get(n, False),
                      'keys': now.get('keys') or [], 'sshd': now.get('sshd') or {},
                      # The normal users who may sign in there, and the keys of those read (1.0.240).
                      'users': now.get('users') or [], 'keys_of': now.get('keys_of') or {},
                      'file': now.get('file') or '', 'at': now.get('at'),
                      'error': now.get('error') or ('%d change(s) asked of it more than five minutes ago '
                                                    'are not written - is otp-web.path running there?' % late
                                                    if late else ''),
                      'pending': pending})
    return {'nodes': nodes, 'keygen': bool(shutil.which('ssh-keygen')),
            'cluster': len(nodes) > 1,
            'kept': rootkey_view(store, {n['name']: n['keys'] for n in nodes})}


SSH_USER_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_.-]{0,31}\Z')


def sshkeys_ask(store, nodes, do, by, line='', fp='', last_ok=False, user='root'):
    user = str(user or 'root')
    if not SSH_USER_RE.match(user):
        raise ValueError('that is not the name of a user')
    known = host_nodes(store)
    nodes = [n for n in known if n in (nodes or [])]
    if not nodes:
        raise ValueError('which node?')
    if do not in ('list', 'add', 'drop'):
        raise ValueError('list, add or drop')
    line = str(line or '').strip()
    if do == 'add' and (len(line) > 16500 or '\n' in line):
        raise ValueError('one public key line')
    for n in nodes:
        # One row per asked node and asking node, kept to the last few asks.
        k = node_key('host:sshkeys:want', n)
        try:
            had = json.loads(store.get_meta(k) or '[]')
        except ValueError:
            had = []
        if isinstance(had, dict):
            had = [had]
        had = [x for x in had if isinstance(x, dict) and time.time() - fnum(x.get('at')) < 3600]
        had.append({'id': secrets.token_hex(6), 'do': do, 'line': line, 'fp': str(fp or '')[:80],
                    'last_ok': bool(last_ok), 'by': by, 'at': time.time(), 'user': user})
        store.set_meta(k, json.dumps(had[-10:]))
    if do != 'list':
        what = 'added the SSH key %s' % (line.split(' ', 2)[2] if line.count(' ') >= 2 else
                                         line[:40]) if do == 'add' else 'took away the SSH key %s' % fp
        store.add_event('settings', '%s %s for %s on %s' % (by, what, user, ', '.join(nodes)),
                        'warn', who=by)
    return nodes


def sshkeys_tick(daemon):
    store = daemon.store
    me = node_name()
    if HOST_WORK['ssh'] and time.time() - HOST_WORK.get('ssh_since', 0) < 900:
        return
    now = _meta_json(store, 'host:sshkeys:now:' + me) or {}
    done = list(now.get('done') or [])
    todo = []
    for r in node_key_rows(store, 'host:sshkeys:want', me):
        try:
            asks = json.loads(r['v'] or '[]')
        except ValueError:
            continue
        for a in asks if isinstance(asks, list) else [asks]:
            if isinstance(a, dict) and a.get('id') and a['id'] not in done and \
                    time.time() - fnum(a.get('at')) < 3600:
                todo.append(a)
    todo.sort(key=lambda a: fnum(a.get('at')))
    stale = time.time() - HOST_WORK['ssh_seen'] > 300 or not now
    if not todo and not stale:
        return
    HOST_WORK['ssh'] = True
    HOST_WORK['ssh_since'] = time.time()
    # Reads asked again and again are one read (1.0.159) - one for each user (1.0.240).
    lists = [a for a in todo if a.get('do') == 'list']
    last_list = {}
    for a in lists:
        last_list[str(a.get('user') or 'root')] = a
    todo = [a for a in todo if a.get('do') != 'list'] + sorted(
        last_list.values(), key=lambda a: fnum(a.get('at')))

    def go():
        row = dict(now)
        changed_err = ''
        try:
            for a in todo or [{'id': '', 'do': 'list'}]:
                err, got = '', None
                user = str(a.get('user') or 'root')
                try:
                    got = root_ask('sshkeys.ask', 'sshkeys.json', {
                        'do': a.get('do'), 'line': a.get('line') or '', 'fp': a.get('fp') or '',
                        'last_ok': bool(a.get('last_ok')), 'user': user}, 60)
                except Exception as e:                  # noqa: BLE001
                    err = str(e)[:300] or e.__class__.__name__
                    log('the SSH keys of %s: %s' % (user, err), 'warn')
                if a.get('id'):
                    done.append(a['id'])
                done.extend(x['id'] for x in lists if x.get('id') and x['id'] not in done)
                if user != 'root':
                    if a.get('do') != 'list':
                        try:
                            KEEP_WORK['at'] = 0.0   # the machine's keep read again (1.0.247)
                        except NameError:
                            pass
                    # A normal user's (1.0.240): kept apart, root's as they are; the last 30 read.
                    of = dict(odict(row.get('keys_of')))
                    mine = dict(of.get(user) or {})
                    mine.update(at=time.time(), error=err)
                    if got:
                        mine.update(keys=got.get('keys') or [], file=got.get('file') or '')
                    of[user] = mine
                    if len(of) > 30:
                        for k in sorted(of, key=lambda k: fnum(of[k].get('at')))[:len(of) - 30]:
                            of.pop(k, None)
                    row.update(keys_of=of, at=time.time(), done=done[-200:])
                    if got:
                        row.update(users=got.get('users') or [], sshd=got.get('sshd') or row.get('sshd') or {})
                    store.set_meta('host:sshkeys:now:' + me, json.dumps(row))
                    continue
                # Written after each, so what is done shows as it is done.
                # A change refused stays said over the read after it.
                if err or a.get('do') != 'list' or not changed_err:
                    row['error'] = err
                if a.get('do') != 'list':
                    changed_err = err
                    try:
                        KEEP_WORK['at'] = 0.0   # a key changed: the machine's keep read again (1.0.247)
                    except NameError:
                        pass
                row.update(at=time.time(), done=done[-200:])
                if got:
                    row.update(keys=got.get('keys') or [], sshd=got.get('sshd') or {},
                               file=got.get('file') or '', users=got.get('users') or [])
                store.set_meta('host:sshkeys:now:' + me, json.dumps(row))
            HOST_WORK['ssh_seen'] = time.time()
        except Exception as e:                          # noqa: BLE001
            log_sparing('sshkeys', 'root\'s SSH keys: %s' % e)
        finally:
            HOST_WORK['ssh'] = False
    threading.Thread(target=go, name='otp-sshkeys', daemon=True).start()


# -- root's key, made or given here (1.0.159) -------------------------------------------
# Drawn as isemon draws a router's key, but kept nowhere: otp never signs in
# as root itself, so a private half in the database would only be one more
# way to root on every node. A key made here is handed to the page once; one
# given has its public half worked out and its private half dropped. What is
# remembered of each - for every node ('all') or for one node - is its public
# half, to show it and put it on again where it is missing.


SSH_KEY_KINDS = {'ed25519': ['-t', 'ed25519'], 'rsa4096': ['-t', 'rsa', '-b', '4096']}


def sshkey_pair(kind, comment):
    """A new key pair made by ssh-keygen in a folder of its own, taken away
    after: (private, public, fingerprint)."""
    if kind not in SSH_KEY_KINDS:
        raise ValueError('ed25519 or rsa4096')
    if not shutil.which('ssh-keygen'):
        raise ValueError('ssh-keygen is not on this machine (dnf install openssh-clients)')
    comment = re.sub(r'[^A-Za-z0-9@._ -]', '', str(comment or ''))[:80].strip() or 'root'
    with tempfile.TemporaryDirectory(prefix='.otp-key-') as work:
        path = os.path.join(work, 'k')
        got = subprocess.run(['ssh-keygen', '-q'] + SSH_KEY_KINDS[kind] +
                             ['-a', '100', '-N', '', '-C', comment, '-f', path],
                             capture_output=True, text=True, timeout=120)
        if got.returncode != 0:
            raise ValueError('ssh-keygen: %s' % (got.stderr or got.stdout).strip()[:200])
        with open(path) as f:
            private = f.read()
        with open(path + '.pub') as f:
            public = f.read().strip()
    return private, public, ssh_fp_of(public)[0]


def rootkey_scopes(store):
    return ['all'] + (host_nodes(store) if CONFIG.get('ha_mode') or len(host_nodes(store)) > 1 else [])


def rootkey_nodes(store, scope):
    return host_nodes(store) if scope == 'all' else [scope]


def rootkey_row(store, scope):
    return _meta_json(store, 'host:rootkey:' + scope) or {}


def _rootkey_scope(store, scope):
    scope = str(scope or 'all')
    if scope not in rootkey_scopes(store):
        raise ValueError('for every node, or for one of them')
    return scope


def ssh_fp_of(public):
    got = subprocess.run(['ssh-keygen', '-l', '-E', 'sha256', '-f', '-'], input=public + '\n',
                         capture_output=True, text=True, timeout=20)
    bits = got.stdout.split()
    if got.returncode != 0 or len(bits) < 2:
        raise ValueError('ssh-keygen does not read that key')
    return bits[1], bits[-1].strip('()') if bits[-1].startswith('(') else ''


def rootkey_view(store, keys_on):
    out = []
    for sc in rootkey_scopes(store):
        r = rootkey_row(store, sc)
        on = {n: any(k.get('fp') == r.get('fp') for k in keys_on.get(n, [])) if r.get('fp') else False
              for n in rootkey_nodes(store, sc)}
        out.append({'scope': sc, 'has': bool(r.get('pub')), 'pub': r.get('pub') or '',
                    'fp': r.get('fp') or '', 'kind': r.get('kind') or '', 'how': r.get('how') or '',
                    'by': r.get('by') or '', 'at': r.get('at'), 'on': on})
    return out


def rootkey_put(store, scope, public, by, how):
    """A public half onto the nodes of a scope, remembered for it. The key put
    there before stays - it is taken away in the list, if it should go."""
    scope = _rootkey_scope(store, scope)
    fp, kind = ssh_fp_of(public)
    nodes = rootkey_nodes(store, scope)
    sshkeys_ask(store, nodes, 'add', by, line=public)
    store.set_meta('host:rootkey:' + scope, json.dumps({
        'scope': scope, 'pub': public, 'fp': fp, 'kind': kind, 'how': how, 'by': by,
        'at': time.time()}))
    return {'pub': public, 'fp': fp, 'nodes': nodes}


def rootkey_public(text, passphrase=''):
    """What the page was given: a public key line as it is, or a private key's
    public half - the private half dropped."""
    text = str(text or '').strip()
    if 'PRIVATE KEY-----' in text:
        _, public = ssh_public_of(text, passphrase)
        return public, True
    line = text.splitlines()[0].strip() if text else ''
    if not re.match(r'(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh\.com|'
                    r'sk-ecdsa-sha2-nistp256@openssh\.com) [A-Za-z0-9+/=]{20,}( [^\r\n]{0,200})?$', line):
        raise ValueError('that is not a public key line (ssh-ed25519 AAAA… comment) nor a private key')
    return line, False


def rootkey_again(store, scope, by):
    scope = _rootkey_scope(store, scope)
    r = rootkey_row(store, scope)
    if not r.get('pub'):
        raise ValueError('there is no key made or given for that')
    return sshkeys_ask(store, rootkey_nodes(store, scope), 'add', by, line=r['pub'])


# ---- the data checksums switched on from the pages (1.0.371) -------------------------------------
# Asked of a node in a row of the asking node's own ('host:sums:want:NODE@@ASKER', node_key), answered
# by the node in a row of its own ('host:sums:node:NODE'). The work is otp --pg-checksums on --yes,
# run as root by that node's root helper in a unit of its own - it stops otp and PostgreSQL there, so
# the daemon that asked for it may be gone a moment and pick it up again when it is back.
SUMS_ASK_S = 600
SUMS_MAX_S = 6 * 3600              # a job never runs longer (the helper's own cap)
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
        # from its start, not its last word (1.0.372): a job killed went on saying 'running'
        if r.get('state') == 'running' and time.time() - fnum(r.get('began') or r.get('at')) < SUMS_MAX_S:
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
        began = fnum(row.get('began'))
        if began and (began < boot_time() or time.time() - began > SUMS_MAX_S):
            # its unit cannot outlive a restart, nor run this long (1.0.372): it held the cluster
            # 'busy' (no upgrade, no update) and the node in maintenance for good
            sums_put(store, row, state='failed', ended=time.time(),
                     said='the work on %s ended without a word (the machine restarted, or it was '
                          'stopped) - %s may still be in maintenance: otp --pg-checksums, then '
                          'otp --maintenance off' % (me, me))
            store.add_event('settings', 'the data checksums of %s: the work ended without a word '
                                        '(restarted or stopped)' % me, 'bad')
            return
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
            ALERT_WORK['at'] = -1e12                    # its health row says it now, not in a minute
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
        by = '%s (pages, on %s)' % (a.get('by') or '?', a.get('from') or me)
        base = {'id': a['id'], 'by': by, 'who': a.get('by'), 'from': a.get('from'), 'asked': asked,
                'began': time.time(), 'marks': [], 'lines': [], 'said': ''}
        try:
            got = root_ask('pgsums.ask', 'pgsums.ans', {'do': 'run', 'by': by}, 60)
            sums_put(store, dict(base, state='running', job=str(got.get('job') or '')))
        except (ValueError, OSError) as e:
            # OSError too (1.0.372): the helper's folder not there, and the same ask went out
            # again every few seconds for ten minutes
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
        asks = sums_asks(store, n)
        if asks:
            a = asks[0]
            # the ask's own time and who asked: the page counts from it (was: now, so 0 s)
            r = {'state': 'asked', 'at': fnum(a.get('at')) or time.time(), 'by': a.get('by'),
                 'from': a.get('from')}
        if r and time.time() - fnum(r.get('ended') or r.get('at')) < 86400:
            out[n] = {k: r.get(k) for k in ('state', 'by', 'from', 'began', 'ended', 'marks', 'lines',
                                            'said', 'size', 'size_words', 'at')}
    return out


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
TUNE_REREAD = {'seen': 0.0}         # the last "read again" this node took up (1.0.379)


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
    stamp = tune_stamp(store)
    if TUNE_PUB['v'] is not None and now - TUNE_PUB['at'] < most and \
            stamp == TUNE_PUB.get('stamp'):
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
                                                'change', 'pending', 'waiting', 'follows')}
                         for r in plan.get('rows') or []])
        out['pending'] = tune_pending(store.db)
    except Exception as e:                              # noqa: BLE001
        out['error'] = str(e).split('\n')[0][:200]
    TUNE_PUB.update(at=now, v=out, stamp=stamp)
    return out


def tune_reread_ask(store, by):
    """Read again (1.0.379): every node works its settings out anew - this one now, the others when
    their daemon sees the ask (within a few seconds) - and says them in its health row."""
    t = time.time()
    store.set_meta('host:tune:reread', json.dumps({'at': t, 'by': str(by)[:100], 'from': node_name()}))
    TUNE_REREAD['seen'] = t
    TUNE_PUB['at'] = -1e12
    tune_publish(store)
    ALERT_WORK['at'] = -1e12                            # its health row says it now
    return t


def tune_reread_take(store):
    """An ask to read again, from the page of either node, taken up here."""
    a = _meta_json(store, 'host:tune:reread') or {}
    at = fnum(a.get('at'))
    if at > TUNE_REREAD['seen']:
        TUNE_REREAD['seen'] = at
        if time.time() - at < 120:
            TUNE_PUB['at'] = -1e12
            ALERT_WORK['at'] = -1e12


def tune_stamp(store):
    """What says the plan of this node may have changed (1.0.378): when its PostgreSQL started, and
    the last tuning written down."""
    try:
        started = str(store.db.value('SELECT pg_postmaster_start_time()') or '')
    except Exception:                                   # noqa: BLE001
        started = ''
    return '%s|%s' % (started, store.get_meta('tune_last:' + node_name()) or '')


def tune_stale(p, job, now=None):
    """A node's plan older than the end of its run (1.0.378): the popup reads it again, for at most
    ten minutes after the run."""
    now = time.time() if now is None else now
    ended = fnum((job or {}).get('ended'))
    if not p or (job or {}).get('state') not in ('done', 'failed') or not ended:
        return False
    return fnum(p.get('at')) < ended and now - ended < 600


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
    try:
        tune_reread_take(store)
    except Exception:                                   # noqa: BLE001
        pass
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
    jobs = tune_jobs(store)
    nodes = []
    for n in host_nodes(store):
        p = tune_plan_of(store, n)
        ch, restart = tune_needs(p)
        nodes.append({'name': n, 'me': n == me, 'alive': bool(alive.get(n)),
                      'maint': bool((maintenance_row(store, n) or {}).get('on')),
                      'vip': n == vip, 'plan': p or None, 'unknown': not p,
                      'changes': len(ch), 'restart': restart,
                      'stale': tune_stale(p, jobs.get(n)),
                      'why_not': tune_why_not(store, n, p)})
    order = tune_order(store)
    both = ''
    if not order:
        both = 'nothing to change on any node'
    else:
        both = tune_why_not(store, order[0])
    return {'engine': store.db.engine, 'cluster': len(nodes) > 1, 'nodes': nodes,
            'jobs': jobs, 'order': order, 'both_why_not': both, 'vip_node': vip, 'now': time.time(),
            'reread': _meta_json(store, 'host:tune:reread') or {},
            'busy': tune_busy(store)}


# -- the updates -----------------------------------------------------------------------
OSUP_STATES = ('waiting', 'draining', 'updating', 'rebooting', 'done', 'failed', 'skipped')


def osup_plan(store):
    return _meta_json(store, 'host:osup:plan') or {}


def osup_row(store, name):
    return _meta_json(store, 'host:osup:node:' + name) or {}


def osup_put(store, row, **kw):
    row.update(kw, at=time.time())
    store.set_meta('host:osup:node:' + node_name(), json.dumps(row))
    return row


def osup_view(store):
    plan = osup_plan(store)
    seen = store.get_meta('host:osup:seen')
    alive = host_alive(store)
    nodes = []
    for n in host_nodes(store):
        row = osup_row(store, n)
        chk = _meta_json(store, 'host:osup:check:' + n) or {}
        nodes.append({'name': n, 'me': n == node_name(), 'alive': alive.get(n, False),
                      'row': row if row.get('plan') == plan.get('id') else {},
                      'check': chk, 'reboot': bool(row.get('reboot') and not row.get('rebooted')) or
                      bool(chk.get('reboot_now') and chk.get('state') == 'done'),
                      'started': (_meta_json(store, 'node:' + n) or {}).get('started')})
    _osup_cleared(store, nodes)
    hidden = bool(plan) and seen == plan.get('id') and plan.get('state') != 'running'
    return {'plan': {} if hidden else plan, 'nodes': nodes, 'now': time.time(),
            'cluster': in_cluster(store), 'helper': WEB_DIR.is_dir(),
            'power': power_plan(store) if power_busy(store) else {}}


def _osup_mark(part):
    """Which run a part's lines are of: the same mark, the same run."""
    return '%s|%s' % (part.get('plan') or part.get('id') or '', part.get('began') or '')


def _osup_cleared(store, nodes):
    """The lines cleared from the window (1.0.159) left out: of the run they
    were cleared in, only what came after the last line then shown. Kept in
    the database, so for every page and after a reload."""
    cl = _meta_json(store, 'host:osup:cleared') or {}
    for n in nodes:
        for part in ('row', 'check'):
            p = n.get(part) or {}
            c = (cl.get(n['name']) or {}).get(part) or {}
            lines = p.get('lines') or []
            if not lines or not c or c.get('mark') != _osup_mark(p):
                continue
            last = c.get('last')
            at = max((i for i, ln in enumerate(lines) if ln == last), default=None)
            n[part] = dict(p, lines=lines[at + 1:] if at is not None else lines)


def osup_clear(store, by):
    """The window of every node emptied: the lines there now not shown again."""
    plan = osup_plan(store)
    cl = {}
    for n in host_nodes(store):
        row = osup_row(store, n)
        parts = {'row': row if row.get('plan') == plan.get('id') else {},
                 'check': _meta_json(store, 'host:osup:check:' + n) or {}}
        cl[n] = {k: {'mark': _osup_mark(p), 'last': (p.get('lines') or [''])[-1]}
                 for k, p in parts.items() if p.get('lines')}
    store.set_meta('host:osup:cleared', json.dumps(cl))
    store.add_event('settings', '%s cleared the window of the updates of the system' % by, who=by)   # 1.0.357


def osup_check_ask(store, nodes, by):
    nodes = [n for n in host_nodes(store) if n in node_list(nodes)]
    if not nodes:
        raise ValueError('which node?')
    for n in nodes:
        store.set_meta(node_key('host:osup:checkwant', n),
                       json.dumps({'id': secrets.token_hex(6), 'by': by, 'at': time.time()}))
    # The pages, the command line and the schedule alike (1.0.357).
    store.add_event('settings', '%s asked %s to look for updates of the system' % (by, ', '.join(nodes)),
                    who=by)
    return nodes


def osup_start(store, nodes, reboot, by, security=False):
    plan = osup_plan(store)
    if plan.get('state') == 'running':
        raise ValueError('an update is going on already')
    if upgrade_plan(store) and upgrade_plan(store).get('state') == 'running':
        raise ValueError('an upgrade of otp is going on - wait for it to end')
    if power_busy(store):
        raise ValueError('a restart or a power off is going on - wait for it to end')
    busy = cluster_busy(store, skip=('osup', 'upgrade', 'power'))
    if busy:
        raise ValueError('%s - wait for it to end' % busy)
    known = host_nodes(store)
    alive = host_alive(store)
    nodes = [n for n in known if n in (node_list(nodes) or known)]
    if not nodes:
        raise ValueError('which node?')
    gone = [n for n in nodes if not alive.get(n)]
    if gone:
        raise ValueError('%s is not heard from: bring it back first' % ', '.join(gone))
    if reboot not in ('ask', 'auto'):
        reboot = 'ask'
    # The others first, this one last - the page the person looks at stays
    # up the longest, as in an upgrade of otp.
    me = node_name()
    order = sorted(n for n in nodes if n != me) + ([me] if me in nodes else [])
    plan = {'id': secrets.token_hex(6), 'order': order, 'reboot': reboot, 'by': by,
            'at': time.time(), 'state': 'running', 'from': me, 'security': bool(security)}
    store.set_meta('host:osup:plan', json.dumps(plan))
    store.add_event('settings', '%s started the update of the system%s: %s, one at a time%s'
                    % (by, ' (security updates only)' if security else '', ', '.join(order),
                       ', each restarted when it needs it' if reboot == 'auto' else ''),
                    'warn', who=by)
    return plan


def osup_cancel(store, by):
    plan = osup_plan(store)
    if plan.get('state') != 'running':
        raise ValueError('no update is going on')
    plan.update(state='cancelled', ended=time.time(), cancelled_by=by)
    store.set_meta('host:osup:plan', json.dumps(plan))
    store.add_event('settings', '%s stopped the update of the system - a node being updated '
                    'finishes' % by, 'warn', who=by)


def _osup_job(kind, security=False):
    """The helper asked to start the work; its id."""
    got = root_ask('osup.ask', 'osup.ans', {'do': 'run', 'kind': kind,
                                             'security': bool(security),
                                             # dnf and apt through Settings → Proxy (1.0.166)
                                             'proxy': proxy_full('os'),
                                             'proxy_no': ','.join(proxy_no_list())}, 60)
    return got


OSUP_SILENT_S = int(os.environ.get('OTP_OSUP_SILENT_S') or 3600)


def _osup_read():
    try:
        return json.loads((WEB_DIR / 'osup.json').read_text())
    except (OSError, ValueError):
        return {}


def osup_tick(daemon):
    """Every few seconds: a look for updates asked of this node; its turn in an
    update; what the helper says while it works."""
    store = daemon.store
    me = node_name()
    if HOST_WORK['osup'] or HA_REBUILDING.is_set():
        return
    # Back up after a restart the update asked for: done, and back in service.
    row = osup_row(store, me)
    if row.get('reboot') and not row.get('rebooted') and \
            boot_time() > float(row.get('done_at') or row.get('at') or 0) + 1:
        row['rebooted'] = True
        store.set_meta(node_key('host:osup:checkwant', me),
                       json.dumps({'id': secrets.token_hex(6), 'by': 'otp (system update)',
                                   'at': time.time()}))
        if row.get('state') == 'rebooting':
            row['state'] = 'done'
            row['said'] = 'up again after the restart'
            plan = osup_plan(store)
            if plan.get('state') == 'running' and (plan.get('order') or [None])[-1] == me and \
                    row.get('plan') == plan.get('id'):
                plan.update(state='done', ended=time.time())
                store.set_meta('host:osup:plan', json.dumps(plan))
            if row.get('maint'):
                try:
                    maintenance_set(store, False, '', 'otp (system update)')
                except Exception:                       # noqa: BLE001
                    pass
                row['maint'] = False
        osup_put(store, row)
    elif row.get('state') == 'rebooting' and row.get('reboot') and not row.get('rebooted'):
        lost = _osup_restart_lost(store, row)
        if lost:
            plan = osup_plan(store)
            row['reboot'] = True
            _osup_end(store, plan if row.get('plan') == plan.get('id') else {}, row, True)
            osup_put(store, row, said='updated; the restart failed: %s - restart it by hand'
                     % lost[:200], rebooted=True)
            store.add_event('settings', 'the restart after the update of the system failed on %s: '
                            '%s - it still needs a restart' % (node_name(), lost[:200]), 'bad',
                            who='otp (system update)')
            return
    # A look for updates, asked.
    chk = _meta_json(store, 'host:osup:check:' + me) or {}
    # It said a restart was waiting and the node has restarted since: looked
    # at again, not left saying so (1.0.159).
    if chk.get('reboot_now') and chk.get('state') == 'done' and not chk.get('relook') and \
            boot_time() > fnum(chk.get('checked')) + 1:
        chk['relook'] = True
        store.set_meta('host:osup:check:' + me, json.dumps(chk))
        store.set_meta(node_key('host:osup:checkwant', me),
                       json.dumps({'id': secrets.token_hex(6), 'by': 'otp (system update)',
                                   'at': time.time()}))
    for r in node_key_rows(store, 'host:osup:checkwant', me):
        a = json_obj(r['v'])
        if a is None:
            continue
        if a.get('id') and a['id'] not in (chk.get('asked') or []) and \
                time.time() - fnum(a.get('at')) < 900:
            _osup_go(daemon, 'check', a)
            return
    if chk.get('state') == 'running':
        _osup_follow_check(store, chk)
        return
    plan = osup_plan(store)
    if plan.get('state') == 'cancelled' and me in (plan.get('order') or []):
        # Stopped (1.0.252): a node updating finishes, one only out of service yet comes back -
        # left, it stayed in maintenance for good, RADIUS not answered there.
        row = osup_row(store, me)
        if row.get('plan') == plan.get('id'):
            if row.get('state') == 'updating':
                _osup_follow(daemon, plan, row)
            elif row.get('state') == 'draining':
                if row.get('maint'):
                    maintenance_set(store, False, '', 'otp (system update)')
                osup_put(store, row, state='skipped', maint=False,
                         said='the update was stopped before it began here')
        return
    if plan.get('state') != 'running' or me not in (plan.get('order') or []):
        return
    row = osup_row(store, me)
    if row.get('plan') != plan.get('id'):
        row = {'plan': plan.get('id'), 'state': 'waiting'}
    st = row.get('state') or 'waiting'
    if st == 'waiting':
        # My turn once every node before me is done.
        before = plan['order'][:plan['order'].index(me)]
        rows = {n: osup_row(store, n) for n in before}
        bad = [n for n in before if rows[n].get('plan') == plan['id'] and
               rows[n].get('state') == 'failed']
        if bad:
            return
        if all(rows[n].get('plan') == plan['id'] and rows[n].get('state') in ('done', 'skipped')
               for n in before):
            _osup_go(daemon, 'upgrade', {'plan': plan, 'row': row})
        return
    if st == 'draining':
        if time.time() - fnum(row.get('drain_at')) >= 15:
            _osup_go(daemon, 'upgrade-now', {'plan': plan, 'row': row})
        return
    if st == 'updating':
        _osup_follow(daemon, plan, row)


def _osup_go(daemon, what, ctx):
    HOST_WORK['osup'] = True

    def go():
        store = daemon.store
        me = node_name()
        by = 'otp (system update)'
        try:
            if what == 'check':
                chk = _meta_json(store, 'host:osup:check:' + me) or {}
                asked = (list(chk.get('asked') or []) + [ctx['id']])[-20:]
                try:
                    _osup_job('check')
                    store.set_meta('host:osup:check:' + me, json.dumps(
                        dict(chk, state='running', asked=asked, began=time.time(), at=time.time(),
                             error='', lines=[])))
                except ValueError as e:
                    store.set_meta('host:osup:check:' + me, json.dumps(
                        dict(chk, state='failed', asked=asked, at=time.time(), error=str(e)[:300])))
                return
            plan, row = ctx['plan'], ctx['row']
            if what == 'upgrade':
                # Out of service first where another node answers meanwhile:
                # the VIP address moves to it, RADIUS is answered there.
                many = bool(others_in_service(store))
                if many:
                    # Out of a maintenance set by hand only by hand (1.0.252): taken as the
                    # update's own, the node was put back in service after it.
                    had = bool((maintenance_row(store) or {}).get('on'))
                    if not had:
                        maintenance_set(store, True, 'the system is being updated', by)
                    osup_put(store, row, state='draining', drain_at=time.time(), maint=not had,
                             said='out of service - the other node answers', pct=0, lines=[])
                    return
                row['maint'] = False
            try:
                _osup_job('upgrade', bool(plan.get('security')))
                osup_put(store, row, state='updating', began=time.time(), pct=1, lines=[],
                         said='the packages are being updated')
            except ValueError as e:
                _osup_end(store, plan, row, False, str(e))
        except Exception as e:                          # noqa: BLE001
            log('the update of the system: %s' % e, 'warn')
        finally:
            HOST_WORK['osup'] = False
    threading.Thread(target=go, name='otp-osup', daemon=True).start()


def _osup_follow_check(store, chk):
    me = node_name()
    got = _osup_read()
    if not got or got.get('kind') != 'check' or fnum(got.get('began')) < \
            fnum(chk.get('began')) - 5:
        if time.time() - fnum(chk.get('began')) > 1800:
            store.set_meta('host:osup:check:' + me, json.dumps(
                dict(chk, state='failed', error='the helper did not say anything', at=time.time())))
        return
    if got.get('state') == 'running':
        if time.time() - fnum(chk.get('at')) > 3:
            store.set_meta('host:osup:check:' + me, json.dumps(
                dict(chk, at=time.time(), lines=(got.get('lines') or [])[-40:])))
        return
    store.set_meta('host:osup:check:' + me, json.dumps(dict(
        chk, state=got.get('state'), at=time.time(), checked=time.time(), relook=False,
        packages=(got.get('packages') or [])[:1000], count=int(got.get('count') or 0),
        security=got.get('security'), pm=got.get('pm'), error=got.get('said') or '',
        reboot_after=bool(got.get('reboot_after')), reboot_why=(got.get('reboot_why') or [])[:20],
        reboot_now=bool(got.get('reboot_now')),
        lines=(got.get('lines') or [])[-40:])))


def _osup_follow(daemon, plan, row):
    store = daemon.store
    got = _osup_read()
    if not got or got.get('kind') != 'upgrade' or \
            fnum(got.get('began')) < fnum(row.get('began')) - 5:
        if time.time() - fnum(row.get('began')) > 600:
            _osup_end(store, plan, row, False, 'the helper did not start the update')
        return
    if got.get('state') == 'running':
        # A helper that has said nothing for an hour is gone (1.0.207): killed half
        # way, it left "running" for ever - the node in maintenance, RADIUS silent
        # on it, every later update refused.
        if got.get('at') and time.time() - float(got['at']) > OSUP_SILENT_S:
            _osup_end(store, plan, row, False, 'the helper stopped answering half way (nothing '
                      'from it for %d min) - look at the system\'s package manager'
                      % (OSUP_SILENT_S // 60))
            return
        if time.time() - HOST_WORK['osup_read'] > 2:
            HOST_WORK['osup_read'] = time.time()
            osup_put(store, row, pct=int(got.get('pct') or 0), phase=got.get('phase') or '',
                     lines=(got.get('lines') or [])[-300:])
        return
    row['lines'] = (got.get('lines') or [])[-300:]
    row['pct'] = 100
    _osup_end(store, plan, row, got.get('state') == 'done', got.get('said') or '',
              reboot=bool(got.get('reboot')))


def _osup_end(store, plan, row, ok, said='', reboot=False):
    me = node_name()
    by = 'otp (system update)'
    row.update(done_at=time.time(), reboot=reboot, rebooted=False)
    if not ok:
        osup_put(store, row, state='failed', said=said or 'it failed')
        if row.get('maint'):
            maintenance_set(store, False, '', by)
            row['maint'] = False
            osup_put(store, row)
        if plan.get('state') == 'running':
            plan.update(state='failed', ended=time.time(), failed_on=me)
            store.set_meta('host:osup:plan', json.dumps(plan))
        store.add_event('settings', 'the update of the system failed on %s: %s' % (me, said),
                        'bad', who=by)
        return
    if reboot and plan.get('reboot') == 'auto':
        osup_put(store, row, state='rebooting', said='updated - restarting, as it needs')
        try:
            pw = power_ask(store, 'reboot', [me], 'one', by, keep_service=True, from_osup=True)
            # Its restart's id kept (1.0.252): one that failed later, in its turn, is seen.
            osup_put(store, row, power_id=str((pw or {}).get('id') or ''))
            return
        except ValueError as e:
            # Not restarted, ended as an update without a restart is (1.0.217): it was left
            # "done" in maintenance with the plan running - the node never answered RADIUS
            # again, and every later restart was refused.
            said = 'updated; the restart was not started: %s' % e
    osup_put(store, row, state='done', said=said if (reboot and plan.get('reboot') == 'auto' and said)
             else 'updated' + (' - it needs a restart' if reboot else ''))
    # What is waiting looked at again, not left at what was there before.
    store.set_meta(node_key('host:osup:checkwant', me),
                   json.dumps({'id': secrets.token_hex(6), 'by': by, 'at': time.time()}))
    if row.get('maint'):
        maintenance_set(store, False, '', by)
        row['maint'] = False
        osup_put(store, row)
    store.add_event('settings', 'the system of %s is updated%s' % (
        me, ' - it needs a restart' if reboot else ''), 'warn' if reboot else 'info', who=by)
    order = plan.get('order') or []
    if order and order[-1] == me and plan.get('state') == 'running':
        plan.update(state='done', ended=time.time())
        store.set_meta('host:osup:plan', json.dumps(plan))


def _osup_restart_lost(store, row):
    """Why the restart an update asked for did not happen, or '' (1.0.252): power_go failing in its
    turn (no other node answering, the VIP not moved, no restart in 15 minutes) only said so in its
    own row - the node stayed "restarting" in maintenance, the plan running, for ever."""
    pid = str(row.get('power_id') or '')
    pw = _meta_json(store, 'power:node:' + node_name()) or {}
    if pid and pw.get('id') == pid:
        if pw.get('state') == 'failed':
            return str(pw.get('said') or 'it failed')
        return ''
    if time.time() - fnum(row.get('done_at') or row.get('at')) > POWER_LIVE_S + 900:
        return 'the restart never began'
    return ''


# -- the SSH server and the notices at sign-in (1.0.163) --------------------------------------
# One wish for the whole cluster ('host:sshd:conf', with its hash); each node
# puts it in through its root helper and says what it has in a row of its own
# ('host:sshd:now:NODE'). A change is on trial on each node - its helper's
# own timer puts the one before back - until Keep it ('host:sshd:keep').
SSHD_DEFAULT = {'manage': False, 'permit_root': 'prohibit-password', 'password': True,
                'port': 22, 'allow_users': [], 'tries': 4, 'notice': '', 'notice_ssh': False,
                'notice_console': False, 'notice_motd': False, 'trial_min': 5,
                # A code from otp at SSH sign-in (1.0.178): pam_radius asking
                # this node's own RADIUS.
                'radius': False, 'radius_users': [], 'radius_root': False,
                'radius_fallback': True, 'radius_with_key': False, 'radius_hide': False}
HOST_WORK.update(sshd=False, sshd_read=0.0)
SSHD_FMT = '191'           # how this version writes sshd's files (see sshd_tick)


def sshd_conf(store):
    c = dict(SSHD_DEFAULT)
    c.update(_meta_json(store, 'host:sshd:conf') or {})
    return c


def sshd_checked_conf(b):
    """The page's wish, made whole; the root helper checks it again."""
    c = dict(SSHD_DEFAULT)
    c['manage'] = bool(b.get('manage'))
    if str(b.get('permit_root') or 'prohibit-password') not in ('yes', 'prohibit-password', 'no'):
        raise ValueError('root signs in with: yes, prohibit-password or no')
    c['permit_root'] = str(b.get('permit_root') or 'prohibit-password')
    c['password'] = bool(b.get('password'))
    try:
        c['port'] = int(b.get('port') or 22)
    except (TypeError, ValueError):
        raise ValueError('the port is a number')
    if not 1 <= c['port'] <= 65535:
        raise ValueError('the port is 1 to 65535')
    if c['port'] != 22 and c['port'] < 1024 and c['port'] in (25, 53, 80, 123, 443, 1812, 1813):
        raise ValueError('port %d is another service\'s' % c['port'])
    users = [u for u in re.split(r'[\s,]+', str(b.get('allow_users') or '')) if u] \
        if not isinstance(b.get('allow_users'), list) else [str(u) for u in b['allow_users'] if u]
    for u in users:
        if not re.match(r'^[A-Za-z0-9._@*?-]{1,64}\Z', u):
            raise ValueError('%r is not a user name' % u)
    c['allow_users'] = users[:50]
    try:
        c['tries'] = max(1, min(10, int(b.get('tries') or 4)))
        c['trial_min'] = max(0, min(60, int(b.get('trial_min') if b.get('trial_min') is not None
                                            else 5)))
    except (TypeError, ValueError):
        raise ValueError('a number is wanted')
    text = str(b.get('notice') or '').replace('\r\n', '\n')
    if len(text) > 4000:
        raise ValueError('the notice is 4000 characters at most')
    if re.search(r'[\x00-\x08\x0b-\x1f\x7f]', text):
        raise ValueError('no control characters in the notice')
    c['notice'] = text
    for k in ('notice_ssh', 'notice_console', 'notice_motd'):
        c[k] = bool(b.get(k)) and bool(text.strip())
    c['radius'] = bool(b.get('radius')) and c['manage']
    raw = b.get('radius_users') or ''
    ru = [str(u) for u in raw if u] if isinstance(raw, list) else \
        [u for u in re.split(r'[\s,]+', str(raw)) if u]
    for u in ru:
        if not re.match(r'^[A-Za-z0-9._@-]{1,64}\Z', u):
            raise ValueError('%r is not a user name' % u)
    c['radius_users'] = ru[:100]
    c['radius_root'] = bool(b.get('radius_root'))
    # Passwords off: a node otp cannot ask lets nobody in with one either.
    c['radius_fallback'] = bool(b.get('radius_fallback', True)) and c['password']
    c['radius_with_key'] = bool(b.get('radius_with_key')) and c['radius']
    # The code not shown as it is typed (1.0.191): pam_radius asks with echo off.
    c['radius_hide'] = bool(b.get('radius_hide')) and c['radius']
    return c


# The RADIUS client 1.0.178-1.0.180 made for pam_radius - taken away by the gate of
# its own (87s_sshotp, 1.0.181).
SSH_RADIUS_CLIENT = 'SSH of the nodes - pam_radius'


def sshd_hash(c, at):
    """Each save a wish of its own: saved again, it is put in again - after
    one went back, too."""
    return hashlib.sha256((json.dumps({k: c.get(k) for k in SSHD_DEFAULT}, sort_keys=True) +
                           repr(at)).encode()).hexdigest()[:24]


def sshd_save(store, b, by):
    c = sshd_checked_conf(b)
    hisec_sshd(c)                           # 1.0.168
    if c['radius']:
        ssh_gate_secret(store, make=True)
    # AllowUsers without root (1.0.273): allowed - root then signs in only at the console,
    # the accounts listed over SSH (and sudo from there). It was refused until 1.0.272.
    at = time.time()
    c.update(hash=sshd_hash(c, at), at=at, by=by)
    store.set_meta('host:sshd:conf', json.dumps(c))
    what = ('root %s, passwords %s, port %d%s' % (
        c['permit_root'], 'on' if c['password'] else 'off', c['port'],
        ', AllowUsers ' + ' '.join(c['allow_users']) if c['allow_users'] else '')
        if c['manage'] else 'the SSH server as the system has it')
    if c['radius']:
        what += '; a code from otp at sign-in (%s%s)' % (
            ', '.join(c['radius_users']) or 'everybody but root' if not c['radius_root']
            else ', '.join(c['radius_users']) or 'everybody, root too',
            ', the system password when otp does not answer' if c['radius_fallback'] else '')
        if c['radius_with_key']:
            what += ', a key first'
        if c.get('radius_hide'):
            what += ', the code hidden as typed'
    notes = [w for k, w in (('notice_ssh', 'SSH'), ('notice_console', 'console'),
                            ('notice_motd', 'after sign-in')) if c[k]]
    store.add_event('settings', '%s set the SSH server: %s%s%s' % (
        by, what, '; the notice %s' % ', '.join(notes) if notes else '',
        '; on trial for %d min on each node' % c['trial_min'] if c['manage'] and c['trial_min']
        else ''), 'warn', who=by)
    return c


def sshd_now(store, n):
    return _meta_json(store, 'host:sshd:now:' + n) or {}


def sshd_view(store):
    c = sshd_conf(store)
    alive = host_alive(store)
    nodes = []
    for n in host_nodes(store):
        now = sshd_now(store, n)
        keys = len((_meta_json(store, 'host:sshkeys:now:' + n) or {}).get('keys') or [])
        nodes.append({'name': n, 'me': n == node_name(), 'alive': alive.get(n, False),
                      'now': now, 'keys': keys,
                      'state': ('failed' if now.get('failed') == c.get('hash') and c.get('hash')
                                else 'back' if now.get('back_hash') == c.get('hash') and c.get('hash')
                                else 'trial' if odict(now.get('trial')).get('until')
                                else 'done' if now.get('hash') == c.get('hash') or not c.get('hash')
                                else 'waiting')})
    return {'conf': c, 'nodes': nodes, 'helper': WEB_DIR.is_dir(), 'sshotp': sshotp_all(store),
            'channels': code_channels(),
            'gate_port': ssh_gate_port(store)}


def sshd_ports_open(store):
    """The SSH ports the firewall lets in: the one wished for, and while a
    change is not kept everywhere, the one each node has now too."""
    c = sshd_conf(store)
    ports = {int(c.get('port') or 22) if c.get('manage') else 22}
    for n in host_nodes(store):
        now = sshd_now(store, n)
        if odict(now.get('trial')).get('until') or now.get('hash') != c.get('hash'):
            for p in (odict(now.get('values')).get('port'), now.get('before_port')):
                # Each of them (1.0.271): sshd on 22 and 2200 read "22 2200", which was no number -
                # a change put back opened only the new port, and SSH was refused on the old ones.
                for one in str(p or '').replace(',', ' ').split():
                    if one.isdigit() and 0 < int(one) < 65536:
                        ports.add(int(one))
    return sorted(ports)


def sshd_tick(daemon):
    store = daemon.store
    me = node_name()
    if HOST_WORK['sshd']:
        return
    c = sshd_conf(store)
    now = sshd_now(store, me)
    keep = _meta_json(store, 'host:sshd:keep') or {}
    back = _meta_json(store, 'host:sshd:back') or {}
    try:
        gone = json.loads((WEB_DIR / 'sshd-back.json').read_text())
    except (OSError, ValueError):
        gone = {}
    todo = []
    if gone.get('at') and float(gone['at']) > fnum(now.get('back_at')):
        todo.append(('went-back', gone))
    if c.get('hash') and c['hash'] != now.get('hash') and c['hash'] != now.get('failed') and \
            c['hash'] != now.get('back_hash'):
        todo.append(('apply', None))
    # Kept only where it was on trial when Keep was pressed (1.0.211): a node that
    # was away put the change in later and kept it at once - nobody had tried it there.
    if odict(now.get('trial')).get('until') and keep.get('hash') == now.get('hash') and \
            fnum(keep.get('at')) > fnum(now.get('kept_at')) and \
            fnum(keep.get('at')) > fnum(now.get('applied_at')):
        todo.append(('keep', None))
    if back.get('id') and back['id'] != now.get('back_id') and odict(now.get('trial')).get('until'):
        todo.append(('back', back))
    # pam_radius's file with another secret or port than the gate's (1.0.181:
    # the RADIUS client before, or a port changed): only that file is put right.
    if c.get('manage') and c.get('radius') and odict(now.get('radius')).get('pam') and \
            now.get('hash') == c.get('hash') and not todo and \
            (odict(now.get('radius')).get('fp') != ssh_gate_fp(ssh_gate_secret(store, make=True),
                                                                ssh_gate_port(store)) or
             odict(now.get('radius')).get('skip_passwd') is False):
        # ... or its PAM block from before 1.0.188: "Password:" asked before the code.
        todo.append(('pamconf', None))
    # The files written anew once after an upgrade that writes them otherwise for
    # the same settings (1.0.191: root's own Match block) - no trial, nothing in
    # them chosen differently.
    if c.get('manage') and c.get('hash') and not todo and now.get('hash') == c.get('hash') and \
            not odict(now.get('trial')).get('until') and now.get('failed') != c.get('hash') and \
            store.get_meta('host:sshd:fmt:' + me) != SSHD_FMT:
        todo.append(('apply', {'refit': True}))
    # A read the helper did not answer (1.0.342) tried again soon, not in five minutes.
    if not todo and time.time() - HOST_WORK['sshd_read'] < (30 if now.get('error_read') else 300) and now:
        return
    HOST_WORK['sshd'] = True

    def go():
        row = dict(now)
        try:
            for what, extra in todo or [('read', None)]:
                try:
                    if what == 'went-back':
                        row.update(back_at=extra['at'], back_hash=extra.get('hash') or '',
                                   hash='', trial={})
                        store.add_event('settings', 'the change of the SSH server went back on '
                                        '%s (%s)' % (me, extra.get('why') or 'not kept in time'),
                                        'warn')
                        got = root_ask('sshd.ask', 'sshd.json', {'do': 'read'}, 60)
                    elif what == 'apply':
                        refit = bool((extra or {}).get('refit'))
                        ask = {'do': 'apply', 'conf': c, 'trial_min': 0 if refit else (c.get('trial_min') or 0),
                               'hash': c['hash'], 'id': secrets.token_hex(4)}
                        if c.get('radius'):
                            # The secret pam_radius shows otp, for its file of
                            # 0600 (1.0.178) - in the ask file, never a command line.
                            # The gate's own (1.0.181), not a RADIUS client's.
                            ask.update(radius_secret=ssh_gate_secret(store, make=True),
                                       radius_port=ssh_gate_port(store))
                        got = root_ask('sshd.ask', 'sshd.json', ask, 120)
                        store.set_meta('host:sshd:fmt:' + me, SSHD_FMT)
                        if refit:
                            log('the SSH server\'s files written anew on %s, as this version '
                                'writes them' % me)
                        row.update(hash=c['hash'], failed='', error='', applied_at=time.time(),
                                   # Changed again while on trial: the helper
                                   # goes back to the first, so its port stays open.
                                   before_port=(row.get('before_port') if
                                                odict(row.get('trial')).get('until') else None)
                                   or odict(row.get('values')).get('port') or '22')
                    elif what == 'pamconf':
                        got = root_ask('sshd.ask', 'sshd.json', {
                            'do': 'pamconf', 'radius_secret': ssh_gate_secret(store),
                            'radius_port': ssh_gate_port(store)}, 60)
                    elif what == 'keep':
                        got = root_ask('sshd.ask', 'sshd.json', {'do': 'keep'}, 60)
                        row['kept_at'] = time.time()
                        store.add_event('settings', 'the change of the SSH server is kept on %s'
                                        % me, 'info')
                    elif what == 'back':
                        row['back_id'] = extra['id']
                        got = root_ask('sshd.ask', 'sshd.json', {'do': 'back', 'why': 'asked'}, 60)
                        continue
                    else:
                        got = root_ask('sshd.ask', 'sshd.json', {'do': 'read'}, 60)
                    row.update(radius=got.get('radius') or {}, gate=dict(SSH_GATE_STATE))
                    row.update(values=got.get('values') or {}, there=got.get('there'),
                               dropins=got.get('dropins'), keys=got.get('keys'),
                               trial=got.get('trial') or {}, selinux=got.get('selinux') or '')
                    if what != 'apply':
                        # A read that failed is gone once one gets through (1.0.342): kept, the
                        # helper busy a minute with SELinux's module left it on the page for good.
                        row['error'] = '' if what != 'read' or row.get('error_read') else row.get('error', '')
                        row.pop('error_read', None)
                except ValueError as e:
                    if what == 'apply':
                        row.pop('error_read', None)
                        row.update(failed=c['hash'], error=str(e)[:300])
                        store.add_event('settings', 'the SSH server was not changed on %s: %s'
                                        % (me, e), 'bad')
                    else:
                        row['error'] = str(e)[:300]
                        row['error_read'] = what in ('read', 'went-back')
            HOST_WORK['sshd_read'] = time.time()
            row['at'] = time.time()
            store.set_meta('host:sshd:now:' + me, json.dumps(row))
        except Exception as e:                          # noqa: BLE001
            log_sparing('sshd', 'the SSH server: %s' % e, 'warn', every=600)
        finally:
            HOST_WORK['sshd'] = False
    threading.Thread(target=go, name='otp-sshd', daemon=True).start()


# -- on a schedule (1.0.164) ---------------------------------------------------------------
# Updates in a window of their own - only the security ones, or all - one
# node at a time as by hand, restarted where needed; a look for updates every
# day; and a restart of the nodes in a window, one after the other. One node
# starts each (claim_once on the day); a run that cannot start (a node down,
# something going on) is said in the events, not tried over and over.
def _due(every, day, at, now=None):
    """(due now, the id of this window) for a schedule of HH:MM on a day."""
    n = datetime.fromtimestamp(now or time.time())
    try:
        hh, mm = (int(x) for x in str(at or '04:45').split(':', 1))
    except ValueError:
        hh, mm = 4, 45
    if every == 'weekly' and n.isoweekday() != int(day or 7):
        return False, ''
    if every == 'monthly' and n.day != 1:
        return False, ''
    return (n.hour, n.minute) >= (hh, mm), n.strftime('%Y-%m-%d')


def osup_settling(store):
    """An update going on, or a node still looking (again) for updates - what
    says which node needs a restart is not known yet (1.0.168)."""
    if osup_plan(store).get('state') == 'running':
        return True
    for n in host_nodes(store):
        chk = _meta_json(store, 'host:osup:check:' + n) or {}
        if chk.get('state') == 'running':
            return True
        for r in node_key_rows(store, 'host:osup:checkwant', n):
            a = json_obj(r['v'])
            if a is None:
                continue
            if a.get('id') and a['id'] not in (chk.get('asked') or []) and \
                    time.time() - fnum(a.get('at')) < 900:
                return True
    return False


def osup_sched_tick(daemon):
    store = daemon.store
    if not alerts_lead(store):
        return
    by = 'otp (on a schedule)'
    if CONFIG.get('osup_check'):
        due, day = _due('daily', '', CONFIG.get('osup_check_at'))
        if due and store.get_meta('osup:check:day') != day and \
                claim_once(store, 'osup:check:day', day):
            alive = [n for n, a in host_alive(store).items() if a]
            try:
                osup_check_ask(store, alive, by)
            except ValueError as e:
                log('the daily look for updates: %s' % e, 'warn')
    if CONFIG.get('osup_auto'):
        due, day = _due(CONFIG.get('osup_auto_every') or 'weekly', CONFIG.get('osup_auto_day'),
                        CONFIG.get('osup_auto_at'))
        if due and store.get_meta('osup:auto:day') != day and \
                claim_once(store, 'osup:auto:day', day):
            try:
                osup_start(store, None, CONFIG.get('osup_auto_reboot') or 'auto', by,
                           security=(CONFIG.get('osup_auto_what') or 'security') == 'security')
            except ValueError as e:
                store.add_event('settings', 'the update of the system on a schedule did not '
                                'start: %s' % e, 'bad')
    if CONFIG.get('power_auto'):
        due, day = _due(CONFIG.get('power_auto_every') or 'weekly', CONFIG.get('power_auto_day'),
                        CONFIG.get('power_auto_at'))
        # Not while an update or a look for updates is still going on: the
        # nodes that need a restart are known only after it (1.0.168).
        if due and store.get_meta('power:auto:day') != day and not osup_settling(store) and \
                claim_once(store, 'power:auto:day', day):
            nodes = host_nodes(store)
            if CONFIG.get('power_auto_needed', 1):
                nodes = [n['name'] for n in osup_view(store)['nodes'] if n.get('reboot')]
            if not nodes:
                store.add_event('settings', 'the restart on a schedule: no node needs one', 'info')
                return
            try:
                power_ask(store, 'reboot', nodes, 'rolling', by, keep_service=True)
                store.add_event('settings', 'the restart on a schedule: %s, one after the other'
                                % ', '.join(nodes), 'warn')
            except ValueError as e:
                store.add_event('settings', 'the restart on a schedule did not start: %s' % e,
                                'bad')
