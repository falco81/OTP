"""1.0.366: i18n/cs_366.py (S366, P366) - the Czech words of Settings -> Helpdesk (Jira):
the kit's cs-helpdesk.json made otp's (as in helpdesk_src.py) and otp's own words.
  python3 -I make_cs.py <kit>/source/i18n/cs-helpdesk.json  -> cs_366.py beside it"""
import ast
import re
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
cs = json.load(open(sys.argv[1], encoding='utf-8'))
src = open(os.path.join(HERE, 'helpdesk_src.py'), encoding='utf-8').read()
tree = ast.parse(src)
CS = None
for node in tree.body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'CS':
        CS = ast.literal_eval(node.value)
assert isinstance(CS, dict) and len(CS) > 100

S = dict(CS)
S.update({
    # the rail button, its title, the pane (admin/index.php)
    'Helpdesk (Jira)': 'Helpdesk (Jira)',
    'The gravest problems otp sees raised as tickets in Jira Service Management, Cloud or Data '
    'Center - only what is set, after it has lasted, within limits: no flood of tickets.':
        'Nejzávažnější problémy, které otp vidí, založené jako tikety v Jira Service Management, '
        'Cloud nebo Data Center - jen to, co je nastaveno, až když to trvá, v mezích: žádná '
        'záplava tiketů.',
    "The gravest problems otp sees - RADIUS not answering, a node gone, the database, a "
    "directory, a full disk, a backup, otp's own certificate - raised as tickets in Jira Service "
    "Management, Cloud or Data Center: one ticket a problem, closed when it is over. Off until "
    "switched on; switched on, it starts in the trial and raises nothing until made live.":
        'Nejzávažnější problémy, které otp vidí - RADIUS neodpovídá, uzel zmizel, databáze, '
        'adresář, plný disk, záloha, vlastní certifikát otp - založené jako tikety v Jira Service '
        'Management, Cloud nebo Data Center: jeden tiket na problém, uzavřený, když pomine. '
        'Vypnuto, dokud se nezapne; po zapnutí začne zkušebním provozem a nic nezakládá, dokud '
        'se nepřepne naostro.',
    # what helpdesk.js says otherwise than the kit's
    'The problem: category, level, node, since, how long, site, version, key':
        'Problém: kategorie, úroveň, uzel, od kdy, jak dlouho, instalace, verze, klíč',
    'What otp knows of it: what to do first for its kind':
        'Co o tom otp ví: co udělat nejdřív u tohoto druhu',
    'Nothing in otp (empty)': 'V otp nic (prázdné)',
    '{details}: what to do first for its kind of problem.':
        '{details}: co udělat nejdřív u tohoto druhu problému.',
})
# the descriptions of the categories, as they are in helpdesk_src.py
for node in tree.body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'CATEGORIES':
        CATS = ast.literal_eval(node.value)
