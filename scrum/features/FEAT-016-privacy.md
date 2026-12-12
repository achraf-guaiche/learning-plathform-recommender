# FEAT-016: Consent, history and account deletion

**Status:** Review · **Sprint:** 3 · **Points:** 5 · **Branch:** `feature/FEAT-016-privacy`
**Specification section:** Learner requirement 8 (view and delete their history); Security: "Ask consent for tracking;
let learners delete their history and account"

## User story

As a learner, I want to decide whether my activity is used, see what is saved about me and delete it, so that I stay in
control of my data.

## Acceptance criteria

- [x] A new learner is asked once, and nothing is allowed until they accept
- [x] Saying no, or withdrawing later, limits nothing else in the application
- [x] Deleted history is gone from the database, the cards and the resume position
- [x] Deleting an account needs the right password, logs out every device and leaves no personal data in the database
- [x] No one can see or delete another person's history
- [x] All checks pass, plus a security review

## Result

- `PUT /auth/me/consent`, `GET` and `DELETE /me/history`, `DELETE /me/history/{content_id}`, `DELETE /auth/me`
  (routes missing from the specification)
- Migration 0010: `consent_answered_at`, so that a "no" is not asked again
- Question after the topics, with two buttons that look the same. Existing learners are asked at their next visit
- "Your data" for every role: consent, history in words with deletion, account deletion

## Decisions (approved with the plan)

- **Feedback and progress without consent are for the learner only.** Nothing enforces this yet, because nothing reads
  them for training: FEAT-020 (dataset loader), dashboards and exports must leave these learners out.
- **Withdrawing consent keeps the history**; deleting it is a separate choice.
- **The audit log keeps its entries**, which hold ids only.

Added while building:

- Staff are not asked. Without an answer, nothing is recorded; they can allow it in "Your data".
- Deleting a staff account writes `user.deleted` in the audit log: losing an admin must be visible to the others. A
  learner's deletion writes nothing.
- Content no longer published stays in the history without its title, and can be deleted.

## Security review (by hand)

| Risk | Answer |
| --- | --- |
| Someone uses an open session to delete the account | Password asked again; 5 tries in 15 minutes |
| Deletion requested by another website | CSRF token and origin check, as on every change |
| Another person's history | No route accepts a user id; tested with a second learner |
| Platform left without admin | The last admin is refused, with the same lock as role changes |
| Data forgotten by the deletion | A test searches every table for the id and the email; it covers future tables that hold data in the test |
| A new activity table forgotten in the history | A test compares the tables that refer to users with the history |
| Email or password in logs | None found after a full journey |

**Remaining:** a password reset email waiting to be sent keeps the address in Redis until sent, or 24 hours if sending
fails. Backups (FEAT-049) will hold deleted accounts until they expire.

## Tests

16 backend tests, 5 frontend tests and 1 Playwright journey (refuse, delete history, delete account, second device
logged out). The consent and data pages joined the sweep for overflow and accessibility.

**Commit message:** `feat(privacy): add consent, history and account deletion (FEAT-016)`
