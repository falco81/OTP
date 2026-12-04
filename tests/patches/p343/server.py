"""1.0.343 (server, PARTS): a mail server that offers signing in only by NTLM or Kerberos (Exchange on
port 25 without TLS) said as such, and what to do - otp never signs in by NTLM; SNMP's otpClockEngaged
1 only while the node holds codes back (stepped aside), not whenever the guard is switched on;
otp --delete-tokens [--search TEXT] [--not-in-directory]: many tokens taken away at once, on the command
line; otp --not-in-directory: the tokens whose owner the directory no longer finds; owner:"" in the
lists' search: no owner's name."""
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


edit(PARTS / '86_mail.py', [
("""            except smtplib.SMTPException as e:
                step('sign in as %s (%s)' % (user, auth.upper()), False,
                     '%s · it offers: %s' % (e, ' '.join(offered) or 'nothing'))
                raise MailError('signing in failed: %s' % e, steps)""",
 """            except smtplib.SMTPException as e:
                step('sign in as %s (%s)' % (user, auth.upper()), False,
                     '%s · it offers: %s' % (e, ' '.join(offered) or 'nothing'))
                if offered and not set(offered) & {'PLAIN', 'LOGIN', 'CRAM-MD5', 'XOAUTH2'}:
                    # Only NTLM or Kerberos (1.0.343) - Exchange's way on port 25 and before TLS. otp
                    # never signs in by NTLM; what to choose on either side said, not a riddle.
                    raise MailError('the mail server offers signing in only by %s, which otp does not use - '
                                    'Exchange offers LOGIN once TLS is started: port 587 with STARTTLS '
                                    '(its Client Frontend connector); or a receive connector for this '
                                    'machine\\'s address that relays with no signing in, and Signing in '
                                    'none here' % ' '.join(offered), steps)
                raise MailError('signing in failed: %s' % e, steps)"""),
])

edit(PARTS / '90s_snmp.py', [
("""    return [(B + (1, 0), 'int', 1 if c.get('engaged') else 0),""",
 """    # 1 only while this node indeed holds the codes back - stepped aside for its clock or its
    # directory (1.0.343): it was 1 while the guard was switched on at all, and Zabbix had "The clock
    # guard holds codes back" (High) on every node from Measure and warn on, the clocks right.
    return [(B + (1, 0), 'int', 1 if c.get('engaged') and c.get('role') == 'aside' else 0),"""),
])

edit(PARTS / '95_cli.py', [
("""    g.add_argument('--delete-token', metavar='NAME', help='take a token away for good')
""",
 """    g.add_argument('--delete-token', metavar='NAME', help='take a token away for good')
    g.add_argument('--delete-tokens', action='store_true', help='take every token away for good - '
                   'or with --search TEXT those holding it (name, note, owner\\'s name, address); '
                   'the names shown and asked once (--yes: not asked)')
"""),
("""    if args.scratch:
        if not store.token(args.scratch):""",
 """    if getattr(args, 'delete_tokens', False):
        # Many at once (1.0.343) - on the command line only, each as --delete-token takes one.
        rows, total = store.tokens(q=args.search, limit=1000000)
        names = [r['name'] for r in rows]
        if not names:
            print(pal.dim('  no token%s' % (' holds "%s"' % args.search if args.search else '')))
            return 0
        for n in names[:20]:
            print('  ' + n)
        if len(names) > 20:
            print(pal.dim('  ... and %d more' % (len(names) - 20)))
        cli_sure(args, '%d token(s)%s are taken away for good' % (
            len(names), ' holding "%s"' % args.search if args.search else ', every one'))
        gone = 0
        for n in names:
            if store.token_drop(n):
                gone += 1
            for k in ('staged:', 'mailed:', 'disabled_from:'):
                store.drop_meta(k + norm_name(n))
        store.add_event('tokens', '%d token(s) taken away on the command line%s' % (
            gone, ' - those holding "%s"' % args.search if args.search else ' - every one'), 'warn', who=who)
        print(pal.ok_line('%d gone' % gone))
        return 0

    if args.scratch:
        if not store.token(args.scratch):"""),
])

