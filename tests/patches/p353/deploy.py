"""1.0.353 (deploy, OUTDIR): docs/role-preview.md."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])
(OUT / 'docs/role-preview.md').write_text('''# Open as this role - the practice copy

Settings → Roles → **Open as this role** (1.0.353). The real administration pages, clicked through as an
account of a role sees them, in a window over the page - with a made-up firm, never this server's data.

## What it shows

- The pages exactly as an account of the role gets them: the tabs, the lists, a token opened, the buttons.
  What a switch takes away is refused or emptied the way the server would do it, because the server's own
  routes answer - in the copy.
- The switches as they are on the Roles pane when the window is opened, **saved or not**: try a change
  before saving it. The header says when the switches are not saved yet.
- *Token administrators* or *Read only*, switched in the header. The domains of a token administrator
  apply too.

## What it is

A **practice copy**: a second process of otp, started by the daemon when a window first asks, with a
database of its own (SQLite) in a temporary folder, filled with a made-up firm - `corp.example`, 28
tokens in every state, four RADIUS clients, a month of sign-ins, events and enrolment. It ends itself
after 15 minutes with nothing asked; **Start again** starts it afresh. Each node of a cluster runs its own.

What is done in the window is done in the copy: switch a token off, let it try again, change its note,
take it away. Whatever would leave the copy is not done and is said so - *Not done in the practice
copy - nothing was changed*: mail and SMS, the directory, every setting, and the pages about the server
itself (its system, network, firewall, certificates, software).

## Why nothing reaches the server

| Layer | What holds |
|---|---|
| The frame | `sandbox="allow-scripts"`: an origin of none - no cookie of the sign-in, no storage of the real pages, no pop-ups, no downloads, no forms. |
| Its policy | `connect-src 'none'`, `form-action 'none'`: the browser lets nothing of the page out. `frame-ancestors 'self'`: shown only in these pages. |
| Its questions | Messages to the page around it, taken only from that frame and passed only to `POST /api/preview` (a full administrator's) - which hands them to the copy. |
| The copy | Its own process, database and folder; mail switched off in it; only reads and the changes of tokens are let through. |
| The window | Signed with HMAC under the key of the secrets, with its role, switches and domains, good for three hours. |
''')
print('deploy 353 ok')
