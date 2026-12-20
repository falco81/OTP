"""1.0.370: --ha-status says a broken or stalled replication; --pg-checksums [status|on]."""
import pathlib, sys
P = pathlib.Path('/home/claude/build/parts')


def sub(f, pairs):
    p = P / f
    s = p.read_text()
    for a, b in pairs:
        if s.count(a) != 1:
            sys.exit('%s: %d of %r' % (f, s.count(a), a[:70]))
        s = s.replace(a, b)
    p.write_text(s)


sub('95_cli.py', [("        if store.db.engine != 'postgres':\n            print(pal.dim('  one node: a cluster needs PostgreSQL - see otp --ha-setup'))\n        rep = ha_repl_state(store)",
    "        if store.db.engine != 'postgres':\n            print(pal.dim('  one node: a cluster needs PostgreSQL - see otp --ha-setup'))\n        if CONFIG.get('ha_mode') == 'replicated' and store.db.engine == 'postgres':\n            try:\n                repl_far_look(store, force=True)     # what comes in does not: asked of the other (1.0.370)\n            except Exception:                           # noqa: BLE001\n                pass\n        rep = ha_repl_state(store)"), (
    """            if rep.get('lost'):
                print(pal.bad_line('the other node was away too long: rebuild it from this one '
                                   '(otp --ha-resync --yes, there)'))
        return 0""",
    """            if rep.get('lost'):
                print(pal.bad_line('the other node was away too long: rebuild it from this one '
                                   '(otp --ha-resync --yes, there)'))
            # Broken, or not taken past the grace (1.0.370): what was 'running' for a day.
            for x in rep.get('stalled') or []:
                if x.get('broken'):
                    other = rep.get('peer_name') or rep['peer']
                    pub, sub_ = ((node_name(), other) if x.get('dir') == 'out'
                                 else (other, node_name()))
                    print(pal.bad_line('the replication from %s to %s is BROKEN: %s' % (
                        pub, sub_, x.get('words') or '')))
                    print(pal.dim('  nothing comes over until %s is rebuilt from %s: on %s, '
                                  'otp --maintenance on; otp --ha-resync --yes; otp --maintenance off'
                                  ' - or Settings → High availability → Rebuild' % (sub_, pub, sub_)))
                else:
                    print(pal.bad_line(x.get('words') or 'replication stands'))
        return 0"""), (
    """    g.add_argument('--ha-compare', action='store_true',""",
    """    g.add_argument('--pg-checksums', nargs='?', const='status', choices=('status', 'on'),
                   help='the data checksums of this node\\'s PostgreSQL: status, or on (as root, '
                        '--yes; PostgreSQL stopped a moment - in a cluster one node at a time, '
                        'the other answering)')
    g.add_argument('--ha-compare', action='store_true',"""), (
    """    if args.ha_setup or args.ha_join or args.ha_bundle or args.trusted_proxy or args.ha_resync \\
            or args.ha_standalone:
        return cli_ha(args, pal)""",
    """    if args.ha_setup or args.ha_join or args.ha_bundle or args.trusted_proxy or args.ha_resync \\
            or args.ha_standalone:
        return cli_ha(args, pal)
    if args.pg_checksums:
        return cli_pg_checksums(args, pal)          # 1.0.370"""), (
    """def cli_ha_standalone(args, pal):""",
    """def pg_checksums_tool(port):
    \"\"\"pg_checksums of the PostgreSQL that answers on `port`: its own major version's.\"\"\"
    try:
        major = int(pg_admin('SHOW server_version_num', port)) // 10000
    except Exception:                                   # noqa: BLE001
        major = 0
    looked = ['/usr/lib/postgresql/%d/bin/pg_checksums' % major, '/usr/pgsql-%d/bin/pg_checksums' % major]
    for p in looked:
        if major and os.path.exists(p):
            return p
    found = shutil.which('pg_checksums')
    if found:
        try:
            said = subprocess.run([found, '--version'], capture_output=True, text=True, timeout=10).stdout
            m = re.search(r'(\\d+)', said or '')
            if not major or (m and int(m.group(1)) == major):
                return found
        except (OSError, subprocess.SubprocessError):
            pass
    return ''


def _pg_stop_start(port, what):
    \"\"\"PostgreSQL on this machine stopped or started: its one systemd unit, or its cluster.\"\"\"
    unit = tune_restart_unit()
    if what == 'start' and not unit:
        unit = PG_SUMS_UNIT.get('unit') or ''
    if unit:
        if what == 'stop':
            PG_SUMS_UNIT['unit'] = unit
        r = subprocess.run(['systemctl', what, unit], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise ValueError('systemctl %s %s: %s' % (what, unit, (r.stderr or r.stdout).strip()[-300:]))
        return unit
    if shutil.which('pg_lsclusters'):
        for line in subprocess.run(['pg_lsclusters', '-h'], capture_output=True,
                                   text=True).stdout.splitlines():
            f = line.split()
            if len(f) >= 3 and f[2] == str(port):
                r = subprocess.run(['pg_ctlcluster', f[0], f[1], what], capture_output=True, text=True,
                                   timeout=300)
                if r.returncode != 0:
                    raise ValueError('pg_ctlcluster %s %s %s: %s' % (
                        f[0], f[1], what, (r.stderr or r.stdout).strip()[-300:]))
                return 'cluster %s/%s' % (f[0], f[1])
    raise ValueError('no single service of PostgreSQL was found on this machine to %s' % what)


PG_SUMS_UNIT = {}


def cli_pg_checksums(args, pal):
    \"\"\"The data checksums of this node's PostgreSQL (1.0.370): said, or switched on - PostgreSQL
    stopped cleanly a moment, pg_checksums --enable over its files, started again. In a cluster
    one node at a time: this one in maintenance, the other answering RADIUS meanwhile.\"\"\"
    if os.geteuid() == 0:
        os.environ['OTP_STAY_ROOT'] = '1'
    load_config(saved=None)
    store = Storage(open_db())
    store.on_event = cli_event_spool
    if store.db.engine != 'postgres':
        raise SystemExit('otp: the database is %s - data checksums are PostgreSQL\\'s' % store.db.engine)
    if args.pg_checksums == 'status':
        for n in db_sums_view(store) or []:
            if n.get('unknown') or n.get('error'):
                print(pal.dim('  %-14s not known yet%s' % (n.get('name'), (': ' + n['error']) if n.get('error') else
                                                         ' (its health row says it within a few minutes of 1.0.370 there)')))
                continue
            line = '%-14s data checksums %s, database %s%s' % (
                n.get('name'), 'ON' if n.get('on') else 'off', bytes_words(int(n.get('size') or 0)),
                ', %d page(s) found changed by the storage' % n['failures'] if n.get('failures') else '')
            print((pal.ok_line if n.get('on') and not n.get('failures') else pal.bad_line)(line))
        if not all(n.get('on') for n in db_sums_view(store) or []):
            print(pal.dim('  switch them on, one node at a time: sudo otp --pg-checksums on --yes'))
        return 0
    if os.geteuid() != 0:
        raise SystemExit('otp: --pg-checksums on is run as root (sudo otp --pg-checksums on --yes)')
    if db_agent_here():
        raise SystemExit('otp: PostgreSQL of this node is on its database server (%s): switch the '
                         'checksums on there, by PostgreSQL\\'s own pg_checksums --enable' % db_agent_db_host())
    host = str(CONFIG.get('db_host') or '').lower()
    if host not in ('', 'localhost', '127.0.0.1', '::1', socket.gethostname().lower()):
        raise SystemExit('otp: PostgreSQL runs on another machine (%s) - switch the checksums on '
                         'there, by its own pg_checksums --enable' % host)
    port = int(CONFIG.get('db_port') or 5432)
    try:
        on = str(pg_admin('SHOW data_checksums', port)).strip() == 'on'
        datadir = pg_admin('SHOW data_directory', port).strip()
        size = int(pg_admin('SELECT pg_database_size(current_database())', port, db=CONFIG.get('db_name') or 'otp') or 0)
    except ValueError as e:
        raise SystemExit('otp: PostgreSQL could not be asked: %s' % e)
    if on:
        print(pal.ok_line('the data checksums of %s are on already' % node_name()))
        return 0
    tool = pg_checksums_tool(port)
    if not tool:
        raise SystemExit('otp: pg_checksums of this PostgreSQL is not installed (dnf install '
                         'postgresql-server / apt install postgresql-NN) - nothing was changed')
    ha = CONFIG.get('ha_mode') == 'replicated'
    others = others_in_service(store) if ha else []
    if ha and not others:
        raise SystemExit('otp: the other node is not in service now - it answers RADIUS while this '
                         'one\\'s PostgreSQL is stopped. Nothing was changed.')
    if ha:
        st = ha_repl_state(store)
        if (st.get('broken') or []):
            raise SystemExit('otp: the replication between the nodes is broken - rebuild first '
                             '(otp --ha-status says how). Nothing was changed.')
    if not args.yes:
        print(pal.head('data checksums on %s' % node_name()))
        print(pal.dim('  PostgreSQL is stopped cleanly, pg_checksums writes a checksum into every '
                      'page of it (%s here, about %s), and it is started again.' % (
                          bytes_words(size), human_span(max(5, size // (150 << 20))))))
        if ha:
            print(pal.dim('  %s is in maintenance meanwhile: %s answers RADIUS. Then the other node, '
                          'the same way, on it.' % (node_name(), ', '.join(others))))
        else:
            print(pal.bad_line('a single server: RADIUS and the pages do not answer meanwhile'))
        raise SystemExit('otp: again with --yes')
    who = cli_who()
    was_maint = bool((maintenance_row(store) or {}).get('on'))
    if not was_maint:
        maintenance_set(store, True, 'data checksums switched on', by=who)
        print(pal.ok_line('%s: in maintenance' % node_name()))
    store.db.close()
    stopped = False
    if not os.environ.get('OTP_HA_NO_RESTART') and \\
            subprocess.run(['systemctl', 'is-active', '--quiet', 'otp']).returncode == 0:
        subprocess.run(['systemctl', 'stop', 'otp'], capture_output=True)
        stopped = True
        print(pal.dim('  otp is stopped on this node'))
    failed = None
    try:
        what = _pg_stop_start(port, 'stop')
        print(pal.dim('  PostgreSQL stopped (%s)' % what))
        t0 = time.time()
        r = None
        for runner in (['runuser', '-u', 'postgres', '--'], ['sudo', '-u', 'postgres']):
            if shutil.which(runner[0]):
                r = subprocess.run(runner + [tool, '--enable', '-D', datadir], capture_output=True,
                                   text=True, timeout=6 * 3600)
                break
        if r is None:
            failed = 'neither runuser nor sudo is on this machine'
        elif r.returncode != 0:
            failed = 'pg_checksums: %s' % (r.stderr or r.stdout).strip()[-400:]
        else:
            print(pal.dim('  every page written with its checksum (%s)' % human_span(max(1, int(time.time() - t0)))))
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        failed = str(e)
    finally:
        try:
            _pg_stop_start(port, 'start')
            for _ in range(60):
                if pg_local_running(port):
                    break
                time.sleep(1)
            print(pal.dim('  PostgreSQL started again'))
        except ValueError as e:
            failed = (failed + '; ' if failed else '') + 'PostgreSQL did not start again: %s' % e
        if stopped:
            subprocess.run(['systemctl', 'start', 'otp'], capture_output=True)
            print(pal.dim('  otp is started again on this node'))
    store = Storage(open_db())
    store.on_event = cli_event_spool
    PG_SUMS['at'] = -1e12
    now_on = str(store.db.value('SHOW data_checksums') or '').strip() == 'on'
    if failed or not now_on:
        cli_note('ha', '%s could not switch the data checksums of %s on: %s' % (
            who, node_name(), failed or 'PostgreSQL says off'), 'bad', who=who)
        print(pal.bad_line('the data checksums are not on: %s' % (failed or 'PostgreSQL says off')))
        print(pal.dim('  %s stays in maintenance - put right, then: otp --maintenance off' % node_name()))
        return 1
    if ha:
        # Replication back before the node is back (it reconnects within seconds).
        for _ in range(30):
            st = ha_repl_state(store)
            if st.get('incoming') and all(x.get('running') for x in st['incoming']) and \\
                    st.get('outgoing') and all(x.get('active') for x in st['outgoing']):
                break
            time.sleep(2)
    if not was_maint:
        maintenance_set(store, False, by=who)
        print(pal.ok_line('%s: back in service' % node_name()))
    cli_note('ha', '%s switched the data checksums of %s on' % (who, node_name()), 'warn', who=who)
    print(pal.ok_line('the data checksums of %s are on' % node_name()))
    if ha:
        print(pal.dim('  now the other node, on it: sudo otp --pg-checksums on --yes'))
    return 0


def cli_ha_standalone(args, pal):""")])
print('cli 370 ok')
