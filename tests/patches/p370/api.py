"""1.0.370: the pages - the other node rebuilt from here, the checksums of each node."""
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


sub('90_api.py', [(
    """            'revert': revert_view(h.store)}


def _hatls_view_safe(store):""",
    """            'revert': revert_view(h.store),
            # The other node rebuilt from here, and the checksums of each node (1.0.370).
            'peer_rebuild': ha_rebuild_said(h.store) if CONFIG.get('ha_mode') == 'replicated' else None,
            'checksums': db_sums_view(h.store)}


def db_sums_view(store):
    \"\"\"Each node's data checksums (1.0.370): this one's read now, the other's from its health row.\"\"\"
    if store.db.engine != 'postgres':
        return None
    out = []
    try:
        mine = pg_checksums_state(store)
    except Exception as e:                              # noqa: BLE001
        mine = {'error': str(e)[:200]}
    out.append(dict(mine or {}, name=node_name(), me=True))
    if CONFIG.get('ha_mode') == 'replicated':
        try:
            for r in store.db.rows("SELECT k, v FROM meta WHERE substr(k, 1, 12) = 'host:health:'"):
                nm = r['k'][12:]
                if nm == node_name():
                    continue
                row = json_obj(r.get('v')) or {}
                got = odict(row.get('pg_checksums'))
                out.append(dict(got or {}, name=nm, me=False, unknown=not got))
        except Exception:                               # noqa: BLE001
            pass
    return out


@route('GET', '/api/dbsums')
def _db_sums(h):
    h.me()
    return {'checksums': db_sums_view(h.store), 'mode': CONFIG.get('ha_mode') or '',
            'engine': h.store.db.engine}


def _hatls_view_safe(store):"""), (
    """    if act == 'resync':
        want = str(b.get('node') or '')""",
    """    if act == 'rebuild_peer':
        # The other node rebuilt from this one, asked from here (1.0.370): taken there only when
        # what comes into it does not go.
        try:
            return {'rebuild': ha_rebuild_ask(h.store, s['name'])}
        except ValueError as e:
            raise ApiError(400, str(e))
        except Exception as e:                          # noqa: BLE001
            raise ApiError(502, 'the database of the other node cannot be reached from here: %s'
                           % scrub_secret(' '.join(str(e).split()))[:300])
    if act == 'resync':
        want = str(b.get('node') or '')""")])
print('api 370 ok')
