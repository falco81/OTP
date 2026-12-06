## 1.0.351 — 6 December 2026

**Added (monitoring)**: the protections are seen by the monitoring - a guessing attack was not seen at all. SNMP `otpProtection` (`.18`): the sign-in protection of RADIUS on, the places (Calling-Station-Id) it blocks now and those still counted, the names and addresses refused signing in to the pages (administration, enrolment) and those still counted - these four each node's own -, and the tokens locked out by their wrong codes (both nodes). Prometheus: `otp_guard_on`, `otp_lockouts{by,state}`, `otp_tokens_locked`.

### Added
- **OTP-MIB** (revision of 6 December 2026): `otpProtection` - `otpProtGuardOn`, `otpProtPlacesBlocked`, `otpProtPlacesCounted`, `otpProtSignInBlocked`, `otpProtSignInCounted`, `otpProtTokensLocked`.
- **Zabbix 7.0 template "otp by SNMP"**: six items (component *protection*); three triggers - *Many places blocked by the sign-in protection*, *Sign-ins to the pages refused for wrong passwords*, *Many tokens locked out* - with their limits as macros (`{$OTP.PROT.PLACES.WARN}` 5, `{$OTP.PROT.SIGNIN.WARN}` 3, `{$OTP.PROT.TOKENS.WARN}` 10); the graph *otp: Protections*; on the dashboard's last page (now *Certificates, sign-in, backups, protections*) the four counts and the graph. Imported over the one before: the objects before keep their UUIDs.
- docs/monitoring.md: the new metrics and objects.

### Tested
- The whole template checked against Zabbix 7.0's own import validator, every OID against OTP-MIB; every object asked over SNMPv3 (authPriv) with real lockouts made: a place blocked by its names, one only counted, an administrator's name refused and its twelve addresses counted, a token locked out - and all back to 0 once cleared.
