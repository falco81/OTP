"""1.0.366: the helpdesk module's source for otp, made from acme's helpdesk.py (the kit
acme-helpdesk-jira-kit, acme 1.0.195) - run once, its output (helpdesk_src.py beside it) is the
record that server.py puts into build/parts/88j_helpdesk.py.

    python3 -I make_src.py KIT/source/server-python/helpdesk.py KIT/source/i18n/cs-helpdesk.json

What changes: the categories are otp's (the keys of alert_problems), only the gravest on; the
advice is otp's; nothing of acme's certificates, targets and jobs is read (the details of a
problem are what the alerts say, the attachment the warnings of the last day); "acme" is "otp"
in every word, label and file name; the words are put in Czech from the kit's own translation.
The module is run in a namespace of its own (otp's globals as E), so no name of it meets one
of otp's.
"""
import json
import os
import re
import sys

src = open(sys.argv[1], encoding='utf-8').read()
cs = json.load(open(sys.argv[2], encoding='utf-8'))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'helpdesk_src.py')


def cut(s, start, end, new):
    """The text from `start` (included) to `end` (not included) put as `new`."""
    i = s.index(start)
    j = s.index(end, i)
    return s[:i] + new + s[j:]


# -- what acme took from its own library
src = src.replace('from acmelib import engine as E\n', '# E: otp\'s own globals, given when the module is made (88j_helpdesk.py)\n')

# -- the categories: otp's problems. Only what stops sign-ins or loses data is on, faults only.
CATS = r'''CATEGORIES = [
    ('radius', 'RADIUS not answering', 'A node holds no RADIUS port: sign-ins through it do not '
     'pass.', 'plug', ('radius:',),
     {'on': True, 'level': 'bad', 'delay_min': 5, 'priority': 'Highest'}),
    ('cluster', 'Nodes and the cluster', 'A node not heard from, the nodes apart, the VIP '
     'address, two nodes under one name, a node put back to an older copy of its disk.',
     'ethernet', ('node:', 'split:', 'vip:', 'clash:', 'revert:'),
     {'on': True, 'level': 'bad', 'delay_min': 15, 'priority': 'Highest'}),
    ('database', 'The database', 'The database in trouble, its guard, the replication down, the '
     'key that opens the tokens missing.', 'db', ('db:', 'dbguard:', 'key:', 'repl'),
     {'on': True, 'level': 'bad', 'delay_min': 10, 'priority': 'Highest'}),
    ('directory', 'Directories', 'An Active Directory none of whose servers answers: sign-ins '
     'of its realm do not pass.', 'people', ('dir:',),
     {'on': True, 'level': 'bad', 'delay_min': 15, 'priority': 'High'}),
    ('disks', 'Disks', 'A file system of a node full (or out of inodes).', 'chart',
     ('disk:',), {'on': True, 'level': 'bad', 'delay_min': 30, 'priority': 'High'}),
    ('backups', 'Backups', 'A backup that did not run, did not reach the other machine, or could '
     'not be checked.', 'archive', ('backup:', 'rbackup:', 'rbverify:'),
     {'on': True, 'level': 'bad', 'delay_min': 120, 'priority': 'High'}),
    ('certs', 'otp\'s own certificates', 'The certificate of the pages or of RADIUS ran out, or '
     'its CA did not renew it.', 'lock', ('cert:', 'ACMEPFX:'),
     {'on': True, 'level': 'bad', 'delay_min': 60, 'priority': 'High'}),
    ('radius_trouble', 'RADIUS in trouble', 'RADIUS answers, but with trouble (slow, refusing '
     'some).', 'pulse', ('radius:trouble:',),
     {'on': False, 'level': 'bad', 'delay_min': 30, 'priority': 'Medium'}),
    ('replication', 'The replication behind', 'The replication behind or with errors - it '
     'still runs.', 'refresh', ('repl:',),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('time', 'Time and clocks', 'A clock off, the time servers, the directory\'s time.',
     'clock', ('time:', 'clock:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('updates', 'Versions and updates', 'Nodes on different versions, an upgrade or a system '
     'update that failed, a restart waiting, what waits after an upgrade.', 'download',
     ('versions', 'upgrade:', 'osup:', 'reboot:', 'after:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('security', 'Security', 'The security check, high security, SELinux.', 'shield',
     ('sec:', 'hisec', 'selinux:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('delivery', 'Mail, SMS and logs', 'Mails that do not go, the SMS gateway, logs not reaching '
     'isemon or the SIEM, SNMP.', 'mail', ('mailq', 'sms:', 'ship:', 'snmp:'),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
    ('other', 'Anything else', 'What otp sees wrong that is in none of the above.', 'bell', (),
     {'on': False, 'level': 'bad', 'delay_min': 60, 'priority': 'Medium'}),
]
'''
src = cut(src, 'CATEGORIES = [', 'CAT_IDS = ', CATS)

