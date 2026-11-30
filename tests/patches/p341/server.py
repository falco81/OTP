"""1.0.341 (server, PARTS): a backup tried is judged by what is in it alone - this machine's nightly
copy (Settings - The database) read through beside it, said, never what makes the backup NOT GOOD."""
import sys, pathlib
PARTS = pathlib.Path(sys.argv[1])


def edit(path, pairs):
    p = pathlib.Path(path)
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (str(p), n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


edit(PARTS / '86v_verify.py', [
("""            res['checks'].append({'what': what, 'ok': ok, 'said': said})
        elif CONFIG.get('backup_daily') and CONFIG.get('ha_mode') != 'replicated' and in_cluster(store):""",
 """            res['checks'].append({'what': what, 'ok': ok, 'said': said, 'aside': True})
        elif CONFIG.get('backup_daily') and CONFIG.get('ha_mode') != 'replicated' and in_cluster(store):"""),
("""            res['checks'].append({'what': what, 'ok': True,
                                  'said': 'none here - one database for the cluster: the night\\'s copy is made by '
                                          'the node that takes the night\\'s turn'})
        elif CONFIG.get('backup_daily'):
            res['checks'].append({'what': what, 'ok': False,
                                  'said': 'there is no nightly copy in %s' % DUMP_DIR})
    except Exception as e:                              # noqa: BLE001
        res['checks'].append({'what': 'the newest nightly copy here reads to its last line',
                              'ok': False, 'said': str(e)[:200]})
    res['ok'] = bool(res['checks']) and all(c['ok'] for c in res['checks'])""",
 """            res['checks'].append({'what': what, 'ok': True, 'aside': True,
                                  'said': 'none here - one database for the cluster: the night\\'s copy is made by '
                                          'the node that takes the night\\'s turn'})
        elif CONFIG.get('backup_daily'):
            # None yet is no fault of the backup's (1.0.341): it carries a copy of the database of
            # its own, made in one moment - a backup with nothing wrong in it was NOT GOOD, alerted
            # and said so after every one, until the night's copy was made here.
            res['checks'].append({'what': what, 'ok': True, 'aside': True,
                                  'said': 'none here yet - not needed: the backup has its own copy of the '
                                          'database'})
    except Exception as e:                              # noqa: BLE001
        res['checks'].append({'what': 'the newest nightly copy here reads to its last line',
                              'ok': False, 'aside': True, 'said': str(e)[:200]})
    # The backup judged by what is in it (1.0.341): this machine's nightly copy is beside it - a bad
    # one said, as a warning of its own, never what puts the backup in doubt.
    res['ok'] = bool([c for c in res['checks'] if not c.get('aside')]) and \\
        all(c['ok'] or c.get('aside') for c in res['checks'])"""),
("""    bad = [c['what'] + (': ' + c['said'] if c['said'] else '') for c in res['checks'] if not c['ok']]
    store.add_event('backups', 'the backup %s at %s was tried: %s' % (
        res.get('file') or '?', t['name'], 'it can be put back' if res['ok'] else
        'NOT GOOD - ' + '; '.join(bad)), 'info' if res['ok'] else 'bad', who=by)""",
 """    bad = [c['what'] + (': ' + c['said'] if c['said'] else '') for c in res['checks']
           if not c['ok'] and not c.get('aside')]
    beside = [c['what'] + (': ' + c['said'] if c['said'] else '') for c in res['checks']
              if not c['ok'] and c.get('aside')]
    store.add_event('backups', 'the backup %s at %s was tried: %s%s' % (
        res.get('file') or '?', t['name'], 'it can be put back' if res['ok'] else
        'NOT GOOD - ' + '; '.join(bad),
        ('; beside it, not part of the backup: ' + '; '.join(beside)) if beside else ''),
        ('warn' if beside else 'info') if res['ok'] else 'bad', who=by)"""),
])
