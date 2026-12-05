## 1.0.349 — 5 December 2026

### Fixed (RADIUS - Cisco FTD, Omnisa UAG, Horizon Connection Server)
- **Status-Server is answered again.** 1.0.348 began to check the database before saying "alive", but asked it the wrong way: the check always failed and no Status-Server was answered on either port. A FTD or UAG that watches its RADIUS servers with Status-Server, or a balancer in front of the nodes, took every node for dead. Sign-ins themselves were answered as before.

