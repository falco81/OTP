"""1.0.354 (server, PARTS): bugs found in 1.0.352 and 1.0.353.
 - the directory report: with the automatic check off, every account was "not looked at"; NEW and
   "since" of a flag were the age of the whole set of flags (a lockout made an old "switched off" new);
   a directory switched off still counted; a period skipped as "all well" said "this one went";
   a fault of the alerts or of the report every minute kept the directory report from ever going;
 - the practice window: a token administrator kept to domains saw a firm of nothing to look after; the
   copy refused tests of a code after ten (the throttle's places never given back); its folder stayed."""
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


# ---- 1. each flag's own "since" ------------------------------------------------------------------
edit('60_engine.py', [
("""            'at': float(e.get('at') or 0), 'since': float(e.get('since') or e.get('at') or 0),""",
 """            'at': float(e.get('at') or 0), 'since': float(e.get('since') or e.get('at') or 0),
            # Since when each flag (1.0.354): the whole set's "since" moved with any flag of it.
            'fs': {k: fnum(v) for k, v in odict(e.get('fs')).items() if k in DIR_FLAGS and fnum(v)},"""),
])
edit('80_daemon.py', [
("""                row = {'f': ' '.join(flags), 'at': int(now),
                       'since': int(was['since']) if was and was['f'] == flags and was.get('since')
                       else int(now)}""",
 """                row = {'f': ' '.join(flags), 'at': int(now),
                       'since': int(was['since']) if was and was['f'] == flags and was.get('since')
                       else int(now)}
                # Each flag's own (1.0.354): kept while the flag stays, whatever else comes and goes;
                # a state written before kept its "since" for the flags it had.
                if flags:
                    row['fs'] = {f: int((was or {}).get('fs', {}).get(f) or (was or {}).get('since') or now)
                                 if was and f in was['f'] else int(now) for f in flags}"""),
])

# ---- 2. the report's data --------------------------------------------------------------------------
edit('88z_alerts.py', [
("""    dirs = {str(r.get('name') or '').lower() for r in db.rows('SELECT name FROM directories')}""",
 """    # Only those in use (1.0.354), as the daemon looks: one switched off left its owners "never looked at".
    dirs = {str(r.get('name') or '').lower() for r in db.rows('SELECT name, enabled FROM directories')
            if r.get('enabled') is None or int(r.get('enabled') or 0)}"""),
("""        if not every or now - st['at'] > 2 * every + 3600:
            out['unchecked'].append(dict(row, at=st['at']))""",
 """        # Not looked at for long: only while it is looked at by itself (1.0.354) - with that off,
        # every account was "not looked at", right after Look now too.
        if every and now - st['at'] > 2 * every + 3600:
            out['unchecked'].append(dict(row, at=st['at']))"""),
("""        for f in st['f']:
            out[f].append(row)""",
 """        for f in st['f']:
            out[f].append(dict(row, since=st['fs'].get(f) or st['since']))"""),
# ---- 3. a period skipped: not "went"
("""                        entry = dirrep_send(store, reader=daemon.reader(), scheduled=True)
                        if not entry.get('ok') and entry.get('queued') != 'waiting':""",
 """                        entry = dirrep_send(store, reader=daemon.reader(), scheduled=True)
                        # Kept as done, said as not sent (1.0.354): "this one went" it said. One that went
                        # after one skipped (the period given back) is no longer "skipped".
                        if entry.get('skipped') or store.get_meta('dirrep:quiet') == pid:
                            store.set_meta('dirrep:quiet', pid if entry.get('skipped') else '')
                        if not entry.get('ok') and entry.get('queued') != 'waiting':"""),
("""                       'sent': store.get_meta('dirrep:sent') == report_period(key='dirrep')[2],""",
 """                       'sent': _dirrep_went(store)[0], 'quiet': _dirrep_went(store)[1],"""),
("""def alerts_view(store):""",
 """def _dirrep_went(store):
    \"\"\"(went, skipped) of this period of the directory report (1.0.354).\"\"\"
    pid = report_period(key='dirrep')[2]
    done = store.get_meta('dirrep:sent') == pid
    quiet = done and store.get_meta('dirrep:quiet') == pid
    return done and not quiet, quiet


def alerts_view(store):"""),
# ---- 4. the alerts' fault no longer keeps the reports from going
("""            if CONFIG.get('alerts') or CONFIG.get('report'):
                cur = alerts_evaluate(store)['now']""",
 """            if CONFIG.get('alerts') or CONFIG.get('report'):
                # A fault here (1.0.354) no longer ends the tick: the reports after it went never.
                try:
                    cur = alerts_evaluate(store)['now']
                except Exception as e:                  # noqa: BLE001
                    log_sparing('alerts', 'the alerts: %s' % e, 'warn', every=900)"""),
])

