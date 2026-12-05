"""1.0.348 (server, PARTS): a backup put back on a cluster that runs - the codes used and the sign-ins
ended on the other node meanwhile kept, a copy whose tokens the cluster's key cannot open refused before
anything is replaced, the command line's restore said to both nodes, the job's word kept fresh through a
long load, a machine in use with no tokens not taken for one installed anew, the command line's copies read
at one moment; RADIUS: a node busy at the directory steps aside to the other node, Status-Server says alive
only with the database there, an empty password counted as no guess."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(name, pairs):
    p = PARTS / name
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (name, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


# ---- 1. load_tables over a database in use: sessions and used codes as they are at that moment ----
edit('20_db.py', [
("""def load_tables(db, src, keep_logs=True, say=None):""",
 """def load_tables(db, src, keep_logs=True, say=None, live=False):"""),
("""            return _load_tables_held(db, src, keep_logs, say, gzip)""",
 """            return _load_tables_held(db, src, keep_logs, say, gzip, live)"""),
("""def _load_tables_held(db, src, keep_logs, say, gzip):""",
 """def _load_tables_held(db, src, keep_logs, say, gzip, live=False):"""),
("""            counts = _load_tables(db, src, keep_logs, say, gzip)""",
 """            counts = _load_tables(db, src, keep_logs, say, gzip, live)"""),
("""def _load_tables(db, src, keep_logs, say, gzip):
    counts = {}
    batch, keys, table, have = [], None, None, set()

    def flush():
        if table and batch:
            db.insert_many(table, keys, batch)""",
 """# Put back over a database in use (live, 1.0.348): who is signed in is left as it is, and the codes
# used up are added to, never emptied. Read before the load and written again after it, a code used on
# the other node during a long load came in by replication, was emptied with the table - on both nodes -
# and was good again; a sign-out there was undone.
LOAD_LIVE_KEEP = ('sessions',)
LOAD_LIVE_ADD = ('token_once',)


def _load_ignore_sql(db, table, keys):
    cols = ', '.join(keys)
    marks = ', '.join('?' for _ in keys)
    if db.engine == 'mariadb':
        return 'INSERT IGNORE INTO %s (%s) VALUES (%s)' % (table, cols, marks)
    if db.engine == 'sqlite':
        return 'INSERT OR IGNORE INTO %s (%s) VALUES (%s)' % (table, cols, marks)
    return 'INSERT INTO %s (%s) VALUES (%s) ON CONFLICT DO NOTHING' % (table, cols, marks)


