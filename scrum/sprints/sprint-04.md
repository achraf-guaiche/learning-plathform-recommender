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

To be completed at the end of the sprint.

## Retrospective

To be completed at the end of the sprint.
