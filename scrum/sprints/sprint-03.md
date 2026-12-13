# Sprint 3: Data and first training

**Dates:** 2027-01-08 to 2027-01-21 (two weeks); it can start earlier, as sprint 2 is finished
**Goal:** the platform records what learners do, with their consent, and can train a first recommender.
**Result:** goal met. Finished on 2026-12-13, before the planned dates.

| Order | ID | Item | Points | Depends on |
| --- | --- | --- | --- | --- |
| 1 | FEAT-016 | Consent; view and delete history; delete account | 5 | FEAT-011, FEAT-013 |
| 2 | FEAT-015 | Event batch API and browser tracker | 8 | FEAT-016 |
| 3 | FEAT-017 | Unique watched intervals, completion, PDF page views | 5 | FEAT-015, FEAT-012 |
| 4 | FEAT-018 | Simulator of test learners, labelled as simulated | 5 | FEAT-015, FEAT-017 |
| 5 | FEAT-020 | Recommender interface, registry, dataset loader, configuration tables | 5 | FEAT-015 |
| 6 | FEAT-021 | Training jobs, model runs, nightly retraining | 5 | FEAT-020 |

**Velocity:** 33 of 33 points, all items Done. **Bugs:** 1 found, 1 fixed (BUG-005).
**Closed from sprint 1:** FEAT-006, as the checks now run on GitHub.

**Planned total:** 33 points, against velocities of 31 and 36. If time is short, FEAT-021 moves to sprint 4: nothing else in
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

What the product does now:

- A learner chooses whether their activity is used, sees their history, and can delete it or their whole account.
- With consent, the browser records what is opened, watched and read. Retries count once, and a lost connection loses
  nothing that can still be sent.
- Only seconds really watched count: skipping to the end does not complete a video.
- 300 simulated learners can be created with one command, always marked as simulated.
- An algorithm is one class. Its settings are checked, saved as versions that never change, and trained in the
  background, on request or every night.
- One command runs 11 checks: 355 backend tests (98% coverage), 102 frontend tests and 22 browser tests, with lint,
  types, the demo script and both production images. They also run on GitHub.

Specification phase 3 ("duplicate and skipped events are handled correctly") is complete, except the MovieLens import
(FEAT-019), planned for sprint 5.

**Not visible yet:** learners see no recommendation, and only Random exists. Both come in sprint 4.

How the risks turned out:

| Risk | Outcome |
| --- | --- |
| Deleted data stays in trained models | Gone after the next nightly training; old models are deleted within 30 days; "Your data" says so |
| Events sent twice, late or with a wrong clock | Refused or corrected by the server, with a unique id in the database |
| Skipping counted as watching | Only unique watched intervals count |
| Simulated learners mistaken for real ones | Marked on the account, counted in every training record |
| 1 million events make queries slow | 1.17 million events load in 14 s with 281 MB |
| Training uses data from after the cutoff | Five deliberate faults in the loader, all caught |
| Loading a model file can run code | Plain arrays only, no pickle |

Changes to the plan:

| Change | Reason | Recorded in |
| --- | --- | --- |
| FEAT-016 before FEAT-015 | Nothing may be recorded before consent exists | Sprint plan |
| A second worker for trainings | A long training would delay password emails | FEAT-021 |
| Models deleted after 30 days | Unused versions would keep deleted data for ever | FEAT-021 |

## Retrospective

**What went well**

- Every item finished, inside the planned points.
- Deliberate faults found a missing test in FEAT-017, before any user could meet the bug.
- GitHub found BUG-005, which had never failed on this computer: FEAT-006 was worth closing.
- Trying things on a running stack (killing a training, starting two trainers) proved what unit tests could only suggest.

**What went badly**

| Problem | Cost | Action |
| --- | --- | --- |
| The computer ran out of memory during a full check (FEAT-021), and the system closed a Chrome process | Two failed tests and repeated runs | Stop the containers of other projects before a full check. Read the kernel log before blaming a test |
| After one failure, the setup of the screen tests registers again and meets the limit of 10 an hour | A second failure that hides the first | Read the first failure only. If it happens again, make the setup reuse an existing account |
| The first explanation of BUG-005 was wrong | Time lost on the wrong cause | Reproduce a chance failure, slowed down, before explaining it |
| The first simulated data was too dense: the median learner opened 15 of 24 items | Settings redone | A test now checks the density |
| A full check takes 6 to 8 minutes, the limit set after sprint 2 | Slower feedback | Single steps while working; look for the slowest tests if it passes 8 minutes on a free computer |

**Velocity:** 31, 36, then 33 points. Sprints stay planned at about 34.
