"""1.0.352 (deploy, OUTDIR): docs/directory-report.md."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])
(OUT / 'docs/directory-report.md').write_text('''# The directory report

Settings → Alerts and reports → **A directory report by mail** (1.0.352). A mail, on its own
schedule and to its own addresses, of the accounts in the directory (Active Directory, LDAP) that
own a token and are not as they should be.

## What can be in it

Each part is switched on or off in the settings, under the report's own switch:

| Part | Setting | What it lists |
|---|---|---|
| Gone from the directory | `dirrep_missing` | The account is no longer in the directory (deleted or renamed), but its token is still here. |
| Account switched off | `dirrep_disabled` | The account is switched off in the directory. |
| Locked out | `dirrep_locked` | The directory locked the account out after wrong passwords. |
| Password expired | `dirrep_pw_expired` | Its password has expired. |
| Account expired | `dirrep_expired` | The account itself has expired (`accountExpires`). |
| Password expires soon | `dirrep_pw_soon` (days, 0 off) | AD's `msDS-UserPasswordExpiryTimeComputed` within so many days. |
| Account expires soon | `dirrep_acct_soon` (days, 0 off) | `accountExpires` within so many days. |
| Tokens not used | `dirrep_idle` (days, 0 off) | No sign-in for so many days, or never since the token was made - any realm. |
| Accounts not looked at | `dirrep_unchecked` | A realm with a directory, but the account could not be looked at, or not lately. |

The accounts that came into a state since the period before are marked **NEW**. A part shows 300
rows at most; the rest are counted, and the Tokens page's ready-made filters list them all.

`dirrep_quiet` on: a scheduled report with nothing in it is not sent.

## Where it comes from

Never from the directory asked while the report is made. Each token's owner is looked up in the
background (Settings → Tokens → *Look at the owners' accounts in the directory by itself*, every
`dir_check_hours`, at most 10 accounts a second), and what was found is kept in the database - one
database, so the same on both nodes of a cluster. The report says when the accounts were last
looked at. With the look switched off (`dir_check` 0), only **Look now** on the Tokens page looks,
and the report says what that last look found.

## Schedule and addresses

`dirrep_every` daily, weekly (on `dirrep_day`) or monthly, at `dirrep_at`. `dirrep_to` empty: the
report's addresses, else the alerts'. The language is the report's (`report_lang`). In a cluster
one node sends it - the one that sends the alerts - once a period; a mail that did not go is tried
again in 30 minutes.

On the pane, **The report** card: *Look at it* shows the directory report as the mail will look,
nothing sent; *Send it now* sends it.
''')
print('p352 deploy ok')