# category_of: the longest prefix wins ('radius:trouble:' before 'radius:', 'repl:' before
# 'repl'); 'repl' alone only the key 'repl' itself (the replication down).
src = cut(src, 'def category_of(key):', '\n\n\n# ----', r'''def category_of(key):
    k = str(key or '')
    if k == 'repl':
        return 'database'
    best, cid_best = -1, 'other'
    for cid, _t, _w, _i, prefixes, _d in CATEGORIES:
        for p in prefixes:
            if p == 'repl':
                continue
            if k.startswith(p) and len(p) > best:
                best, cid_best = len(p), cid
    return cid_best''')

# -- the words of acme as otp's
src = src.replace('acme', 'otp').replace('Acme', 'Otp')
src = src.replace('ACMEPFX:', 'acme:')
# every change written to the events (so to the SIEM) with what changed, old -> new (1.0.357)
_a = """def save(store, b, by):
    c = clean(store, b)
    store.set_meta(CONFIG_KEY, json.dumps(c))
    words = 'the helpdesk (Jira) settings were changed by %s - %s' % (
        by, 'on' + (' in the trial (nothing is sent)' if c['trial'] else '') if c['on'] else 'off')
"""
assert src.count(_a) == 1
src = src.replace(_a, """def _changes(old, new):
    out = []
    for k in sorted(set(old) | set(new)):
        a, b = old.get(k), new.get(k)
        if a == b:
            continue
        if k == 'token':
            out.append('the token')
        elif isinstance(a, (bool, int, float)) and isinstance(b, (bool, int, float)) or \\
                isinstance(a, str) and isinstance(b, str) and len(a) <= 80 and len(b) <= 80 \\
                and k not in ('ca_pem', 'fields_json'):
            out.append('%s: %s -> %s' % (k, json.dumps(a), json.dumps(b)))
        else:
            out.append(k)
    return ', '.join(out)[:1500] or 'nothing'


def save(store, b, by):
    old = config_raw(store)
    c = clean(store, b)
    store.set_meta(CONFIG_KEY, json.dumps(c))
    words = 'the helpdesk (Jira) settings were changed by %s - %s; changed: %s' % (
        by, 'on' + (' in the trial (nothing is sent)' if c['trial'] else '') if c['on'] else 'off',
        _changes(old, c))
""")
# otp has no teams: no row "Team: -" in a ticket's facts
_t = "(_tr(lg, 'Node'), p.get('node') or '-'), (_tr(lg, 'Team'), team or '-'),"
assert src.count(_t) == 1
src = src.replace(_t, "(_tr(lg, 'Node'), p.get('node') or '-'),")
src = src.replace("'labels': ['otp']", "'labels': ['otp']")

# the team of a problem: otp has none
src = cut(src, 'def _owner_of(store, key, cache):', 'def route_of(', r'''def _owner_of(store, key, cache):
    """The team a problem belongs to - otp's problems are the servers', none a team's."""
    return ''


def _teams_up(store, team, cache):
    return [team.lower()] if team else []


''')

# what otp is called on the pages, its version
src = src.replace("getattr(E, 'VERSION', '')", "getattr(E, '__version__', '')")
# every call says it is otp's - the file uploads too
src = src.replace("        req.add_header('X-Atlassian-Token', 'no-check')\n",
                  "        req.add_header('X-Atlassian-Token', 'no-check')\n"
                  "        req.add_header('User-Agent', 'otp-helpdesk/1')\n", 1)

# the words in Czech: the kit's own translation (a sentence of otp's own is kept in English)
src = cut(src, 'def _tr(lang, words):', 'HOWTO = {', r'''def _tr(lang, words):
    if lang != 'cs':
        return words
    got = CS.get(words)
    if got:
        return got
    for k, v in CS_P:
        m = k.match(words)
        if m:
            out = v
            for i, g in enumerate(m.groups()):
                out = out.replace('{%d}' % i, g)
            return out
    return words


''')

HOWTO = r'''HOWTO = {
    'radius': 'Sign-ins through this node do not pass. Check the otp service on the node '
              '(systemctl status otp), its log, and that nothing else holds the RADIUS ports: '
              'Settings → RADIUS. The other node answers meanwhile, if there is one.',
    'cluster': 'Check the node and the link between the nodes: Settings → High availability.',
    'database': 'Check the database and its replication: Settings → The database, High '
                'availability. A missing key (secrets.key) is put back from a backup.',
    'directory': 'Check the directory\'s servers and otp\'s account in it: Settings → '
                 'Directories. Sign-ins of its realm do not pass meanwhile.',
    'disks': 'Free space on the node: Settings → Disks and logs.',
    'backups': 'Check the backup destination and the last backup: Settings → Backups.',
    'certs': 'otp\'s own certificate: Settings → Certificates and TLS (or Automatic '
             'certificates).',
    'radius_trouble': 'See the log of the node and Settings → RADIUS.',
    'replication': 'Check the link between the nodes and the database: Settings → High '
                   'availability.',
    'time': 'See Settings → Time.',
    'updates': 'See Settings → Upgrades and maintenance, and System updates.',
    'security': 'See Settings → High security and SELinux.',
    'delivery': 'Check mail, the SMS gateway and the log shipping: Settings → Mail, Codes by '
                'e-mail and SMS, isemon, Syslog and SIEM.',
    'other': 'Open otp at the link below.',
}
'''
src = cut(src, 'HOWTO = {', 'STEP_LINES = ', HOWTO)

