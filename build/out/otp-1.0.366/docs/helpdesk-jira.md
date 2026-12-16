# The helpdesk: incidents in Jira (Settings → Helpdesk (Jira), 1.0.366)

otp can raise its **gravest problems** as tickets in **Jira Service Management**, on Jira Cloud
or Jira Data Center / Server. A problem gets **one ticket while it lasts**. The ticket is
commented while the problem lasts (as set), and commented and moved to *Resolved* when the
problem is over. Every part of this is a setting, so the helpdesk is never flooded.

**It is off as it comes. Nothing is sent until it is switched on.** Switched on, it starts in the
**trial**: each turn runs as it would, the log says what it would raise, comment and close, and
nothing goes to Jira. Switched to *Live*, it raises for real.

**As it comes, only the gravest problems are sent**, and only their faults, never warnings: RADIUS
not answering, a node gone, the database, a directory none of whose servers answers, a full
disk, a backup, otp's own certificate. Everything else is there to switch on, and off as it comes.

## Where the problems come from

The problems are the same as those the alerts mail ([monitoring.md](monitoring.md),
`alert_problems`). The helpdesk does not need the alert mails switched on. It asks itself once a
minute, on the node that sends the alerts, in the alerts' turn (`helpdesk_tick`), so in a cluster
only one node raises tickets. A fault in the helpdesk never stops that turn or the alerts: it is
written to the log at most once every 15 minutes.

Each problem falls in a **category** by its key. The longest prefix wins, so `radius:trouble:`
goes to *RADIUS in trouble*, not to *RADIUS not answering*.

| Category | Problems (keys) | As it comes |
|---|---|---|
| RADIUS not answering | `radius:` | **on**, faults, after 5 min, Highest |
| Nodes and the cluster | `node:`, `split:`, `vip:`, `clash:`, `revert:` | **on**, faults, after 15 min, Highest |
| The database | `db:`, `dbguard:`, `key:`, `repl` (the replication down) | **on**, faults, after 10 min, Highest |
| Directories | `dir:` | **on**, faults, after 15 min, High |
| Disks | `disk:` | **on**, faults, after 30 min, High |
| Backups | `backup:`, `rbackup:`, `rbverify:` | **on**, faults, after 120 min, High |
| otp's own certificates | `cert:`, `acme:` | **on**, faults, after 60 min, High |
| RADIUS in trouble | `radius:trouble:` | off |
| The replication behind | `repl:` | off |
| Time and clocks | `time:`, `clock:` | off |
| Versions and updates | `versions`, `upgrade:`, `osup:`, `reboot:`, `after:` | off |
| Security | `sec:`, `hisec`, `selinux:` | off |
| Mail, SMS and logs | `mailq`, `sms:`, `ship:`, `snmp:` | off |
| Anything else | the rest | off |

**Why these are on:** each one stops sign-ins, or will stop them, or loses data, and none of them
fixes itself. **Why the rest is off:** each one either passes by itself (a slow RADIUS, the
replication behind, a clock a little off) or is planned work (updates, a restart waiting). The
alert mail covers them. The delays ("after N min") count from when otp first saw the problem, so
a node restarting or a directory server rebooting never raises a ticket.

## Connection

