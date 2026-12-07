## 1.0.352 — 7 December 2026

**Added (alerts and reports)**: a directory report - the token owners' accounts in Active Directory or LDAP that are not as they should be, by mail on its own schedule, to its own addresses, with its contents chosen. Look now on the Tokens page turns while the accounts are looked at, and the look by itself can be switched off.

### Added
- **The directory report** (Settings → Alerts and reports, *A directory report by mail*, off until switched on): the accounts gone from the directory while their token is still here, switched off, locked out, the password expired, the account expired, the password or the account expiring within N days, the tokens not used for N days or never, the accounts that could not be looked at - each part on or off. What came since the report before marked NEW; tiles with the counts; a part 300 rows at most, the rest counted. Daily, weekly (its day) or monthly at its time; its addresses (empty: the report's, else the alerts'); not sent when all is well if so set. Made from what the look in the background found - never the directory asked while it is made; one database, so one node of a cluster sends it, once a period, tried again in 30 min when it did not go. **The report** card: *Look at it* (the mail as it will look, nothing sent) and *Send it now*.
- The look at the owners' accounts reads when the password expires too (`msDS-UserPasswordExpiryTimeComputed`) and keeps when the password and the account expire.
- Settings → Tokens: **Look at the owners' accounts in the directory by itself** (on, as before) - off, only Look now looks; *every (hours)* shown under it.
- docs/directory-report.md.

### Changed
- Tokens → the owner's account in the directory: **Look now** turns while the accounts are looked at, is asked every few seconds until done, then the filters and the list are drawn again and a toast says so (before: drawn again 8 s, 25 s, 1 min and 2.5 min later, the button looking idle). *every N h* is a link to its setting.