# what is known of a problem: the advice; the attachment the warnings of the last day
src = cut(src, 'def _cert_rows(store, cid, lang):', 'def _events_near(', r'''def context_of(store, key, lang, cfg=None, debug=False):
    """What is known around a problem, for a person who has to put it right: the advice for its
    kind (what the alerts say of it is the ticket's own text; no job of otp's has steps)."""
    return {'details': [], 'jobs': [],
            'howto': _tr(lang, HOWTO.get(category_of(key), HOWTO['other']))}


''')

# the examples of the preview: otp's
src = cut(src, 'EXAMPLE_JOB = ', 'def sample(', r'''def _examples(store):
    """A problem of each of the gravest kinds for the preview - made up."""
    out = []

    def one(key, cat, title, said, pane):
        out.append({'key': key, 'category': cat, 'level': 'bad', 'title': title, 'said': said,
                    'node': key.split(':')[1] if ':' in key else '', 'pane': pane,
                    'since': time.time() - 3 * 3600, 'example': True})
    one('radius:otp-b', 'radius', 'RADIUS is not listening on otp-b', 'The server holds no RADIUS '
        'port - sign-ins through this node do not pass.', 'radius')
    one('node:otp-b', 'cluster', 'otp-b is not heard from', 'Last heard from 20 min ago. The other '
        'node answers RADIUS - if it is up, or the replication is down.', 'ha')
    one('db:otp-a', 'database', 'The database is in trouble', 'RADIUS on otp-a could not use the '
        'database: connection refused', 'db')
    one('dir:corp', 'directory', 'No server of the directory corp answers', 'dc1.corp.example: '
        'timed out; dc2.corp.example: timed out', 'dir')
    one('disk:otp-a:/var', 'disks', 'otp-a: /var is 98 % full', '', 'logs')
    return out


''')
src = cut(src, "    if ctx is not None and p['key'] == 'mod:cert-deploy:0':", "    tk = ticket_of(store, cfg, p, lang, r, team, ctx)", '')

# CS: the kit's translation of what the server says (summaries, facts, comments)
strings = dict(cs.get('strings') or {})
strings.update({
    'RADIUS not answering': 'RADIUS neodpovídá',
    'Nodes and the cluster': 'Uzly a cluster',
    'The database': 'Databáze',
    'Directories': 'Adresáře',
    'Disks': 'Disky',
    'Backups': 'Zálohy',
    "otp's own certificates": 'Vlastní certifikáty otp',
    'RADIUS in trouble': 'RADIUS má potíže',
    'The replication behind': 'Replikace pozadu',
    'Time and clocks': 'Čas a hodiny',
    'Versions and updates': 'Verze a aktualizace',
    'Security': 'Zabezpečení',
    'Mail, SMS and logs': 'Maily, SMS a logy',
    'Anything else': 'Cokoli dalšího',
    'Open in otp:': 'Otevřít v otp:',
    'What otp knows of it': 'Co o tom otp ví',
    'otp': 'otp',
    'It is over - otp sees it no more.': 'Pominulo - otp to už nevidí.',
    'A test from otp - it can be closed': 'Zkouška z otp - lze uzavřít',
    'otp can raise tickets here. Nothing is wrong.': 'otp sem umí zakládat tikety. Nic není špatně.',
    'Sign-ins through this node do not pass. Check the otp service on the node (systemctl status '
    'otp), its log, and that nothing else holds the RADIUS ports: Settings → RADIUS. The other '
    'node answers meanwhile, if there is one.':
        'Přihlášení přes tento uzel neprojdou. Zkontrolujte službu otp na uzlu (systemctl status '
        'otp), její log a že porty RADIUS nedrží nic jiného: Nastavení → RADIUS. Mezitím '
        'odpovídá druhý uzel, je-li.',
    'Check the node and the link between the nodes: Settings → High availability.':
        'Zkontrolujte uzel a spojení mezi uzly: Nastavení → Vysoká dostupnost.',
    'Check the database and its replication: Settings → The database, High availability. A '
    'missing key (secrets.key) is put back from a backup.':
        'Zkontrolujte databázi a její replikaci: Nastavení → Databáze, Vysoká dostupnost. '
        'Chybějící klíč (secrets.key) se vrací ze zálohy.',
    "Check the directory's servers and otp's account in it: Settings → Directories. Sign-ins of "
    'its realm do not pass meanwhile.':
        'Zkontrolujte servery adresáře a účet otp v něm: Nastavení → Adresáře. Přihlášení jeho '
        'realmu mezitím neprojdou.',
    'Free space on the node: Settings → Disks and logs.': 'Uvolněte místo na uzlu: Nastavení → Disky a logy.',
    'Check the backup destination and the last backup: Settings → Backups.':
        'Zkontrolujte cíl zálohy a poslední zálohu: Nastavení → Zálohy.',
    "otp's own certificate: Settings → Certificates and TLS (or Automatic certificates).":
        'Vlastní certifikát otp: Nastavení → Certifikáty a TLS (nebo Automatické certifikáty).',
    'See the log of the node and Settings → RADIUS.': 'Viz log uzlu a Nastavení → RADIUS.',
    'Check the link between the nodes and the database: Settings → High availability.':
        'Zkontrolujte spojení mezi uzly a databázi: Nastavení → Vysoká dostupnost.',
    'See Settings → Time.': 'Viz Nastavení → Čas.',
    'Open otp at the link below.': 'Otevřete otp odkazem níže.',
})
strings = {k.replace('acme', 'otp'): v.replace('acme', 'otp') for k, v in strings.items()}
pats = []
for k, v in (cs.get('patterns') or {}).items():
    k = k.replace('acme', 'otp')
    v = v.replace('acme', 'otp')
    rx = '^' + re.sub(r'\\\{(\d+)\\\}', '(.+?)', re.escape(k)) + r'\Z'
    pats.append((rx, v))
