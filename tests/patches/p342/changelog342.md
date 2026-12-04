## 1.0.342 — 4 December 2026

**Fixed (message texts)**: Settings → Message texts → A token with its QR code showed no preview - "it broke", and `no sender address is set` in the service's log - while mail was not set up yet (no From address). The preview is only looked at, never sent: it is now shown whether mail is set up or not. Sending a sample still needs the From address, and says so.

**Fixed (SSH server)**: a read of a node's SSH server that its root helper did not answer in time - busy a few minutes with something else asked of it, such as SELinux's module - stayed on the page ("the root helper of this node did not answer in 60 s") until another change was made. It is now tried again in 30 s and gone once a read gets through. A root helper not answering in time is said as possibly busy with something else, not only as not running.