S.update({
    'A node holds no RADIUS port: sign-ins through it do not pass.':
        'Uzel nedrží žádný port RADIUS: přihlášení přes něj neprojdou.',
    'A node not heard from, the nodes apart, the VIP address, two nodes under one name, a node put back to an older copy of its disk.':
        'Uzel se neozývá, uzly od sebe, adresa VIP, dva uzly pod jedním jménem, uzel vrácený na starší kopii svého disku.',
    'The database in trouble, its guard, the replication down, the key that opens the tokens missing.':
        'Databáze má potíže, její hlídač, replikace nejde, chybí klíč, který otevírá tokeny.',
    'An Active Directory none of whose servers answers: sign-ins of its realm do not pass.':
        'Active Directory, jehož žádný server neodpovídá: přihlášení jeho realmu neprojdou.',
    'A file system of a node full (or out of inodes).': 'Souborový systém uzlu je plný (nebo mu došly inody).',
    'A backup that did not run, did not reach the other machine, or could not be checked.':
        'Záloha, která neproběhla, nedostala se na druhý stroj nebo ji nešlo ověřit.',
    'The certificate of the pages or of RADIUS ran out, or its CA did not renew it.':
        'Certifikát stránek nebo RADIUS vypršel, nebo ho CA neobnovila.',
    'RADIUS answers, but with trouble (slow, refusing some).': 'RADIUS odpovídá, ale s potížemi (pomalu, některé odmítá).',
    'The replication behind or with errors - it still runs.': 'Replikace je pozadu nebo s chybami - pořád běží.',
    "A clock off, the time servers, the directory's time.": 'Hodiny mimo, servery času, čas adresáře.',
    'Nodes on different versions, an upgrade or a system update that failed, a restart waiting, what waits after an upgrade.':
        'Uzly na různých verzích, nepovedený upgrade nebo aktualizace systému, čekající restart, co čeká po upgradu.',
    'Mails that do not go, the SMS gateway, logs not reaching isemon or the SIEM, SNMP.':
        'Maily, které neodcházejí, SMS brána, logy nedocházející do isemonu nebo SIEM, SNMP.',
    'The security check, high security, SELinux.': 'Kontrola zabezpečení, vysoké zabezpečení, SELinux.',
    'What otp sees wrong that is in none of the above.': 'Co otp vidí špatně a nepatří do žádné z výše uvedených.',
})
S.update({   # what the kit's Czech lacks
    ' gone': ' pryč', ' off': ' vypnuto', ' on': ' zapnuto', ' skip': ' vynechat', ' unused': ' nepoužito',
    'Both': 'Obojí', 'HD-123': 'HD-123', 'MFA': 'MFA', 'otp, mfa': 'otp, mfa', 'TRIAL': 'ZKUŠEBNĚ',
    'Each kind of problem on or off. A ticket only for what lasts long enough - a node restarting or a directory server rebooting is gone again in a moment.':
        'Každý druh problému zapnout nebo vypnout. Tiket jen pro to, co trvá dost dlouho - restart uzlu nebo serveru adresáře za chvíli zase pomine.',
    'Issue in {0}': 'Issue v {0}',
    'Issue of project {0}, type {1}': 'Issue projektu {0}, typ {1}',
    'Jira refused or could not be reached': 'Jira odmítla nebo nebyla dostupná',
    'No rule yet': 'Zatím žádné pravidlo',
    'No ticket is open.': 'Žádný tiket není otevřený.',
    'Nothing is wrong now': 'Teď není nic špatně',
    'Nothing yet.': 'Zatím nic.',
    'Only a full administrator sets the helpdesk.': 'Helpdesk nastavuje jen plný administrátor.',
    'Reopen': 'Znovu otevřít',
    'Request in service desk {0}': 'Požadavek v service desku {0}',
    'Request in service desk {0}, request type {1}': 'Požadavek v service desku {0}, typ požadavku {1}',
    'Resolve': 'Vyřešit',
    'Rule {0}': 'Pravidlo {0}',
    'Rules looked at in order - the first that matches decides: another service desk or request type, project, priority, assignee, labels - or leave the problem out. A problem no rule matches goes as set in Connection.':
        'Pravidla se procházejí popořadě - rozhodne první, které sedí: jiný service desk nebo typ požadavku, projekt, priorita, řešitel, štítky - nebo problém vynechat. Problém, na který nesedí žádné pravidlo, jde podle Připojení.',
    'TLS, a CA of your own, the proxy': 'TLS, vlastní CA, proxy',
    "The alerts'": 'Jako alerty',
    'The connection is not set yet - see Connection.': 'Připojení ještě není nastavené - viz Připojení.',
    'Tried again at {0}.': 'Znovu zkoušeno v {0}.',
    'Waits {0}': 'Čeká {0}',
    'What keeps the helpdesk from being flooded - and from false alarms.': 'Co chrání helpdesk před záplavou - i před planými poplachy.',
    'When': 'Kdy',
    'cs + en': 'cs + en',
    'done: {0} raised, {1} commented, {2} closed, {3} held': 'hotovo: {0} založeno, {1} okomentováno, {2} uzavřeno, {3} zadrženo',
    'raised in 24 h': 'založeno za 24 h',
    'raised {0}': 'založeno {0}',
    'rule: {0}': 'pravidlo: {0}',
    'seen since {0}': 'vidět od {0}',
    'the API token': 'API token',
    'until {0}': 'do {0}',
    '● a problem there is now · ○ an example': '● problém, který teď je · ○ příklad',
})
missing = [c[2] for c in CATS if c[2] not in S]
P = {k.replace('acme', 'otp'): v.replace('acme', 'otp') for k, v in (cs.get('patterns') or {}).items()}
# only the kit's patterns of the helpdesk (not its Kerberos ones); the events of otp's own
P = {k: v for k, v in P.items() if re.search(r'Jira|helpdesk|ticket \{0\} was raised', k)}
P.update({
    'the helpdesk (Jira) settings were changed by {0} - {1}; changed: {2}':
        'nastavení helpdesku (Jira) změnil(a) {0} - {1}; změněno: {2}',
    'the connection to the helpdesk (Jira) was tried by {0}: {1}': 'spojení s helpdeskem (Jira) vyzkoušel(a) {0}: {1}',
    'a turn of the helpdesk (Jira) was run by {0}: {1}': 'kolo helpdesku (Jira) spustil(a) {0}: {1}',
    'the helpdesk (Jira): the ticket of {0} was forgotten by {1} (Jira untouched)':
        'helpdesk (Jira): tiket problému {0} zapomenut, provedl(a) {1} (Jira beze změny)',
    'the helpdesk: {0} muted {1} by {2}': 'helpdesk: {0} ztlumeno {1}, provedl(a) {2}',
    'the helpdesk: {0} is no longer muted ({1})': 'helpdesk: {0} už není ztlumeno ({1})',
    '{0} raised, {1} commented, {2} closed, {3} held': '{0} založeno, {1} okomentováno, {2} uzavřeno, {3} zadrženo',
    'the helpdesk (Jira): {0}': 'helpdesk (Jira): {0}',
})
S.update({'it works': 'funguje', 'it does not work': 'nefunguje', 'for good': 'natrvalo',
          'Switched off: a turn sends nothing. Switch on the trial or live and save first.':
              'Vypnuto: běh nic neodešle. Nejdřív zapněte zkušební nebo ostrý provoz a uložte.',
          'raised this hour': 'založeno tuto hodinu',
          'on': 'zapnuto', 'off': 'vypnuto', 'on in the trial (nothing is sent)': 'zapnuto ve zkušebním provozu (nic se neposílá)'})
out = ['# 1.0.366: Settings -> Helpdesk (Jira) - made by tests/patches/p366/make_cs.py from the kit\'s',
       '# cs-helpdesk.json (otp for acme) and otp\'s own words.',
       'S366 = ' + json.dumps(dict(sorted(S.items())), ensure_ascii=False, indent=4),
       'P366 = ' + json.dumps(dict(sorted(P.items())), ensure_ascii=False, indent=4), '']
open(os.path.join(HERE, 'cs_366.py'), 'w', encoding='utf-8').write('\n'.join(out))
print('cs_366.py: %d words, %d patterns; descriptions without Czech: %d' % (len(S), len(P), len(missing)))
for m in missing:
    print('  -', m)
