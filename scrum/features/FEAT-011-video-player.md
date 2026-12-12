# FEAT-011: Video player with resume and signed links

**Status:** Review · **Sprint:** 2 · **Points:** 8 · **Branch:** `feature/FEAT-011-video-player`
**Specification section:** Learner requirement 4 (resume from the last position); table `progress`;
`GET /contents/{id}/stream`

## User story

As a learner, I want to watch a video in the browser and come back to it where I stopped, so that I can learn in
several sittings.

## Acceptance criteria

- [x] A video plays, and jumping to the middle works through range requests
- [x] A link refuses access once expired, tampered with, or pointed at another file
- [x] A hidden item cannot be streamed, even with a link made before
- [x] One learner never sees another's progress
- [x] Leaving at 0:14 and coming back offers "Resume at 0:14"
- [x] All checks pass, plus a security review of the file route

## Result

- `GET /contents/{id}/stream` returns a link valid for 10 minutes; `GET /files/{id}` streams the file from private
  storage, whole (200) or in part (206, 416)
- `PUT /contents/{id}/progress` saves the position; details and lists include the caller's own progress
- Player: the browser's own controls; "Resume at…" or "Start over"; saved every 10 seconds, on pause, on leaving
  the page and on closing the tab; past 95% the video is finished; an expired link is replaced without interruption
- Cards: "Stopped at 0:14 of 0:36" or "Finished"

## Decisions

- **The link also needs the session.** A leaked link is not enough to read a file.
- **The signing key is derived from `S3_SECRET_KEY`**, so there is no new secret to configure. Changing that key
  ends the current links, which the player replaces by itself.
- **Finished stays true** when a learner watches again.
- **`progress` follows the specification** (`last_position_s`), except `watched_intervals` and `completion`: they
  describe behavior, need consent, and come with FEAT-016 and FEAT-017.
- File streams are left out of the latency alert and dashboard: they last as long as the download.

## Security review of the file route (by hand)

| Risk | Answer |
| --- | --- |
| Forged or reused link | HMAC over content id, storage key and expiry, compared in constant time |
| Link to a hidden or replaced file | Status and storage key are checked on every request |
| Link in logs | The signature is in the query string, which neither the API nor nginx logs; checked in the logs |
| File treated as a web page | Fixed type, `nosniff`, `default-src 'none'`, same-origin only, never cached |
| Many slow viewers | No database connection is held; 60 paused viewers left the catalog answering in under 40 ms |
| Reading another learner's progress | Every query is limited to the session's user; tested for the three roles |

Not covered: no rate limit on downloads (a logged-in learner can download a file repeatedly).

## Tests

- 34 backend tests. Four faults put in on purpose (connection kept, progress not limited to its owner, expiry
  ignored, signature not tied to the file) were each caught.
- 9 frontend tests and 2 Playwright journeys with a real 20-second clip (`e2e/fixtures/clip.mp4`, generated)
- By hand, on a 107 MB video in Chrome with links of 5 seconds: a jump after expiry continued at the right place

**Commit message:** `feat(player): add video player with resume and signed links (FEAT-011)`
