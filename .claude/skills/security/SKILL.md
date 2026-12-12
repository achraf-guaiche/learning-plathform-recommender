---
name: security
description: Project security and privacy rules. Use when working on authentication, sessions, roles, file uploads, signed links, tracking consent, data export, secrets or any admin route.
---

# Security and privacy rules

## Accounts

- Argon2id for passwords. Cookies are HttpOnly, Secure and SameSite, with CSRF protection on every state change.
- Rotate the session at login; revoke all sessions after a password reset.
- Reset tokens are single-use, short-lived and stored hashed.
- Login and reset responses never reveal whether an account exists. Rate-limit both.

## Access

- Check the role on the server for every admin route; hiding a button is not protection.
- Check ownership for every personal resource, and test that one learner cannot read another's data.
- Registration always creates a learner; the client can never choose its role.

## Uploads

- Check size and real file signature, not only the extension. Generate storage names on the server.
- Storage stays private; access uses short-lived signed links (`services/streaming.py`), which also need a session.
  Keep the signature in the query string: paths are logged, query strings are not.
- Content files go through `services/files.py`: type checked from the first bytes, size counted while reading.
- Serve stored files with a fixed content type and `X-Content-Type-Options: nosniff`.

## Privacy

- No behavior tracking before consent: check `users.consent_at` on the server, in the same transaction as the write.
- Progress and feedback are saved without consent, for the learner alone: training, dashboards and exports must leave
  out learners whose `consent_at` is null.
- A new table about learners' activity goes in `TABLES` of `services/history.py`, so they can see and delete it.
- Deleting history or an account also removes the events that feed training.
- Dashboards and exports show salted pseudonyms, never emails or ids.
- Protect CSV exports against formula injection.

## Audit

Log who published, rolled back, changed a role or exported data.

## Before finishing

Run the built-in `security-review` skill on auth, upload and export changes.