def _load_tables(db, src, keep_logs, say, gzip, live=False):
    counts = {}
    batch, keys, table, have = [], None, None, set()

    def flush():
        if table and batch and live and table in LOAD_LIVE_ADD:
            # Its own numbers (id) left out: one of the copy's taken by a row of now would have
            # dropped the copy's code with it.
            pick = [i for i, k in enumerate(keys) if k.lower() != 'id']
            sql = _load_ignore_sql(db, table, [keys[i] for i in pick])
            for row in batch:
                db.run(sql, tuple(row[i] for i in pick))
            counts[table] += len(batch)
            if say:
                say(table, counts[table])
            del batch[:]
            return
        if table and batch:
            db.insert_many(table, keys, batch)"""),
("""                if table not in TABLES or (not keep_logs and table in ('radius_log', 'otp_log')):
                    table = None
                    continue""",
 """                if table not in TABLES or (not keep_logs and table in ('radius_log', 'otp_log')) or \\
                        (live and table in LOAD_LIVE_KEEP):
                    table = None
                    continue"""),
("""                else:
                    db.run('DELETE FROM %s' % table)
                have = set(c.lower() for c in db.columns(table))""",
 """                elif not (live and table in LOAD_LIVE_ADD):
                    db.run('DELETE FROM %s' % table)
                have = set(c.lower() for c in db.columns(table))"""),
# ---- 6. a copy made on the command line read at one moment too ----
("""    snap = child and _dump_snapshot_begin(db)""",
 """    # The command line's too (1.0.348): otp --backup, --rbackup-now and the copy made before
    # otp --restore read table by table while the service and the other node wrote.
    snap = (child or (tables is None and DAEMON_DB[0] is None and not getattr(db, 'in_tx', False))) \\
        and _dump_snapshot_begin(db)"""),
])

# ---- 2. a copy without its key whose tokens the cluster cannot open: refused before anything ----
edit('85_dbfiles.py', [
("""        load_tables(store.db, path)
    elif kind == 'sqlite':""",
 """        load_tables(store.db, path, live=True)
    elif kind == 'sqlite':"""),
("""            load_tables(store.db, tmp)""",
 """            load_tables(store.db, tmp, live=True)"""),
("""    if live_sessions is not None:
        try:
            store.db.run('DELETE FROM sessions')""",
 """    # A dump replaced the table whole; a copy (read in live) left it as it is (1.0.348) - written
    # again from what was read before, a sign-out on the other node meanwhile came undone.
    if live_sessions is not None and kind in ('mariadb', 'postgres'):
        try:
            store.db.run('DELETE FROM sessions')"""),
("""    safety = make_backup(store, 'before putting %s back, by %s' % (from_name or 'a file', by))""",
 """    # No key came with it (an upload, a kept copy whose .key went, otp --restore with none beside):
    # in a cluster its tokens are tried with the key both nodes use before anything is replaced
    # (1.0.348). Put back, every token was refused on both nodes, and the copy with the right key
    # was then refused as sealed with another key - only the copy made before it helped.
    if in_cluster(store) and not re.match(r'^[0-9a-f]{64}\\Z', key_hex):
        try:
            sample = copy_token_sample(path, kind)
        except Exception:                               # noqa: BLE001
            sample = []
        if sample and not any(unseal_secret(sec, token_bind(nm)) for nm, sec in sample):
            raise ValueError('no key came with this copy and its tokens do not open with the key '
                             'both nodes use: in a cluster it cannot be put back - every token '
                             'would be refused on both nodes. Put it back with its .key file '
                             '(the key must be the cluster\\'s), or a copy made in this cluster')
    safety = make_backup(store, 'before putting %s back, by %s' % (from_name or 'a file', by))"""),
("""RESTORE_ONE = threading.Lock()
""",
 """RESTORE_ONE = threading.Lock()


def copy_token_sample(path, kind, n=5):
    \"\"\"Up to n (name, secret) of the tokens in a copy (gzip JSON lines) or an SQLite file (1.0.348).\"\"\"
    out = []
    if kind == 'sqlite':
        import sqlite3
        con = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
        try:
            for name, sec in con.execute("SELECT name, secret FROM tokens WHERE secret IS NOT NULL "
                                         "AND secret <> '' ORDER BY id LIMIT %d" % int(n)):
                out.append((name, sec))
        finally:
            con.close()
        return out
    if kind != 'copy':
        return out
    import gzip
    inside = False
    with gzip.open(str(path), 'rt', encoding='utf-8') as f:
        f.readline()
        for line in f:
            got = json.loads(line)
            if set(got.keys()) == {'table'}:
                if inside:
                    break
                inside = got['table'] == 'tokens'
                continue
            if inside and got.get('secret'):
                out.append((got.get('name'), got.get('secret')))
                if len(out) >= n:
                    break
    return out
"""),
# ---- 4. the job's word kept fresh while the load holds the main connection ----
("""            def _beat():
                while not beat.wait(30):
                    job_publish(said)""",
 """            def _beat():
                apart = {}
                try:
                    while not beat.wait(30):
                        job_publish_apart(said, apart)
                finally:
                    job_apart_close(apart)"""),
])

edit('87_ha.py', [
("""def job_read():
    \"\"\"The job as the database has it - this node's, or the other's.\"\"\"""",
 """def job_publish_apart(job, apart):
    \"\"\"Said again every half minute - on a connection of its own while a copy is being loaded
    (1.0.348): the load holds the main one from its first row to its last, the word went stale after
    five minutes, and the other node took the job for dead and began one of its own.\"\"\"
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
        log_sparing('job-apart', 'the job\\'s word could not be said again: %s' % e, 'warn')


def job_apart_close(apart):
    d = apart.pop('db', None)
    if d is not None:
        try:
            d.close()
        except Exception:                               # noqa: BLE001
            pass


def job_read():
    \"\"\"The job as the database has it - this node's, or the other's.\"\"\""""),
])

