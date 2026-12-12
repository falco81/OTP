## 1.0.362 — 2026-12-12

### A node rebuilt from the command line starts a new chain

- **`otp --ha-resync` after a node was put back to a snapshot** left the finding standing on both
  nodes. The rebuild copies every row from the other node, this node's own heartbeat row too - with
  the chain of before and what was found about it - and the command line stops the daemon while it
  runs, so the daemon read that row back at its start and took itself again for a node put back.
  The rebuild now takes the chain out of this node's own row once it went through: a new chain at
  the next heartbeat, the other node takes it, the finding is over on both within a minute. The
  rebuild from the page (*Rebuild this node from …*) was not affected.
- Found by the new end-to-end test: two nodes, one put back to a real copy of its disk, found on
  both, rebuilt from the command line, then the same on both.