edit(PARTS / '80_daemon.py', [
("""    def fill_names_later(self, names=None, by=''):""",
 """    def not_in_directory(self, names):
        \"\"\"The tokens whose owner the directory of their realm does not find (1.0.343): gone from
        it, those brought over from an old otp included. Each asked as Names from the directory
        asks it; found with no name of their own is found. A directory not reached: its tokens
        are neither - counted as could not be asked, never taken as gone.\"\"\"
        got = {'missing': [], 'found': 0, 'no_directory': 0, 'trouble': 0}
        dead = set()
        for name in names:
            realm = self.store.realm_for(name)
            ad = self.dirs.get(str((realm or {}).get('directory') or '').lower())
            if not realm or not ad:
                got['no_directory'] += 1
                continue
            if ad.name in dead:
                got['trouble'] += 1
                continue
            lookup = realm.get('lookup') or ''
            if lookup not in ('upn', 'sam'):
                lookup = 'upn' if '@' in name else 'sam'
            try:
                entry = ad.find_user(name, lookup)
            except Exception:                           # noqa: BLE001
                dead.add(ad.name)
                got['trouble'] += 1
                continue
            if entry:
                got['found'] += 1
            else:
                got['missing'].append(name)
        return got

    def fill_names_later(self, names=None, by=''):"""),
])

edit(PARTS / '95_cli.py', [
("""                   'the names shown and asked once (--yes: not asked)')
""",
 """                   'the names shown and asked once (--yes: not asked)')
    g.add_argument('--not-in-directory', action='store_true', help='the tokens whose owner the '
                   'directory of their realm no longer finds (with --search TEXT: of those holding '
                   'it); with --delete-tokens those are taken away')
"""),
("""    if getattr(args, 'delete_tokens', False):
        # Many at once (1.0.343) - on the command line only, each as --delete-token takes one.
        rows, total = store.tokens(q=args.search, limit=1000000)
        names = [r['name'] for r in rows]
        if not names:
            print(pal.dim('  no token%s' % (' holds "%s"' % args.search if args.search else '')))
            return 0""",
 """    if getattr(args, 'not_in_directory', False) or getattr(args, 'delete_tokens', False):
        # Many at once (1.0.343) - on the command line only, each as --delete-token takes one.
        rows, total = store.tokens(q=args.search, limit=1000000)
        names = [r['name'] for r in rows]
        gone_from = ''
        if getattr(args, 'not_in_directory', False) and names:
            print(pal.dim('  %d token(s): each owner asked of the directory of its realm...' % len(names)))
            nd = Daemon(store, serve=False).not_in_directory(names)
            names = nd['missing']
            print(pal.dim('  %d found there, %d no longer, %d with no directory to ask, %d could not be '
                          'asked (those are left be)' % (nd['found'], len(names), nd['no_directory'],
                                                         nd['trouble'])))
            gone_from = ' whose owner the directory no longer finds'
            if not getattr(args, 'delete_tokens', False):
                if args.json:
                    out(dict(nd))
                    return 0
                for n in names:
                    print('  ' + n)
                return 0
        if not names:
            print(pal.dim('  no token%s%s' % (gone_from, ' holds "%s"' % args.search if args.search else '')))
            return 0"""),
("""        cli_sure(args, '%d token(s)%s are taken away for good' % (
            len(names), ' holding "%s"' % args.search if args.search else ', every one'))""",
 """        cli_sure(args, '%d token(s)%s%s are taken away for good' % (
            len(names), gone_from, ' holding "%s"' % args.search if args.search else
            ('' if gone_from else ', every one')))"""),
("""        store.add_event('tokens', '%d token(s) taken away on the command line%s' % (
            gone, ' - those holding "%s"' % args.search if args.search else ' - every one'), 'warn', who=who)""",
 """        store.add_event('tokens', '%d token(s) taken away on the command line%s%s' % (
            gone, ' -' + gone_from if gone_from else '',
            ' - those holding "%s"' % args.search if args.search else ('' if gone_from else ' - every one')),
            'warn', who=who)"""),
])

edit(PARTS / '50_storage.py', [
("""        quoted = value.startswith('"')
        value = value.strip('"')
        if value == '':
            return None                      # still being typed""",
 """        quoted = value.startswith('"')
        if value == '""' and kind == 'text':
            # Empty, written so (1.0.343): owner:"" - the tokens with no owner's name.
            neg = bool(lead) != (op == '!=')
            empty = "COALESCE(%s, '') = ''" % column
            return ('NOT (%s)' % empty if neg else empty, [])
        value = value.strip('"')
        if value == '':
            return None                      # still being typed"""),
("""               ('owner', 'the owner\\'s name from the directory', 'owner:"Jan Novak"'),""",
 """               ('owner', 'the owner\\'s name from the directory - "" for none', 'owner:"Jan Novak"'),"""),
])