edit('80_daemon.py', [
("""        while DB_JOB.get('running'):
            time.sleep(30)
            if DB_JOB.get('running'):
                job_publish({k: v for k, v in DB_JOB.items() if not k.startswith('_')})""",
 """        apart = {}
        try:
            while DB_JOB.get('running'):
                time.sleep(30)
                if DB_JOB.get('running'):
                    job_publish_apart({k: v for k, v in DB_JOB.items() if not k.startswith('_')}, apart)
        finally:
            job_apart_close(apart)"""),
])

# ---- 3. the command line's restores said to both nodes ----
edit('95_cli.py', [
("""        try:
            got = rb_restore(store, path, password, cli_who(),""",
 """        # Said to the other node and to this node's service (1.0.348): without the store known
        # here, the job was never written - the other node could put back or erase at once.
        HA_STORE['store'] = HA_STORE.get('store') or store
        try:
            got = rb_restore(store, path, password, cli_who(),"""),
("""        try:
            got = db_file_restore(store, args.restore, cli_who(),""",
 """        HA_STORE['store'] = HA_STORE.get('store') or store       # (1.0.348, as above)
        try:
            got = db_file_restore(store, args.restore, cli_who(),"""),
])

# ---- 5. a machine in use with no tokens is not one installed anew ----
edit('86b_rbackup.py', [
("""            fresh = not int(store.db.value('SELECT COUNT(*) FROM tokens') or 0)
        except Exception:                               # noqa: BLE001
            fresh = False""",
 """            fresh = not int(store.db.value('SELECT COUNT(*) FROM tokens') or 0)
            # Its tokens taken away by mistake - the very day a backup is put back (1.0.348): a
            # machine with events older than a day was in use, and the local users and SSH keys
            # taken away since the backup (a key withdrawn) came back.
            if fresh:
                oldest = store.db.value('SELECT MIN(ts) FROM events')
                if oldest and time.time() - float(oldest) > 86400:
                    fresh = False
        except Exception:                               # noqa: BLE001
            fresh = False"""),
])

# ---- RADIUS ----
edit('70_radius_server.py', [
("""        why = '' if getattr(e, 'held', False) or getattr(e, 'refused', False) else \\
            clock_dir_failover(self.store)
        if why:
            d.silent = why""",
 """        why = '' if getattr(e, 'refused', False) else clock_dir_failover(self.store)
        if why and getattr(e, 'held', False):
            # This node's own limit (1.0.348): with the other node well and reaching the directory,
            # left to it - refused, FTD, UAG and the Connection Server took it as the last word and
            # a right password and code failed in a morning's crowd.
            why = 'this node is busy at the directory - the other node answers'
        if why:
            d.silent = why"""),
("""        self.count('status')
        return build_reply(pkt, ACCESS_ACCEPT, [attr_bytes('Reply-Message', 'otp is alive')],
                           secret, True)""",
 """        if not self.status_db_ok():
            return None
        self.count('status')
        return build_reply(pkt, ACCESS_ACCEPT, [attr_bytes('Reply-Message', 'otp is alive')],
                           secret, True)

    def status_db_ok(self):
        \"\"\"Alive only with the database there (1.0.348): without it no sign-in is answered, and a
        balancer asking Status-Server sent them all here. Asked at most every 5 s.\"\"\"
        now = time.time()
        if now - float(DB_TROUBLE_SEEN.get('at') or 0) < 15:
            return False
        got = getattr(self, '_status_db', None)
        if got and now - got[0] < 5:
            return got[1]
        try:
            self.store.db.value('SELECT 1')
            good = True
        except Exception:                               # noqa: BLE001
            good = False
        self._status_db = (now, good)
        return good"""),
("""            if not self.ma_check(pkt, client, secret, ip, port):
                return None
            self.count('status')
            return build_reply(pkt, ACCOUNTING_RESPONSE, [], secret, True)""",
 """            if not self.ma_check(pkt, client, secret, ip, port):
                return None
            if not self.status_db_ok():
                return None
            self.count('status')
            return build_reply(pkt, ACCOUNTING_RESPONSE, [], secret, True)"""),
])

edit('72_guard.py', [
("""                     # this node's own limit of requests at the directory (1.0.265)
                     'this node is busy')""",
 """                     # this node's own limit of requests at the directory (1.0.265)
                     'this node is busy',
                     # nothing typed (1.0.348): a client asking first with no password guesses nothing
                     'the password is empty')"""),
])
print('p348 server ok')
