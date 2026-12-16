# A fresh container for the tests

The container has no systemd. What was needed to run `finalv.sh` again (1.0.364):

- `systemctl-shim.py` as `/usr/bin/systemctl` (the real one kept as `/usr/bin/systemctl.real`):
  postgresql, nginx, mariadb and php-fpm the distribution's way; every other unit from its
  ExecStart, its pid in `/run/shim`. A daemon a test starts itself (`dg/startd.sh`) counts as
  the unit's and is stopped with it.
- apt: nginx php8.3-fpm mariadb-server python3-pymysql p7zip-full openssh-server krb5-kdc
  krb5-admin-server krb5-user snmp snmp-mibs-downloader. nginx's default site: its `[::]:80`
  line commented out (no IPv6 here).
- `/tmp/claude-0/snmpvenv`: pysnmp 7 and `cryptography` (without it: "Ciphering services not
  available").
- `/home/claude/zabbix-src`: Zabbix release/7.0, `ui/include/classes/import` only (sparse).
- `/home/claude/otp`: falco81/OTP main (`release_push.sh`, and `dg/` reads its old releases).
- `mkdir -p /tmp/claude-0/chal /tmp/claude-0/dg`; `up.sh` after every restart.
- The signing key in `build/keys/` (never in git).

Still failing here whatever the version (1.0.363 the same): the client-certificate and card
tests (cert/, r277-r279, r285-r288: revocation cannot be checked in this container), sshd/,
r280/ui_sshkeys, r299/ui_pageup (steps counted), r358 browser 16/17, r249, acmepush (needs
falco81/ACME, not touched).
