# FEAT-017: Watched time, completion and PDF page views

**Status:** Review · **Sprint:** 3 · **Points:** 5 · **Branch:** `feature/FEAT-017-watched-time`
**Specification section:** "Events to collect" (heartbeat, complete, PDF view); table `progress`
(`watched_intervals`, `completion`)

## User story

As the team, we want to know how much of an item a learner really watched or read, so that skipping to the end does not
count as interest.

## Acceptance criteria

- [x] Skipping to the end gives a low completion
- [x] Watching a part twice does not raise it
- [x] Duplicate, late or out-of-order batches give the same result
- [x] `complete` is recorded exactly once
- [x] A PDF page counts after 5 seconds, not before
- [x] Without consent, none of this is stored
- [x] All checks pass

## Result

- Migration 0012: `watched_intervals`, `duration_s` and `completion` in `progress`; event types `complete` and `pdf_view`
- `services/watched.py`: adds each new heartbeat to the watched intervals, in the same transaction as the events
- `usePageRead`: a page visible for 5 seconds sends `pdf_view`. Time in a hidden tab does not count
- "Your data" shows "Watched 64%" and "Read 3 pages"; both deletions remove them

## Decisions

Approved with the plan: "Finished" on cards still means that the position passed 95%, and the video length comes from
the player.

Made while building:

- **PostgreSQL merges the intervals** (`nummultirange`). The sum happens in the database under a row lock, so batches
  arriving together cannot overwrite each other.
- **`progress.duration_s` was added**, as the completion means nothing without the length it was measured against.
- **The server makes the `complete` event**; a browser that sends one is refused. A unique index allows one for each
  learner and video.
- **A page read twice gives two events**, but "Read 3 pages" counts different pages.

## Limits

- A modified browser can claim time it did not watch, as with any player. To watch on the data health page (FEAT-043).
- Videos watched before this change have no completion: there was nothing to compute it from.
- A very long page counts as read after 5 seconds, even if only its top was seen.

## Tests

14 backend tests (24 orders of the same batches, 8 batches at the same time on two videos), 6 frontend tests and 1
Playwright journey. Four deliberate faults: three were caught, and the fourth (an event id reused with another interval)
led to a new test. A real session in Chrome showed that the first moment was lost when play was pressed before the length
was known: fixed, with a test.

**Commit message:** `feat(progress): measure watched time, completion and pages read (FEAT-017)`