# the report's block in a try of its own: the directory report after it goes whatever it met
p = PARTS / '88z_alerts.py'
s = p.read_text()
a = "            if CONFIG.get('report') and report_due() and \\\n"
z = "            # The directory report (1.0.352): as the report"
i, j = s.index(a), s.index(z)
assert s.count(a) == 1 and i < j
block = s[i:j]
inner = ''.join(('    ' + ln if ln.strip() else ln) for ln in block.splitlines(True))
s = s[:i] + "            try:\n" + inner + \
    "            except Exception as e:                      # noqa: BLE001\n" + \
    "                # Its own (1.0.354): a fault of the report each minute kept the directory report back.\n" + \
    "                log_sparing('report-fail', 'the report: %s' % e, 'warn', every=3600)\n" + s[j:]
p.write_text(s)

# ---- 5. the practice window (1.0.353) --------------------------------------------------------------
edit('90v_preview.py', [
# a token administrator kept to domains: the made-up firm's stand for them - every token was out of them
("""    roles = {req['r']: req['m']}
    st.set_meta(RBAC_META, json.dumps({'roles': roles, 'scope': {'tokenadmin': req.get('s') or []},""",
 """    roles = {req['r']: req['m']}
    # Kept to domains (1.0.354): the firm's own stand for them, partner.example is outside them - the
    # domains themselves (dpmo.cz) left every token of corp.example out, and nothing could be done.
    scope = [PREVIEW_FIRM] if req.get('s') else []
    st.set_meta(RBAC_META, json.dumps({'roles': roles, 'scope': {'tokenadmin': scope},"""),
("""    try:
        d.tokens.enroll_sent('ext.audit@' + PREVIEW_FIRM,""",
 """    # Another firm's few (1.0.354): what a token administrator kept to domains does not look after.
    for u, full in (('jdoe', 'John Doe'), ('asmith', 'Alice Smith'), ('mbrown', 'Mark Brown')):
        d.tokens.enroll('%s@%s' % (u, PREVIEW_OTHER), 'admin.demo', display=full,
                        note='Partner firm')
    try:
        d.tokens.enroll_sent('ext.audit@' + PREVIEW_FIRM,"""),
("""PREVIEW_FIRM = 'corp.example'""",
 """PREVIEW_FIRM = 'corp.example'
PREVIEW_OTHER = 'partner.example'"""),
# the places of the throttle given back, as a request of the pages gives them: ten tests of a code and
# the copy refused every further one (429)
("""        self.client_address = ('192.0.2.10', 50000)""",
 """        self.client_address = ('192.0.2.10', 50000)
        self._held, self._failed = None, False"""),
("""    h = _PreviewHandler(st, d, method, path, args, token, body)
    try:
        got = fn(h)""",
 """    h = _PreviewHandler(st, d, method, path, args, token, body)
    try:
        return _pv_call_in(h, fn)
    finally:
        try:
            h._release()
        except Exception:                               # noqa: BLE001
            pass


def _pv_call_in(h, fn):
    try:
        got = fn(h)"""),
# the made-up firm's sender (Mail texts said "vm <>")
("""    load_config(saved=None)
    sealing_key(make=True)
    st = Storage(open_db())""",
 """    load_config(saved=None)
    CONFIG.update(mail_from='otp@' + PREVIEW_FIRM, mail_from_name='Corp OTP')    # (1.0.354) only here
    sealing_key(make=True)
    st = Storage(open_db())"""),
# its folder gone with it, when it ends by itself - it stayed until it was asked again
("""        out.write((json.dumps(got, default=str) + '\\n').encode('utf-8'))
        out.flush()
    sys.exit(0)""",
 """        out.write((json.dumps(got, default=str) + '\\n').encode('utf-8'))
        out.flush()
    top = os.environ.get('OTP_STATE', '')
    if top.startswith(os.path.join(tempfile.gettempdir(), 'otp-practice-')):
        shutil.rmtree(top, True)
    sys.exit(0)"""),
])
print('p354 server ok')
