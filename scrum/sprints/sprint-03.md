# Sprint 3: Data and first training

**Dates:** 2027-01-08 to 2027-01-21 (two weeks); it can start earlier, as sprint 2 is finished
**Goal:** the platform records what learners do, with their consent, and can train a first recommender.

| Order | ID | Item | Points | Depends on |
| --- | --- | --- | --- | --- |
| 1 | FEAT-016 | Consent; view and delete history; delete account | 5 | FEAT-011, FEAT-013 |
| 2 | FEAT-015 | Event batch API and browser tracker | 8 | FEAT-016 |
| 3 | FEAT-017 | Unique watched intervals, completion, PDF page views | 5 | FEAT-015, FEAT-012 |
| 4 | FEAT-018 | Simulator of test learners, labelled as simulated | 5 | FEAT-015, FEAT-017 |
| 5 | FEAT-020 | Recommender interface, registry, dataset loader, configuration tables | 5 | FEAT-015 |
| 6 | FEAT-021 | Training jobs, model runs, nightly retraining | 5 | FEAT-020 |

**Total:** 33 points, against velocities of 31 and 36. If time is short, FEAT-021 moves to sprint 4: nothing else in
this sprint depends on it.

FEAT-016 comes before FEAT-015, against their numbers: nothing may be tracked before consent exists. It first covers
progress and feedback; FEAT-015 then adds events to the same history and deletion.

Before starting: create the GitHub repository, so that FEAT-006 can close.

## Decisions to make in the plans

| Question | Item | Proposal |
| --- | --- | --- |
| May feedback train recommendations without consent? | FEAT-016 | No: without consent, it is only shown to the learner |
| What happens to events when consent is withdrawn? | FEAT-016 | Collection stops at once; deleting the history stays a separate choice |
| Does deleting an account also delete its audit entries? | FEAT-016 | No: they hold ids only, and the log must stay complete |
| Where do model files go? | FEAT-021 | The existing private storage, in a bucket of their own |

## Risks

| Risk | Plan |
| --- | --- |
| Data already used by a trained model after a learner deletes it | The next nightly training leaves it out; say so on the page |
| Events sent twice, late, or with a wrong clock | Unique client id in the database; server limits on the accepted time; tested in FEAT-015 |
| Skipping to the end counted as watching | Only unique watched intervals count (specification); tested in FEAT-017 |
| Simulated learners mistaken for real ones | A mark on the account, carried to every result (FEAT-018) |
| 1 million events make queries slow | Choose the indexes in FEAT-015 and measure them on simulated data in FEAT-018 |
| Training uses data from after the cutoff | The loader takes a cutoff and refuses later events; tested in FEAT-020 |
| Loading a model file can run code, if it uses Python's pickle | Use a data-only format (FEAT-021) |

## Review

To be completed at the end of the sprint.

## Retrospective

To be completed at the end of the sprint.
