# Sprint 2: Content

**Dates:** 2026-12-25 to 2027-01-07 (two weeks)
**Goal:** a learner finds a video or PDF, watches or reads it, comes back to it where they stopped, and rates it.
**Result:** goal met. Finished on 2026-12-12, before the planned dates.

| ID | Item | Points | Result |
| --- | --- | --- | --- |
| SETUP-002 | Git hook refusing commits on `main` | 1 | Done |
| FEAT-008 | Catalog API: contents, tags, categories, search | 5 | Done |
| FEAT-009 | Admin content: create, edit, hide, delete, uploads | 8 | Done |
| FEAT-057 | Demo catalog | 3 | Done, with generated content |
| FEAT-010 | Catalog and item pages | 5 | Done |
| FEAT-011 | Video player with resume, signed links, progress | 8 | Done |
| FEAT-012 | PDF viewer | 3 | Done |
| FEAT-013 | Feedback: rating, favorite, like, dislike, not interested | 3 | Done |

**Velocity:** 36 of 36 points. **Bugs:** 2 found, 2 fixed (BUG-003, BUG-004).
**Still open from sprint 1:** FEAT-006, which needs a GitHub repository.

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

What the product does now:

- Learners search and filter the catalog, whatever the accents or case, and open an item.
- Videos play in the browser and resume where the learner stopped; PDFs are read on the page.
- Learners rate items, mark favorites, like, dislike, or say they are not interested. Each sees only their own.
- Admins and developers add, edit, publish and hide contents, with files up to 500 MB (video) or 50 MB (PDF).
- Files stay in private storage: links last 10 minutes and need a session.
- A demo catalog of 24 items installs with one command.
- One command runs 11 checks: 234 backend tests (97% coverage), 77 frontend tests and 20 browser tests, with lint,
  types, the demo script and both production images.

Specification phase 2 ("a learner resumes a video") is complete.

How the risks turned out:

| Risk | Outcome |
| --- | --- |
| Browsers cannot reach the storage | The API streams the files. 60 paused viewers did not slow the rest |
| Seeking needs byte ranges | Works, tested with a real MP4 and a 107 MB file |
| No category field in the specification | Added in FEAT-008 |
| Uploads accept files from admins | Size, first bytes and server-made names are checked; scripts in PDFs never run |

Changes to the plan:

| Change | Reason | Recorded in |
| --- | --- | --- |
| Demo content generated, not downloaded | No licence to check, and it works offline | FEAT-057 |
| Progress saved without consent, position only | Resuming is the service itself; watched time waits for consent | FEAT-011 |
| PDF.js instead of the browser's viewer | Same everywhere, no scripts, knows the current page | FEAT-012 |
| Favorites shown on cards | Small addition, named before "go" | FEAT-013 |

## Retrospective

**What went well**

- All items finished, and each one was named in full before "go", including the additions.
- Breaking the code on purpose showed that the important tests really catch faults (FEAT-011, BUG-004).
- Checks in a real browser showed what unit tests could not: filters snapping back (found and fixed), and playback
  continuing after a link expires (confirmed by hand).
- Both bugs got their own file and plan, as agreed after sprint 1.

**What went badly**

| Problem | Cost | Action |
| --- | --- | --- |
| CI still has not run on GitHub | FEAT-006 open for two sprints; failures that only appear there are unknown | Create the repository before FEAT-016 |
| A plan said the specification had no progress table; it has one | Corrected in the report | Search the specification for the table and the route before writing a plan |
| Browser tests are close to the limit of 10 registrations an hour | One failed run in FEAT-012 | New tests use the existing accounts; only registration tests create one |
| A test failed by chance (BUG-004) | One wasted full run | Never search for a short text in something random |
| A full check still takes about 5 minutes | Slower feedback | Single steps while working; look again if it passes 8 minutes |

**Velocity:** 31, then 36 points. Sprints stay planned at about 34.
