# Decision 003: server-side sessions

**Date:** 2026-12-11 · **Status:** Accepted

| Topic | Decision | Reason |
| --- | --- | --- |
| Sessions | Random token in a cookie, its hash in PostgreSQL, 7 days | Can be revoked at once, unlike a JWT |
| CSRF | Token derived from the session, plus an origin check on every change | The origin check also covers login, where no session exists yet |
| Reset email | Sent by the worker for known and unknown emails alike | Response time cannot reveal whether an account exists |
| Reset link | Token after `#` | It never reaches server logs |
| Rate limits | Redis; login limited mostly per email and address together | A stranger cannot easily lock out someone else |
| Redis outage | Login answers 503 | Failing open would disable the limits |

Registration says when an email is already used. Hiding it would require confirming emails first.
