# FEAT-015: Events and browser tracker

**Status:** Review · **Sprint:** 3 · **Points:** 8 · **Branch:** `feature/FEAT-015-events`
**Specification section:** "Events to collect" and its rules; table `events`; `POST /events/batch`; "Rate-limit login
and event routes"

## User story

As the team, we want to record what consenting learners do, so that recommendations can learn from it.

## Acceptance criteria

- [x] Sending the same batch twice stores it once
- [x] Without consent nothing is stored, and withdrawing stops it at once
- [x] Invalid events are refused without losing the valid ones in the same batch
- [x] Events survive a short network failure and closing the tab
- [x] Deleting history or the account removes them
- [x] All checks pass, plus a security review

## Result

- Migration 0011, table `events`; `POST /events/batch`: 1 to 50 events, 60 batches a minute for each account. The
  answer counts stored events and duplicates, and gives a reason for each refusal
- Tracker (`src/tracking/`): waits in memory, sends every 10 seconds and when the page is hidden or closed, sends again
  after a failure, stops on a refusal
- Recorded: `open`, `play`, `pause`, `seek`, `heartbeat`, `favorite`, `like`, `dislike`, `not_interested`, `search`
- "Your data": number of recorded actions for each item, and the searches, with their own deletion
  (`GET` and `DELETE /me/history/searches`)

## Decisions

Approved with the plan: the extra type `open`, and storing search text.

Made while building:

- **Wrong clocks are corrected.** A batch carries the time it was sent, read from the same clock as its events. Without
  this, everything from a device with a wrong date would be refused as too old or in the future.
- **A heartbeat is the interval watched**, such as `[10, 11.4]`, closed at each pause or jump. FEAT-017 can then count
  unique seconds exactly.
- **Ratings are not events**: the specification does not list them. They are read from `feedback`.
- **Waiting events are never saved on the device**, as they can contain search text. A computer that stops while
  offline loses them.
- **The visit (`session_id`) is a random id for each tab**, unrelated to the login session.

## Security review (by hand)

| Risk | Answer |
| --- | --- |
| Recording without consent | Checked on the server; the account row is locked until the events are stored |
| Events in someone else's name | The account comes from the session; a `user_id` in an event is refused |
| Replacing someone's event by reusing its id | Never updated, only ignored; tested |
| Filling the database | 50 events a batch, 60 batches a minute, short values |
| False events to push an item up | Possible for a logged-in account within those limits; to watch on the data health page (FEAT-043) |
| Search text in logs | None found after a real search |
| Events of one person sent for the next one on the same browser | Emptied when the account changes; tested |

**Remaining:** if two tabs are open, events waiting in the other tab can arrive up to 10 seconds after a deletion.

## Tests

10 backend tests, 14 frontend tests, 1 Playwright journey (lost connection, closed tab, withdrawal). By hand in Chrome:
12 seconds played, a jump and double speed gave exactly the expected rows.

**Commit message:** `feat(events): record learner events with consent (FEAT-015)`
