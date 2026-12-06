## 1.0.350 — 6 December 2026

### Fixed (found under heavy load)
- **A right directory password no longer wipes out another sign-in's wrong one.** With the cap of wrong directory passwords per person on, a right password gave back the newest wrong-password count of the name rather than its own: with sign-ins of one name at once (the enrolment pages and an administrator's sign-in), a wrong password was never counted and the cap was reached later than set. Each one now gives back exactly its own.
- **A new realm with a name already taken is refused with a message.** It was a 500 ("the API broke") from the database; clients and directories already said "there is ... called ... already".

### Tested
- Every protection against guessing checked against its settings under heavy load (thousands of RADIUS requests and page requests a minute on the same server): the token's pause and lockout, a retransmit counted once, the guard of a place by names and by refusals, trusted places, no Calling-Station-Id, an empty password, the directory password of password + code, the administrators' sign-in by name and by address, the enrolment pages, clearing by hand and by time - and none of them counting into another.

