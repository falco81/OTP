# The database

Everything otp keeps is in one database: the tokens, the clients, the realms,
the directories, the settings saved on the pages, the accounts, every RADIUS
request, every check of a code, every event.

| Engine | When | Needs |
|---|---|---|
| SQLite — a file, `/var/lib/otp/otp.db` | the default; one server | nothing |
| MariaDB / MySQL | a database server you already run, or two otp servers on one database | `python3-PyMySQL` (`--with-db mariadb`) |
| PostgreSQL | the same | `python3-psycopg2` (`--with-db postgres`) |

A PostgreSQL or MariaDB on a server of its own can be looked after by otp as one on its own
machine - its certificate, its settings and their restart, its firewall - through a small
agent installed there (`install.sh --db-server`, 1.0.289): [external-database.md](external-database.md).

The database's own address cannot live in the database, so `db_engine`,
`db_host`, `db_port`, `db_name`, `db_user`, `db_password` and `db_timeout_s`
are kept in `/etc/otp/config.json`. Everything else saved on the pages
lives in the database and wins over that file.

## The key of the tokens

The key of every token, the shared secrets of the clients and the passwords
of the directories are sealed with `/var/lib/otp/secrets.key`. A copy of the
database without that key is a copy whose tokens cannot be opened: every
backup is written with the key beside it (`otp-YYYYMMDD-HHMMSS.key`), and a
copy carried to another machine needs it in `/var/lib/otp/` there.

## Copies

One a day at `backup_at` (03:30), the last `backup_keep` (14) kept, in
`/var/lib/otp/backups/` — gzip'd JSON lines, the same for every engine, so a
copy from SQLite goes into PostgreSQL and the other way round.

```bash
otp --backup                                        # one now
otp --restore /var/lib/otp/backups/otp-….json.gz --yes
```

## Moving to MariaDB

```sql
CREATE DATABASE otp CHARACTER SET utf8mb4;
CREATE USER 'otp'@'localhost' IDENTIFIED BY '…';
GRANT ALL ON otp.* TO 'otp'@'localhost';
```

## Moving to PostgreSQL

```bash
sudo -u postgres psql -c "CREATE USER otp PASSWORD '…'"
sudo -u postgres psql -c "CREATE DATABASE otp OWNER otp"
```

## Then, for either

```bash
otp --backup
systemctl stop otp
# /etc/otp/config.json:
#   {"db_engine": "postgres", "db_host": "127.0.0.1", "db_port": 5432,
#    "db_name": "otp", "db_user": "otp", "db_password": "…"}
otp --restore /var/lib/otp/backups/<the copy just made> --yes
systemctl start otp
otp --status
```

The tables are made by otp itself. `test/engines.sh` runs the whole flow —
restore, a client, a realm, a token, real RADIUS packets, the logs read back,
a copy — on each engine.

## Data checksums (1.0.370)

PostgreSQL can keep a checksum with every page of its files and check it on
every read. A page the storage changed under it - a write lost or torn after a
power cut, a write cache that said written too early - is then said as an error
(and counted: `pg_stat_database.checksum_failures`) instead of read as it is. A
PostgreSQL made by `initdb` without `--data-checksums`, as RHEL's
`postgresql-setup --initdb` does, has them off.

*Settings → The database → Data checksums* shows them for each node: on or off,
the size of the database, and any page found changed. `otp --pg-checksums`
says the same on the command line.

Switching them on rewrites every page, with PostgreSQL stopped - a few seconds
for a database of otp's size. As root:

```bash
otp --pg-checksums on --yes
```

- **A single server**: otp and PostgreSQL are stopped cleanly, `pg_checksums
  --enable` runs over the data folder, both start again. RADIUS does not answer
  for those seconds.
- **A cluster**: one node at a time. The node goes into maintenance (the other
  answers RADIUS), otp and PostgreSQL stop, every page gets its checksum, both
  start, it waits for both directions of the replication, and the node is back
  in service. Then the same on the other node. It refuses while the other node
  is not in service, or the replication is broken.

### From the pages (1.0.371)

A full administrator can do the same from *Settings → The database → Data
checksums*: each node that has them off has a **Switch on** button (on the
node of the page itself: **Switch on here**). The one to press first is blue -
the other node, so the page stays up meanwhile.

- The ask is written into the database; the node it is for takes it up within
  a few seconds and hands it to its own root helper (`otp-web.path`), which runs
  exactly the command above in a unit of its own (`otp-pgsums-…`), as the
  administrator who asked.
- The card follows it in six steps - *Out of service, PostgreSQL stopped,
  Checksums written, PostgreSQL started, Replication back, Back in service*
  (five on a single server) - with the time it has taken and what the command
  says, from any node's pages.
- Switching on the node of the page: its database is away for a few seconds;
  the page says so and carries on by itself.
- One node at a time, and never with an upgrade, a rebuild or anything else
  that stops a node going on. The button says why it cannot be pressed: the
  other node away or in maintenance, the replication broken or not going both
  ways, PostgreSQL on a database server of its own, or the node on an older
  version.
- When it fails the node stays in maintenance with the reason on the card; the
  database is as it was. Put it right, then *Settings → Maintenance* or
  `otp --maintenance off` on that node.
