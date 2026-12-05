## 1.0.348 — 5 December 2026

### Fixed (a backup put back on a cluster that runs)
- **The codes used and the sign-ins ended on the other node during a restore are kept.** A copy put back over a database in use leaves who is signed in as it is at that moment and only adds the copy's used codes to the ones there - it no longer empties the table. Before, a code (a recovery code too) used on the other node while a large copy was loading came over by replication, was emptied with the table on both nodes and was good again; a sign-out there was undone.
- **A copy without its key whose tokens the cluster's key cannot open is refused before anything is replaced.** An uploaded copy, a kept copy whose `.key` was gone, or `otp --restore` with no key beside it was put back, every token was then refused on both nodes, and the copy with the right key was refused as sealed with another key.
- **`otp --restore` and `otp --restore-bundle` say their job to both nodes**, as the pages do: the other node can no longer put back or erase at the same time, nor this node's service begin a job of its own.
- **A long restore stays "going on" for the other node.** The job's word is said again every half minute on a connection of its own while the copy loads; it went stale after five minutes and the other node took the job for dead.
- **A machine in use with no tokens is not taken for one installed anew.** Its tokens taken away by mistake and a backup put back, the local users and SSH keys removed since the backup (a key withdrawn) came back; a machine with events older than a day keeps its own.
- **Copies made on the command line are read at one moment** (`otp --backup`, `otp --rbackup-now`, the copy made before `otp --restore`), as the service's copies are since 1.0.328.

### Fixed (RADIUS - Cisco FTD, Omnisa UAG, Horizon Connection Server)
- **A node busy at the directory leaves the request to the other node** when *Step aside when the directory cannot be reached* is on and the other node is well and reaches the directory. It sent an Access-Reject, which FTD, UAG and the Connection Server take as the last word: a right password and code failed in a morning's crowd at a slow directory. Without the setting, refused as before.
- **Status-Server says "alive" only with the database there.** Without it no sign-in is answered, and a load balancer asking Status-Server kept sending them to the node.
- **An empty password is no guess** for the sign-in protection: a client asking first with no password no longer blocked the place shared by many.
