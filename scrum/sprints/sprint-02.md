# Sprint 2: Content

**Dates:** 2026-12-25 to 2027-01-07 (two weeks)
**Goal:** a learner finds a video or PDF, watches or reads it, comes back to it where they stopped, and rates it.

| Order | ID | Item | Points | Depends on |
| --- | --- | --- | --- | --- |
| 1 | SETUP-002 | Git hook refusing commits on `main` | 1 | none |
| 2 | FEAT-008 | Catalog API: contents, tags, categories, search | 5 | none |
| 3 | FEAT-009 | Admin content: create, edit, hide, delete, uploads | 8 | FEAT-008 |
| 4 | FEAT-057 | Demo catalog of openly licensed content | 3 | FEAT-009 |
| 5 | FEAT-010 | Catalog and item pages | 5 | FEAT-008 |
| 6 | FEAT-011 | Video player with resume, signed links, progress | 8 | FEAT-009 |
| 7 | FEAT-012 | PDF viewer | 3 | FEAT-009 |
| 8 | FEAT-013 | Feedback: rating, favorite, like, dislike, not interested | 3 | FEAT-010 |

**Total:** 36 points, against a velocity of 31. If time is short, FEAT-057 moves to sprint 3 and the demo uses a
few uploaded files.

Also at the start: create the GitHub repository, so FEAT-006 can close.

## Risks

| Risk | Plan |
| --- | --- |
| Browsers cannot reach the storage service, which is private | Serve files through the frontend's address under `/files/`, with signed links; tried first in FEAT-011 |
| Seeking in a video needs byte-range requests through that path | Tested in FEAT-011 with a real MP4 |
| The specification has no category field, but asks to search by category | FEAT-008 adds it; the topics chosen in FEAT-005 become catalog tags |
| Uploads accept files from admins | Size limit, real file-type check, server-generated names (security skill) |

## Moved out of sprint 2

FEAT-014 (user management) moves to sprint 5: the role command covers the need until then.

## Review

To be completed at the end of the sprint.

## Retrospective

To be completed at the end of the sprint.