cs_block = ('\n\n# The words in Czech (the kit\'s translation, 1.0.366)\nCS = %s\nCS_P = [(re.compile(a), b) for a, b in %s]\n'
            % (json.dumps(strings, ensure_ascii=False, indent=0, sort_keys=True),
               json.dumps(pats, ensure_ascii=False, indent=0)))
src = src.rstrip() + '\n' + cs_block

# Off is off (1.0.366): a turn run by hand while it is switched off is a trial whatever the
# trial switch says - the page sets only "on" for Off, and a live helpdesk switched off kept
# trial false, so "Run a turn now" raised real tickets (found in acme).
_a = """    trial = bool(cfg['trial'])
    if not trial:"""
assert src.count(_a) == 1
src = src.replace(_a, """    # switched off, nothing is ever sent - a turn by hand only says what it would do
    trial = bool(cfg['trial']) or not cfg['on']
    if not trial:""")
_a = """    res = {'made': 0, 'commented': 0, 'closed': 0, 'held': 0, 'trial': bool(cfg['trial']),"""
assert src.count(_a) == 1
src = src.replace(_a, """    res = {'made': 0, 'commented': 0, 'closed': 0, 'held': 0,
           'trial': bool(cfg['trial']) or not cfg['on'],""")
# The overview (1.0.366): only what may make a ticket - a problem of a category switched off (or
# of a level the category does not take) is not listed as "Not sent" over and over.
_a = """    rows = plan(store, cfg, problems, st, now)
    left, h, d = _budget(cfg, st, now, bool(cfg.get('trial')))"""
assert src.count(_a) == 1
src = src.replace(_a, """    rows = [r for r in plan(store, cfg, problems, st, now) if r.get('verdict') != 'off']
    left, h, d = _budget(cfg, st, now, bool(cfg.get('trial')))""")

# otp's rule (1.0.251): a nested object read with odict(), never "(x.get(k) or {})" - a string or a
# list a version before kept there let through, and its .get() raised.
_pat = re.compile(r"\(([A-Za-z_][A-Za-z0-9_\.]*(?:\[[^\]\[]+\])?\.get\('[A-Za-z0-9_]+'\)) or \{\}\)")
src = _pat.sub(lambda m: '(odict(' + m.group(1) + '))', src)
assert not _pat.search(src)
_d = '\n\ndef odict(v):\n    """A nested object read as an object - {} for anything else (otp 1.0.251)."""\n    return v if isinstance(v, dict) else {}\n'
_i = src.index('\nCATEGORIES = [')
src = src[:_i] + _d + src[_i:]
src = src.replace('# -*- coding: utf-8 -*-\n', '', 1)
assert "'''" not in src, 'the source is put between triple quotes'
assert 'acmelib' not in src and src.count('acme') == src.count("'acme:'") and 'store.db.row(' not in src, 'something of acme left'
compile(src, 'helpdesk_src.py', 'exec')
open(OUT, 'w', encoding='utf-8').write(src)
print('written %s (%d lines)' % (OUT, src.count('\n')))
