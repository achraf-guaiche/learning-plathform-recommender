# Sprint 4: First recommendations

**Dates:** 2027-01-22 to 2027-02-04 (two weeks); it can start earlier, as sprint 3 is finished
**Goal:** learners see recommendations with a reason, and the team can measure whether an algorithm beats Popularity.

| Order | ID | Item | Points | Depends on |
| --- | --- | --- | --- | --- |
| 1 | FEAT-022 | Ten baseline and popularity algorithms | 5 | FEAT-020, FEAT-021 |
| 2 | FEAT-023 | Recommendation and similar APIs, logs, shared options, fallback | 8 | FEAT-022 |
| 3 | FEAT-024 | "Recommended for you" and "Similar content" with reasons | 3 | FEAT-023 |
| 4 | FEAT-025 | Offline evaluation: chronological split, metrics, bootstrap intervals | 8 | FEAT-022 |
| 5 | FEAT-026 | Tag multi-hot, TF-IDF, recency, Rocchio, block combination, video signals | 8 | FEAT-020, FEAT-025 |
| 6 | FEAT-014 | Admin management of users and roles (postponed from sprint 2) | 3 | FEAT-004 |
| 7 | FEAT-019 | MovieLens import (postponed from sprint 3) | 3 | FEAT-025 |

**Total:** 38 points, against velocities of 31, 36 and 33. The sprint started with 32. The team then added FEAT-014 and
FEAT-019, the last open items of earlier epics. If time is short, they go back to sprint 5: nothing else in this sprint
depends on them.

FEAT-025 comes before FEAT-026, so that each new algorithm is measured as soon as it exists.

## Decisions to make in the plans

| Question | Item | Proposal |
| --- | --- | --- |
| Which of the ten is "Popularity", used as fallback and for comparison? | FEAT-022 | Unique learners: one very active person cannot push an item up |
| How does an algorithm become live? Publishing is planned in sprint 8 (FEAT-038) | FEAT-023 | Move only the route `POST /admin/configs/{id}/publish` here, for admins, with its audit entry. The screen and rollback stay in FEAT-038 |
| What does a learner without consent see? | FEAT-023 | Popular items, the same for everyone, with nothing taken from their activity |
| "Similar content" before content-based algorithms exist | FEAT-023 | Shared tags, replaced by the algorithms of FEAT-026 |
| What does "same or next" level mean for a learner without a level? | FEAT-023 | No filter until they have finished an item |
| Does "Your data" list items that were only suggested? | FEAT-024 | No, they were not opened; but deleting the history deletes these events too, and the consent text must mention them |
| Do simulated learners count in the results? | FEAT-025 | Yes, shown separately: there are few real learners. The result says so |

## Risks

| Risk | Plan |
| --- | --- |
| Good results only because the simulator follows topics | Say it beside every result. MovieLens (FEAT-019) gives a second opinion |
| 24 items: a list of 10 covers almost half of the catalog | Compare with Random and Popularity on the same data; show the size of the catalog |
| The evaluation sees the future | Chronological split; everything fitted on the training part only; deliberate leaks as tests |
| Topics, titles and tags have no history (FEAT-020) | State it as a limit of the results of FEAT-026 |
| Reading a model at each request makes the page slow | Keep the live model in memory and measure p95 against the 300 ms target |
| A live model is missing or damaged | The fallback answers, and the log says which source did |
| Smoothed click rate needs `impression` and `click` events, which do not exist yet | FEAT-022 adds the two types, and gives no score to an item never shown; FEAT-024 sends them |

## Review

All 7 items are done: 38 points. The two items added during the sprint did not delay the others.

What the product does now:

- Learners see "Recommended for you" and "Similar content", each with a reason. Without consent, they get popular items
  and nothing is recorded.
- The team has 16 algorithms: 1 random, 9 of popularity and 6 based on content. An admin publishes a trained one.
- Any configuration can be measured on past data against Popularity and Random, with intervals, and on MovieLens.
- Admins find accounts and change roles on the website.
- One command runs 11 checks: 555 backend tests (98% coverage), 118 frontend tests and 23 browser tests.

**The goal is reached: the team can measure whether an algorithm beats Popularity. Today, none does so everywhere.**

| Data | Better than Popularity on both parts |
| --- | --- |
| Demo: 24 items, simulated learners | `segment_blend`, thanks to the topics that the simulator makes them follow |
| MovieLens: real people | None. The Bayesian average is the closest |

Specification phase 3 is complete, and phase 4 too ("the same settings give the same results"). In phase 5, the TF-IDF
examples of the course are reproduced, and lists already use MMR (FEAT-023). Embeddings remain (FEAT-027).

How the risks turned out:

| Risk | Outcome |
| --- | --- |
| Good results only because the simulator follows topics | **It happened.** MovieLens shows no such advantage |
| A list of 10 covers almost half of 24 items | Still true: Popularity is hard to tell from Random on the demo data |
| The evaluation sees the future | Deliberate leaks stop it, tested |
| Topics, titles and tags have no history | Stated in the limits |
| Reading a model at each request makes the page slow | Kept in memory: 45 to 97 ms (p95) at the target size, one request at a time |
| A live model is missing or damaged | The fallback answers, and the log says so |
| Smoothed click rate needs new events | Sent since FEAT-024. MovieLens has none, so it cannot judge this algorithm |

**Known limits**

- With 8 requests at once at the target size, lists take 493 to 646 ms (p95), above the 300 ms target. The load test
  (FEAT-050) must settle this.
- On MovieLens, a split by date leaves 15 and 9 known people: too few to compare algorithms that follow tastes.

Changes to the plan:

| Change | Reason | Recorded in |
| --- | --- | --- |
| FEAT-014 and FEAT-019 added | Last open items of earlier epics | This file |
| The publish route moved here from sprint 8 | Without it, no algorithm could be live | FEAT-023 |
| One calculation thread in the backend image | The threads waited for each other: 61 ms instead of 25 ms for a list | FEAT-026 |

## Retrospective

**What went well**

- Deliberate faults in each item found missing tests before any user could meet a bug.
- Measuring at the target size found two slow parts in FEAT-026 that small data hid.
- MovieLens contradicted the demo results at once: a second source of data was worth 3 points.

**What went badly**

| Problem | Cost | Action |
| --- | --- | --- |
| Only the algorithm was profiled first in FEAT-026, not the whole request | One useless round of measures | Profile a full request first (now in the data-science skill) |
| The new menu link made the header too wide on tablets (FEAT-014) | One failed full check | Look at 768 px too, not only 375 and 1280, when the header or a layout changes |
| A failed full check was first read as passed: the command around it always ended with 0 | Seen in the log before any report | Keep the exit code of `check.sh` when its output goes to a file |
| In FEAT-025, one deliberate fault was reported as caught without being run again | A claim without proof. Run now: it is caught | Report only what was run |
| The plan of FEAT-019 gave the terms of MovieLens from memory, wrongly | A correction in the report | Read terms before planning with them |
| After one failure, the screen tests still meet the limit of 10 registrations an hour | A second failure that hides the first, as in sprint 3 | Make their setup use an existing account, in the first item of sprint 5 |
| A full check now takes more than 8 minutes, the limit set after sprint 2 | Slower feedback | Look for the slowest tests, in the first item of sprint 5 |

**Velocity:** 31, 36, 33, then 38 points. Sprints stay planned at about 34.