- Events: who asked, from which node (`… asked for the data checksums of otp2 to
  be switched on`), and the end (`admin (pages, on otp1) switched the data
  checksums of otp2 on`, or why not) - in the event log and so in the SIEM.
- Interrupted, PostgreSQL starts with them off, as before; nothing is lost.
- Not here: a database on its own server (the db agent's, or a remote one) -
  `pg_checksums --enable` there, by PostgreSQL's own tools.

Nothing in otp changes with them: the same rows, the same replication.

## Tuning PostgreSQL for its machine (1.0.377: every node)

*Settings → The database → Tuning* works out the settings that suit the
machine PostgreSQL runs on - memory, processors, SSD or a disk that spins -
and shows them beside what is set now: `shared_buffers`,
`effective_cache_size`, `work_mem`, `maintenance_work_mem`, the WAL sizes,
`random_page_cost`, `effective_io_concurrency` and the worker counts. Most
take at once; `shared_buffers`, `wal_buffers` and `max_worker_processes` only
when PostgreSQL starts.

`wal_buffers` left to PostgreSQL (`-1`, the usual) is a 32nd of
`shared_buffers`, at most 16MB: a lowered `shared_buffers` lowers it too at the
restart. Since 1.0.378 it is written together with `shared_buffers` (its row
says *with shared_buffers*), so one run is enough - before, a second run was
needed for `wal_buffers` alone.

**Read again** (1.0.379) asks every node at once to work its settings out
anew - each card then says *worked out … ago*; a node that does not answer
within 30 s is said. It changes nothing, so any administrator who sees the
popup may ask it; the events say who did.

After a run the popup reads every node again (*Reading every node again
after the run*) until each has worked its settings out anew - a few seconds -
and offers nothing meanwhile; a node's count is never one from before its run.

**The administrator's password**: tuning from here needs none - each node's
root helper puts the settings in as the `postgres` account. *This node only,
with a password…* is the way of before, for one node, kept for a PostgreSQL on
a server of its own (no root helper there); it is not needed in a cluster.

### In a cluster: every node from one page

Each node works its settings out **for its own machine** every few minutes and
says them in its health row, so the popup shows both nodes side by side - each
with its memory and processors, how many settings would change and whether
PostgreSQL restarts for them - and, on a tab per node, the table of what would
change and why. Machines that are not alike are said: each node is tuned for
its own, so a node with less memory than it should have gets smaller values
(give it its memory first, then *Read again*).

**Put it in on both nodes** does them one after the other, never both at once:

1. The node **not** holding the VIP address first; the one holding it last, so
   the address moves once, to a node already done.
2. On each node its own root helper (`otp-web.path`) runs
   `otp --pg-tune apply --yes` as root, in a unit of its own (`otp-pgtune-…`):
   the settings are put in as the `postgres` account (`ALTER SYSTEM`, then
   `pg_reload_conf()`) - **no administrator's password**, and nothing passes
   between the nodes but the ask.
3. Where a setting takes only at a start: the node goes **out of service**
   (maintenance - RADIUS and `/healthz` say so, so keepalived and a load
   balancer turn away), the **VIP address** is waited for until it is on the
   other node (60 s at most), the connections drain, **PostgreSQL restarts**,
   every setting is checked in effect, the **replication** is waited for until
   it goes both ways again, and the node is **back in service**.
4. 20 s after that the node itself asks the next one.

The popup follows it in six steps - *Settings put in, Out of service, VIP
address moved, PostgreSQL restarted, Replication back, Back in service* (two
when nothing restarts) - from either node's page; the page of the node being
restarted goes quiet for a few seconds and carries on by itself. **Only
otp2** on a node's card does just that node.

It is refused - and the button says why - when a node has not said its plan
(an older version, or it is not running), the other node is not in service to
answer RADIUS meanwhile, the replication is broken or not going both ways, an
upgrade, rebuild or the data checksums are going on, or PostgreSQL is not on
the node's own machine (the db agent's, or a remote one: tune it there, or with
**This node only, with a password…**).

When it fails, the nodes after it are not asked; a node that went out of
service and did not come back stays in maintenance with the reason in the
popup: put it right, then *Settings → Maintenance* or `otp --maintenance off`.

Events, in the event log and so in the SIEM: who asked and from which node
(`admin asked for the database server of otp2 to be tuned for its machine
(from otp1), then otp1`), each node's settings (`the database server of otp2
was tuned for its machine by admin (pages, on otp1): shared_buffers 737MB ->
…`) and its restart.

### On the command line, as root on a node

```bash
otp --pg-tune
```

shows what would change; `otp --pg-tune apply --yes` puts it in on this node,
with the same maintenance, VIP address, restart and replication steps. One node
at a time.

### A single server, and Undo

On a single server (or with **This node only, with a password…**) the popup is
the one of before: the PostgreSQL administrator's password typed once, the
plan, **Put it in**, and **Undo** to the values before. A restart of a single
server means RADIUS does not answer for those seconds.

## How long things are kept

`retain_radius_days` (180), `retain_otp_days` (180), `retain_events_days`
(365); 0 keeps for ever. The tidying runs every hour, or `otp --tidy`.
