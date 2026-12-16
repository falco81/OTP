## 1.0.364 — 2026-12-16

### Sign-ins with a realm's groups: milliseconds, not seconds

- **A realm with groups, nested counted** (the default) asked the directory for every group the
  account is in, across the whole domain, with Active Directory's in-chain rule - and once more for
  the groups its primary group is in. On a large AD that took 2.6-4.2 s of every VPN sign-in (the
  log's step *a member of …*), and the VPN waited for it. The realm's groups are now asked one by
  one, in the realm's order, by a search of the account itself with the in-chain rule on
  `memberOf` - milliseconds each, the first group the person is in ending it. The answer is the
  same as before: groups inside groups, the primary group and the groups it is in, a group named
  without its place taken as the one group it is. Realms with *Groups inside groups count* off were
  fast already and are unchanged.
- **An administrator signed in from the directory** has the role looked at again every few minutes
  as they click - the same way now: the three role groups alone.
- A refusal for no group in the log now reads *in none of them (nested counted), none of them one
  of: …* where it counted every group of the account.
