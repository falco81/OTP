"""1.0.360 (deploy, OUTDIR): docs/snapshots.md; the mentions in backup-and-recovery.md and operations.md."""
import sys, pathlib
OUT = pathlib.Path(sys.argv[1])


def edit(p, pairs):
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (p, a[:60])
        s = s.replace(a, b)
    p.write_text(s)


(OUT / 'docs/snapshots.md').write_text('''# Snapshots and disk backups of the virtual machine

Veeam (agentless), VMware snapshots, Hyper-V checkpoints, Proxmox/KVM snapshots, a SAN snapshot of the
volume - anything that copies a whole disk of a running machine at one moment. What becomes of otp when the
machine is put back to such a copy, on one server and in a cluster, and what otp does about it (1.0.360).

## In short

| | One server | A cluster of two nodes |
|---|---|---|
| A snapshot as a backup | **Yes** - consistent after a restore | Yes, for losing a whole machine - see below |
| Putting one machine back | Fine: it is as it was at that moment | **That node must be rebuilt** from the other one |
| Found by otp | - (nothing to find) | **Yes, by itself**, within a minute of the node coming back |
| Needed in the backup tool | Nothing: no pre-freeze script, no application-aware mode | The same |

## One server

A snapshot of all the machine's disks taken at one instant is **crash-consistent**: to the database it is
the same as the power going off at that instant. Every engine otp uses comes back from that whole:

- **SQLite** (the default): the database is written in WAL mode. A transaction is in the copy entirely or
  not at all; the first open after the restore takes what was whole and drops what was half-written.
- **PostgreSQL** and **MariaDB** on the same machine: their own crash recovery (the write-ahead log, the
  redo log) at the first start, as after a power cut.
- **The key** that unseals the tokens (`/var/lib/otp/secrets.key`) is on the same disk, so it is in the same
  snapshot - a restored machine opens its own tokens.

What the restored machine does **not** have is what happened after the snapshot: tokens enrolled or changed
since, settings saved since, sign-ins since. Two things to know about that:

- **Recovery codes** used after the snapshot are unused again in the copy. Look at who used one since
  (*Events*) and make them new codes if it matters.
- **A code already used** after the snapshot could be accepted once more - only within its own 30 seconds
  plus the drift allowed, which has long passed by the time a restore is done. No action needed.

Tested on this release for each engine: a copy of the disk made at one instant while sign-ins, enrolments
and settings were being written, more written after it, the database killed, the copy put back - the server
starts, the database's own integrity checks pass, and its contents are exactly those of the moment of the
copy.

If the database is **on another machine** (an external PostgreSQL or MariaDB), a snapshot of the otp
machine does not contain it. Back the database up on its own, and keep the key file: without it the
tokens in a restored database cannot be unsealed ([backup-and-recovery.md](backup-and-recovery.md)).

## A cluster of two nodes

Each node has its own database, and the two keep each other up to date by logical replication: each node
sends what is written on it, and remembers how far the other node has **confirmed** it.

When one node is put back to an older copy of its disk, its database is older than what the other node has
already confirmed. Nothing sends the gap again:

- what was written on that node after the snapshot is gone from it, though the other node has it;
- what the other node writes from now on partly fails to come over (rows it changes that the old copy does
  not have, keys that collide with rows written again since);
- the two databases **drift apart quietly** - replication itself reports nothing wrong.

**The only repair is to rebuild that node from the other one**: its tables emptied and every row copied
over, both directions of replication made afresh. That is one button (or command) and takes seconds to
minutes, depending on the number of rows.

### otp finds it by itself (1.0.360)

Every node writes a heartbeat every 15 seconds, which replication carries to the other node. Since 1.0.360
each heartbeat is also a link of a **chain**:

- a count that only ever goes up, and a short hash made from the previous link's hash and a fresh random
  value - so no two machines, and no two runs of the same machine, ever make the same chain;
- the last 40 links;
- what this node last saw of the other node's chain.

A node put back to a snapshot comes back with an old link. It cannot know that by itself - its disk says
all is well - but the other node can, and the other node's own heartbeat tells it so:

- **Behind**: the other node has already seen a higher count from it than it has now.
- **Another branch**: the other node saw the same count from it with a different hash (the snapshot's
  machine went on and wrote other links than the ones seen).
- The other node sees the count go **down**, or a link that does not follow from the ones it saw.

A finding is held for 35 seconds and looked at again before anything is said, and a node also reads the
other node's heartbeat **straight from the other node's database** (once a minute) so that it does not
depend on replication alone to hear about itself.

What is **never** taken for a snapshot - each of these is in the tests:

- a restart of the daemon, of the database, of the machine (the chain is on the disk and goes on);
- replication paused or broken in either direction or both, for any time - and resumed;
- the other node away for hours;
- a rebuild of a node, and a copy restored with otp's own **Restore** (`otp --restore`): both start a new
  chain on purpose, and the other node takes it as one;
- a node of a version before 1.0.360 (it has no chain, and is not judged).

### What you see

- **Settings → High availability → Snapshots and disk backups**: a card with both nodes' chains as the
  other node checks them. Green while all is well. When a node went back: what was found, the heartbeat
  counts, how much at least is missing, and the steps, with the button **Rebuild this node from …** on the
  node that went back.
- The problem on top of every page, an event (kind `ha`, level `error` - sent on to the SIEM like every
  event), and the mail of the alerts.
- `otp --ha-status` on either node says it, with the commands to run.
- `healthz?check=all` answers `503 degraded: put back to a snapshot on …` on the node that went back, for a
  load balancer or a monitor that reads it.

### When a node finds it went back

Chosen on the card, for both nodes at once:

- **Warn** (the default, and what every earlier version did): all of the above; RADIUS goes on answering on
  both nodes.
- **Step aside until rebuilt**: also takes the node that went back out of service - RADIUS not answered
  there, the VIP address to the other node - **only while the other node answers**, so never both. It ends
  by itself once the node is rebuilt.

### What to do

On the node that went back, either on the card (**Rebuild this node from …**) or:

```bash
otp --maintenance on --why "put back to a snapshot"
otp --ha-resync --yes
otp --maintenance off
```

Then `otp --ha-compare` on either node says the same (differences only in `radius_log`, `otp_log` and
`events`, which grow all the time, are fine), and the card turns green.

If you know better - the node was rebuilt by other means, or it was not put back at all - the card has
**It was not put back…** (asked twice), which starts both chains afresh and writes down what was found as
an event.

### Restoring both nodes from snapshots (disaster recovery)

The two snapshots are from different moments. **Never start both restored machines at the same time.**

1. Restore the node with the **newer** snapshot and start it alone. It works as a cluster of one.
2. Restore (or install) the other node with its network off, start it, and rebuild it from the first one:
   `otp --maintenance on`, `otp --ha-resync --yes`, `otp --maintenance off`.
3. `otp --ha-compare` - the same.

Watch for **Veeam Instant Recovery** and similar: it starts the machine by itself, network and all. Start
such a restore with the network disconnected, or do the rebuild of step 2 right after.

### What to use the snapshots for

- In a cluster, a snapshot of each machine is a good backup **for losing a whole machine**: restore it, then
  rebuild it from the other node as above.
- For getting data back (a token taken away by mistake, a setting), use otp's own nightly copies - on each
  node, in *Settings → The database*: they are restored without breaking the cluster
  ([backup-and-recovery.md](backup-and-recovery.md)).
- For one server, a snapshot is a full backup by itself. Keep otp's own copies too: they are small, they
  can go off the machine ([remote-backups.md](remote-backups.md)), and they restore single tokens.
''')

edit(OUT / 'docs/backup-and-recovery.md', [(
    '''  ([section 6.3](#63-one-nodes-database-is-broken-or-behind)). A snapshot of
  a single server is fine as an extra.''',
    '''  ([section 6.3](#63-one-nodes-database-is-broken-or-behind)). Since 1.0.360
  the other node finds it by itself and says so on every page
  ([snapshots.md](snapshots.md)). A snapshot of a single server is fine as an
  extra - it is consistent after a restore.''')])

edit(OUT / 'docs/operations.md', [(
    '''  `otp --maintenance on` and `otp --ha-resync --yes` on it, then
  `otp --maintenance off`;''',
    '''  `otp --maintenance on` and `otp --ha-resync --yes` on it, then
  `otp --maintenance off`. Since 1.0.360 this is found by itself - the problem on
  top of every page, an event, `otp --ha-status` ([snapshots.md](snapshots.md));''')])
print('deploy 360: docs/snapshots.md')
