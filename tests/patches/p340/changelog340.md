## 1.0.340 — 30 November 2026

**Fixed (tokens)**: Names from the directory on the Tokens tab asked the directory only for tokens without their owner's name - a name changed in Active Directory (a new surname, a display name put right) stayed on the token as it was, and the button said 0. Pressed, it now takes every token's name as the directory of its realm has it now and says how many were renamed. The hourly fill in the background still only gives a name to tokens that have none.

**Changed (settings)**: Settings → Accounts - "The groups, and what each one may do" (Find the groups, Try a sign-in) is right under the groups of full administrators, token administrators and read-only accounts it is there to fill, not below Kerberos, certificates and the sign-in page.

