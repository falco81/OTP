## 1.0.355 — 8 December 2026

**Fixed (realms, RADIUS repeats)**: a realm saved under the name of a realm it takes into itself was refused; a NAS's repeat coming the moment the answer went got nothing.

### Fixed
- **A realm taken into another under its own name** (for example *corp* saved as *Corp*, taking the old *corp* in): meant to be allowed since 1.0.350, refused all the same with *there is a realm called corp already*. It is let through now, and the whole change - the realm taken in removed, this one written, the clients moved over - is done at once: a fault half way leaves everything as it was.
- **RADIUS: a repeat right after the answer**: the answer to a sign-in was kept for the NAS's repeats only after it was sent. A repeat arriving in between found the request "still being answered" and was dropped, so the NAS heard nothing and could take the server for dead. It is now kept before it is sent - for refusals, accepts, challenges, accounting and Status-Server.

