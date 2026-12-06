"""1.0.351 (deploy, OUT): the protections in OTP-MIB, the Zabbix 7.0 template and docs/monitoring.md."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])


def edit(rel, pairs):
    p = OUT / rel
    s = p.read_text()
    for a, b in pairs:
        n = s.count(a)
        assert n == 1, (rel, n, a[:90])
        s = s.replace(a, b)
    p.write_text(s)


OBJS = [('otpProtGuardOn', 1, 'Integer32 (0..1)', 'yes/no',
         '1 when the sign-in protection of RADIUS (a place that keeps guessing blocked) is on.'),
        ('otpProtPlacesBlocked', 2, 'Gauge32', '',
         'Places (Calling-Station-Id) the sign-in protection of RADIUS blocks now, on this node.'),
        ('otpProtPlacesCounted', 3, 'Gauge32', '',
         'Places with wrong sign-ins still counted, not blocked (yet), on this node.'),
        ('otpProtSignInBlocked', 4, 'Gauge32', '',
         'Names and addresses refused signing in to the pages (administration, enrolment) now, on this node.'),
        ('otpProtSignInCounted', 5, 'Gauge32', '',
         'Names and addresses with wrong sign-ins to the pages still counted, not refused (yet), on this node.'),
        ('otpProtTokensLocked', 6, 'Gauge32', '',
         'Tokens locked out now by their wrong codes (both nodes: the database).')]

# ---- OTP-MIB ----
mib = ''.join('%s OBJECT-TYPE\n    SYNTAX %s MAX-ACCESS read-only STATUS current\n    DESCRIPTION "%s" ::= '
              '{ otpProtection %d }\n' % (n, syn, desc, i) for n, i, syn, _, desc in OBJS)
edit('deploy/OTP-MIB.txt', [
('''    LAST-UPDATED "202611150000Z"''', '''    LAST-UPDATED "202612060000Z"'''),
('''    REVISION     "202611150000Z"
''', '''    REVISION     "202612060000Z"
    DESCRIPTION  "1.0.351: the protections - places blocked by the sign-in protection of
                  RADIUS, the pages' sign-ins refused, tokens locked out."
    REVISION     "202611150000Z"
'''),
('''otpLogsIsemon    OBJECT IDENTIFIER ::= { otpLogs 1 }''',
 '''otpProtection    OBJECT IDENTIFIER ::= { otp 18 }
otpLogsIsemon    OBJECT IDENTIFIER ::= { otpLogs 1 }'''),
('''    DESCRIPTION "Lines dropped, the queue full." ::= { otpLogsSiem 4 }
''', '''    DESCRIPTION "Lines dropped, the queue full." ::= { otpLogsSiem 4 }

-- otpProtection: what the protections hold now (1.0.351)

''' + mib),
('''              otpLogsSiemDropped,
''', '''              otpLogsSiemDropped,
''' + ''.join('              %s,\n' % o[0] for o in OBJS)),
])

# ---- the Zabbix template ----
OID = '1.3.6.1.4.1.8072.9999.9999.7.18.%d.0'
U = ['ebc48928d88a4834997874eef087a647', '6ce31e1af4144e2697f94512972ebfa2', 'fec699c78b1e45d29170771a000cac66',
     'fba4065195354215b18571f33a5dc068', 'bd0ad57944684bfa8028822b54ea9ee6', 'd1f3ca6c36b64d6f866212f24dc9dfc9',
     '430034df7e174ba2bb2a9865bb04e82c', 'abdedc6d355d4fdcaf36623bdb572465', 'b18bddc42e6942ef85f42389d1419ac6',
     'd44a0a4fe8014bc38d63f096f64a63d4', 'fdd017d833174b1db4969d53738c15b4']
ITEMS = [  # key, name, oid n, extra, trigger
    ('otp.protect.guard', 'Protection: RADIUS sign-in protection on', 1,
     "      delay: 5m\n      valuemap:\n        name: 'otp: yes/no'\n", None),
    ('otp.protect.places.blocked', 'Protection: places blocked', 2, '',
     (U[6], 'last(/otp by SNMP/otp.protect.places.blocked)>{$OTP.PROT.PLACES.WARN}',
      'otp: Many places blocked by the sign-in protection', 'WARNING',
      'More places (Calling-Station-Id) than {$OTP.PROT.PLACES.WARN} keep guessing and are blocked: a guessing '
      'attack through the VPN? Lockouts shows them.', 'security')),
    ('otp.protect.places.counted', 'Protection: places counted', 3, '', None),
    ('otp.protect.signin.blocked', 'Protection: page sign-ins refused', 4, '',
     (U[7], 'last(/otp by SNMP/otp.protect.signin.blocked)>{$OTP.PROT.SIGNIN.WARN}',
      'otp: Sign-ins to the pages refused for wrong passwords', 'WARNING',
      'More names or addresses than {$OTP.PROT.SIGNIN.WARN} are refused signing in to the administration or the '
      'enrolment pages: somebody guessing passwords? Lockouts shows them.', 'security')),
    ('otp.protect.signin.counted', 'Protection: page sign-ins counted', 5, '', None),
    ('otp.protect.tokens.locked', 'Protection: tokens locked out', 6, '',
     (U[8], 'last(/otp by SNMP/otp.protect.tokens.locked)>{$OTP.PROT.TOKENS.WARN}',
      'otp: Many tokens locked out', 'WARNING',
      'More tokens than {$OTP.PROT.TOKENS.WARN} are locked out by their wrong codes (both nodes): people '
      'cannot sign in to the VPN until the lock ends or an administrator unlocks them (Tokens).', 'security')),
]
items = ''
for i, (key, name, n, extra, trig) in enumerate(ITEMS):
    items += ("    - uuid: %s\n      name: '%s'\n      type: SNMP_AGENT\n      snmp_oid: get[%s]\n      key: %s\n"
              "%s      description: 'OID: %s (OTP-MIB)'\n      tags:\n      - tag: component\n        value: protection\n"
              % (U[i], name, OID % n, key, extra, OID % n))
    if trig:
        items += ("      triggers:\n      - uuid: %s\n        expression: '%s'\n        name: '%s'\n"
                  "        priority: %s\n        opdata: 'Current: {ITEM.LASTVALUE1}'\n        description: '%s'\n"
                  "        tags:\n        - tag: scope\n          value: %s\n" % trig)
MACROS = ''.join("    - macro: '%s'\n      value: '%s'\n      description: '%s'\n" % m for m in [
    ('{$OTP.PROT.PLACES.WARN}', '5', 'Places blocked by the sign-in protection of RADIUS, more than this: a warning.'),
    ('{$OTP.PROT.SIGNIN.WARN}', '3', 'Names or addresses refused signing in to the pages, more than this: a warning.'),
    ('{$OTP.PROT.TOKENS.WARN}', '10', 'Tokens locked out by their wrong codes, more than this: a warning.')])
GRAPH = '''  - uuid: %s
    name: 'otp: Protections'
    graph_items:
    - color: E53935
      item:
        host: otp by SNMP
        key: otp.protect.places.blocked
    - color: FF8F00
      item:
        host: otp by SNMP
        key: otp.protect.places.counted
      sortorder: '1'
    - color: 8E24AA
      item:
        host: otp by SNMP
        key: otp.protect.signin.blocked
      sortorder: '2'
    - color: 2774A4
      item:
        host: otp by SNMP
        key: otp.protect.tokens.locked
      sortorder: '3'
''' % U[9]


def widget(name, key, x, color):
    return '''        - type: item
          name: %s
          x: '%d'
          y: '12'
          width: '12'
          height: '3'
          hide_header: 'YES'
          fields:
          - type: STRING
            name: bg_color
            value: %s
          - type: STRING
            name: description
            value: %s
          - type: STRING
            name: desc_color
            value: FFFFFF
          - type: INTEGER
            name: desc_size
            value: '12'
          - type: INTEGER
            name: desc_v_pos
            value: '0'
          - type: ITEM
            name: itemid.0
            value:
              host: otp by SNMP
              key: %s
          - type: INTEGER
            name: show.0
            value: '2'
          - type: INTEGER
            name: show.1
            value: '1'
          - type: STRING
            name: value_color
            value: FFFFFF
          - type: INTEGER
            name: value_size
            value: '22'
          - type: INTEGER
            name: decimal_places
            value: '0'
''' % (name, x, color, name, key)


WIDGETS = (widget('Places blocked', 'otp.protect.places.blocked', 0, 'E53935') +
           widget('Places counted', 'otp.protect.places.counted', 12, 'FF8F00') +
           widget('Page sign-ins refused', 'otp.protect.signin.blocked', 24, '8E24AA') +
           widget('Tokens locked out', 'otp.protect.tokens.locked', 36, '2774A4') + '''        - type: graph
          name: Protections
          x: '48'
          y: '12'
          width: '24'
          height: '5'
          fields:
          - type: GRAPH
            name: graphid.0
            value:
              host: otp by SNMP
              name: 'otp: Protections'
          - type: STRING
            name: reference
            value: ACCAA
''')
T = 'deploy/zabbix/otp_by_snmp_zabbix7.yaml'
edit(T, [
('''        value: cluster
    discovery_rules:
''', '''        value: cluster
''' + items + '''    discovery_rules:
'''),
('''    - macro: '{$OTP.RBACKUP.AGE.MAX}'
''', MACROS + '''    - macro: '{$OTP.RBACKUP.AGE.MAX}'
'''),
('''  graphs:
  - uuid: cdedc8e9e0a84e18ab61fa0ed4c332e0
''', '''  graphs:
''' + GRAPH + '''  - uuid: cdedc8e9e0a84e18ab61fa0ed4c332e0
'''),
('''          - type: STRING
            name: reference
            value: ACBAA
''', '''          - type: STRING
            name: reference
            value: ACBAA
''' + WIDGETS),
])
s = (OUT / T).read_text()
assert s.count("name: 'Certificates, sign-in, backups'") + s.count('name: Certificates, sign-in, backups') == 1
s = s.replace("name: 'Certificates, sign-in, backups'", "name: 'Certificates, sign-in, backups, protections'").replace(
    'name: Certificates, sign-in, backups\n', "name: 'Certificates, sign-in, backups, protections'\n")
(OUT / T).write_text(s)

# ---- docs/monitoring.md ----
edit('docs/monitoring.md', [
('''| `otp_tokens{state}`, `otp_tokens{kind}` | tokens |
''', '''| `otp_tokens{state}`, `otp_tokens{kind}` | tokens |
| `otp_tokens_locked` | tokens locked out now by their wrong codes (both nodes) - 1.0.351 |
| `otp_guard_on`, `otp_lockouts{by,state}` | the sign-in protection of RADIUS on; what this node holds now: `by` `place` (RADIUS, a Calling-Station-Id) or `signin` (the pages' names and addresses), `state` `blocked` or `counted` - 1.0.351 |
'''),
('''| `17` | `otpLogs` | the logs sent to isemon and to a SIEM: on, in trouble, lines sent and dropped |
''', '''| `17` | `otpLogs` | the logs sent to isemon and to a SIEM: on, in trouble, lines sent and dropped |
| `18` | `otpProtection` | (1.0.351) the sign-in protection of RADIUS on; places it blocks now and places still counted; names and addresses refused signing in to the pages and still counted (these four: this node's own); tokens locked out by their wrong codes (both nodes) |
'''),
('''  clock guard holding codes back, the clock off, the logs in trouble, the VIP
  address moved, otp restarted or updated.''',
 '''  clock guard holding codes back, the clock off, the logs in trouble, the VIP
  address moved, otp restarted or updated; (1.0.351) many places blocked by the
  sign-in protection, sign-ins to the pages refused, many tokens locked out
  (`{$OTP.PROT.PLACES.WARN}`, `{$OTP.PROT.SIGNIN.WARN}`, `{$OTP.PROT.TOKENS.WARN}`).'''),
('''  directories*, *Certificates, sign-in, backups*.''',
 '''  directories*, *Certificates, sign-in, backups, protections*.'''),
])