| Setting | |
|---|---|
| Which Jira | **Cloud** (`https://firm.atlassian.net`) or **Data Center** (`https://jira.firm.cz[/jira]`, with its context path) |
| Signing in | *User and token*: `Authorization: Basic` with the account's e-mail and an API token (Cloud: id.atlassian.com → Security → API tokens), or a user and password (Data Center where basic sign-in is allowed). *Personal access token*: `Authorization: Bearer` (Data Center 8.14+) |
| The token | kept **sealed** in the database (`helpdesk:config`, as the other secrets of otp). It is never shown again and is never in a log, an event or an answer of the API. The pages see `••••••••` |
| TLS | its certificate checked (off only for a test); a CA of your own (PEM) for a Data Center behind the firm's CA; through the proxy of Settings → Proxy (off as it comes); a timeout |
| A ticket is | a **service desk request** (`POST /rest/servicedeskapi/request`: the service desk and its request type, which *Load from Jira* reads) or a **Jira issue** (`POST /rest/api/2/issue`: the project and the issue type) |
| Assignee, labels, components | on every ticket. The assignee is an `accountId` on Cloud and a username on Data Center |
| A label of the problem | `otp-<12 hex>` (of the problem's key and the site tag) on each ticket. *Look for it first* below finds it |
| Set the priority | off where the request type's form or the screen has no priority |
| Other fields (JSON) | merged into each ticket's fields, e.g. `{"customfield_10010": {"id": "10200"}}` |

*Try the connection* asks Jira step by step: `serverInfo` (what Jira it is), `myself` (who otp
signs in as), then the service desks and request types, or the projects. Each step says what
Jira answered: 401 means the user or the token, 403 a missing permission (or the CAPTCHA of a
Data Center after wrong passwords), 404 not there or not visible to the account.

## What is sent

For each category: **on or off**; the **level** (only faults, or warnings too); **lasts at
least** N minutes; the **priority**; a comment every N hours; **close when over**; its own
labels.

**Never sent**: words. A problem whose key, title or text holds one of them is never raised (a
test node, for example). **Muted**: a problem muted on the Overview for a day or for good, and
unmuted there.

## Routing

Rules are looked at in order, and the first that matches decides. A rule matches by
**categories** (none chosen: any), **level** and **words in it**. It either **leaves the problem
out** or sends it elsewhere: another service desk and request type (or project and issue type),
priority, assignee, labels, components. A problem no rule matches goes as set in Connection.

## Floods

| Setting | As it comes | |
|---|---|---|
| Limits | 6 an hour, 30 a day | new tickets at most. The rest wait (faults first, then the oldest) and are raised when there is room, if they still last. Comments and closing are not counted |
| A storm | more than 5 within 10 min | one ticket that lists them all (`otp-storm`), closed when every one is over. A network or a node down is one cause |
| Quiet hours | off (22-7) | no new ticket then, it waits. Faults may go through, as set |
| Held in maintenance | on | while a node is in maintenance or being upgraded (the alerts' quiet), nothing new is raised |
| While it lasts | a comment every 24 h | internal (or public) comments: "still there" |
| A ticket closed in Jira | left closed | closed by a person while the problem lasts: no comments, not raised again until it is over and back |
| Look for it first | on | before a new ticket, Jira is asked for an open one with the problem's label. It is taken over, not raised twice (after a lost state or a database put back) |
| When it is over | after 30 min, comment and move | not at once, so a problem that comes and goes does not close and open tickets all day |
| Back again | within 24 h | the same ticket, commented "it is back" and moved back (*Reopen*) as set |

If Jira refuses or cannot be reached, the turn stops and the log and the pane say so. An event
`helpdesk` (warn) is written the first time and every sixth time. Jira is not asked again for 5
minutes, doubling up to an hour (or as its `Retry-After` says for 429).

## Texts

**Language**: Czech, English, the alerts' language, or **both** in one ticket. Each language
has its own **summary** and **description**, with the parts between braces filled in:

| Put in | |
|---|---|
| `{title}` `{said}` | the problem in one line, what otp says of it |
| `{howto}` | what to do first, for its kind of problem |
| `{facts}` | the category, level, node, since, how long, the site, otp's version and the problem's key |
| `{details}` | what to do first, for its kind of problem |
| `{steps}` | empty in otp |
| `{link}` `{url}` | *Open in otp:* and the address, or the address only |
| `{category}` `{level}` `{node}` `{since}` `{duration}` `{site}` `{version}` `{key}` `{route}` | each alone |

**Form**: plain text or **Jira wiki markup**. The preview shows a ticket as Jira shows it, for a
problem there is now (●) or a made-up example of each grave kind (○).

**The log as an attachment** (on): each new ticket gets a text file with the ticket's text and
the warnings and faults of the last 24 hours of its node, at most 512 kB.

**Never in a ticket or its file**: a password, a token, a private key, a database's password.

## Overview, log, test

The **Overview** lists every problem now with what it gets (its ticket, *waits N min*, held by
the limit or the quiet hours, not sent, muted, left out) and why. Problems can be muted for a
day or for good, and forgotten (otp forgets the ticket, Jira is not touched). *Run a turn now*
runs at once. *Raise a test ticket* raises a real ticket saying it is a test, whatever the trial
and the limits. The **Log** keeps the last 400 actions.

**Events (and so the SIEM):** every change of the settings (who changed it, on, trial or off),
every ticket raised, a test ticket, a mute, a forget, and Jira refusing.

## The API and the command line

    GET  /api/helpdesk                  the settings (the token masked), what each problem gets,
                                        the tickets, the limits used, the log
    POST /api/helpdesk {action: save, settings}      only what is sent is changed
                       {action: try, config?}        the connection tried
                       {action: lookup, what, ...}   servicedesks, request_types, fields,
                                                     projects, issue_types, priorities
                       {action: sample, settings?, key?}
                       {action: test | run | log}
                       {action: mute, key, until}  {action: forget, key}

Only a full administrator. On the command line (each with `--json`):

```bash
otp --helpdesk
```
```bash
otp --helpdesk try
```
```bash
otp --helpdesk run
```
```bash
otp --helpdesk log
```
```bash
otp --helpdesk trial
```

`otp --helpdesk live` and `otp --helpdesk off` switch it.

## Kept where

In the `meta` table: `helpdesk:config` (the settings, the token sealed), `helpdesk:state`
(which problem has which ticket, when each was first seen, the times tickets were raised),
`helpdesk:log`. They are in every backup of the database and replicated, so the other node takes
over as it is. They are not in *Export and import*.
