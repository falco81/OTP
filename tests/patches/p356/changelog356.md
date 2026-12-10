## 1.0.356 — 10 December 2026

**Roles: a new token by mail only**: a switch for what a token administrator sees of a token it makes - its QR code, key and recovery codes on the screen (on, as before), or nothing of it: the token goes to its owner by mail.

### Added
- **Settings → Roles → The keys of tokens → See a new token when making it**: on as it comes, so nothing changes until it is switched off. Switched off, a token administrator makes a token of the authenticator app only to go to its owner by mail: the dialog has *Send the QR code* on and fixed, says why, and the server refuses a token not to be mailed, a wrong address or mail switched off before anything is made. What the page is given of the token made has no QR code, key or recovery codes; the mail has them whole. A token with codes by mail or SMS is made as before, its recovery codes not shown. A full administrator is not touched by it.
- **Events**: a token made so is written down as *made a token for … (its QR code and key not shown - by mail only)*, and the mail as before.
- **A mail that fails for good** (refused by the receiving side, no sender address set): the token is taken back - not left in use with a key nobody has, which a token administrator could not replace - and the page says why; a mail only delayed is sent from the outgoing mail as before.
- **The practice window**: mail is on in the copy (sent nowhere), so a role switched to *by mail only* is shown as it is; making a token there by mail is, as before, not done.
- The ready-made sets that make tokens (*Everything*, *Everything, keys too*, *Help desk*, *Enrolment desk*) have it on, as before.

