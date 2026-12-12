## 1.0.360 — 2026-12-12

### A node put back to a snapshot is found - for certain, within a minute

A virtual machine of a cluster reverted to a snapshot, or put back from a disk backup (Veeam,
VMware, Hyper-V), comes back with a database older than what the other node already took from it.
Replication cannot mend that, and until now nothing said so: the two databases drifted apart with
no error anywhere, and only `otp --ha-compare` showed it - if somebody ran it.

- **The chain in the heartbeats.** Each node's heartbeat (every 15 s) carries the next link of a
  chain of its own: a hash of the link before and 16 random bytes. A node put back cannot write
  the links the other node already saw - not even as many beats again. Each node checks the
  other's chain, and tells it what it saw of it: a node finds by itself that it went back
  (*the other node already had heartbeat 120, this node remembers 104*). Nothing is guessed from
  times or clocks.
- **Never a snapshot:** a restart of the daemon or of PostgreSQL, replication paused or stopping,
  a node away for long, a rebuild, a copy put back (`otp --restore`, the pages, a remote backup) -
  each tested. A finding holds 35 s before it is said; a copy put back starts new chains.
- **What is done about it:** an event (level error) on both nodes, the problem on top of every
  page, a mail of the alerts (`revert:NODE`), `otp --ha-status`, `healthz?check=all` answers
  `503 degraded: put back to a snapshot`, and the new card **Settings → High availability →
  Snapshots and disk backups** with the way out - *Rebuild this node from the other*. The rebuild
  ends it on both nodes by itself.
- **Step aside until rebuilt** (off by default - as until now RADIUS goes on answering on both):
  chosen on the card, the node that went back stops answering RADIUS and gives up the VIP address,
  only while the other node answers - never both.
- One node, or two nodes on one shared database: nothing of this runs, nothing changes.
- docs/snapshots.md: VM snapshots and Veeam with otp - one server and a cluster, what is safe, what
  to do after a restore.

### Snapshots of one server, tested

A server with SQLite, PostgreSQL or MariaDB snapshotted while it runs under load (everything that
writes stopped for one instant and copied - what a snapshot without quiescing holds), then
switched off hard and put back: tested three times per engine. It starts by itself (the
database's own crash recovery), every table passes its integrity check, the data are exactly
those of the moment of the snapshot.
