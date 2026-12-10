## 1.0.357 — 10 December 2026

**Events: everything done, set or looked at**: every action of an administrator, a person on the enrolment pages and the command line now writes an event with who did it - for the SIEM.

### Added
- **Actions that wrote nothing before**:
  - Signing out, of the pages and of the enrolment pages.
  - A code sent again on the enrolment pages.
  - A sign-in tried over RADIUS from Test and with `--radtest` (who, as whom, on which node, how, the answer - never the password or code).
  - Tidying the database (`--tidy` too), with what was deleted - events among it.
  - Forgetting an upgrade package, dropping a waiting certificate request, clearing the list of alerts sent.
  - Every test and probe: directories, isemon, proxy, SNMP and its trap, the database's encryption, the split arbiter, the clock, a certificate or a Kerberos ticket tried, ACME, updates of the system - one event per node with its result.
  - The practice window opened (as which role, with which switches).
  - Each code of the second step sent, each wrong one (not only the fifth).
  - Your own language and columns of a table, said once a minute at most.
  - The command line: `--confirm`, `--verify`, `--console-at-login`, `--console-users`, `--selinux …`, `--ha-join`, `--ha-resync`, `--trusted-proxy`, `--machine-kept putback`, `--rename-from-opt`, `--dump-copy` by hand, the console's live journal.
- **What was looked at**: the service log, the configuration exported (without secrets too), a person looked up in the directory, a person's mail and mobile, the reports' previews, a certificate request's UPN and SID - each written down. A token's window, its code now, its QR code and key, its recovery codes and a code tried are written every time, no longer once in 1-10 minutes.
- **Refused attempts**: whatever a role may not do, a throttle, high security, *showing keys is switched off*, a wrong current password, a wrong code or password on the enrolment pages - written as a warning with who and what was asked. The same one again within a minute is counted into the next ("and N more times in the last minute"), so a flood fills neither the events nor the SIEM; what the pages ask on their own (the status every few seconds) is not written.

### Changed
- **Who**: a failed sign-in, a certificate or Kerberos refusal, a backup and a dump made by hand, a firewall or network change put back carry who it was.
- **What changed**: a setting says what it was (`x=new (was old)`, secrets as `***`); a client, realm or directory saved says which fields changed (a secret only that it changed); a role changed says the one before; a token's note says what it says now; a firewall rule taken away says which; outgoing mail sent again or thrown away says which mails and to whom; tokens imported or restored are named.
- **To the SIEM from the command line**: `--ha-setup`, the standalone set-up and the backup service wrote their events into the database only - now into the SIEM too. A spool started by root is handed to the otp account, so the daemon takes it.

