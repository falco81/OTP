## 1.0.358 — 10 December 2026

**Tokens: more rows on a page, the state on one line; Clear says when something is filtered.**

### Changed
- **Tokens → rows on a page**: 1000, 2000 and 5000 besides 50, 100 and 500 (100 still chosen as it comes). The server gave up to 5000 already.
- **Tokens → State**: the state's pill (*in use*, *switched off*…) and the directory's (*account switched off*, *gone from the directory*, *password expired*…) stand on one line, centred alike - they sat a few pixels apart, or the directory's went under the state's.
- **Clear** (Tokens, Log, Events, Enrolment, Outgoing mail): yellow only while something is filtered, and as every other button - not faded - when nothing is. It stayed yellow after being pressed, and did not turn yellow when a menu filled the search box (*Only @domain*, *Show in the Events*).
- **Tokens → Clear** takes away a ready-made filter and a filter by the owner's account in the directory (*Gone from the directory*, *Account switched off*…) too - it left them on - and turns yellow while one is chosen.

