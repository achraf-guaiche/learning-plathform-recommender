# Sprint 5: Learning from similar people

**Dates:** 2027-02-05 to 2027-02-18 (two weeks); it can start earlier, as sprint 4 is finished
**Goal:** algorithms learn from what similar people liked, and the team knows whether they beat Popularity on real people.

| Order | ID | Item | Points | Depends on |
| --- | --- | --- | --- | --- |
| 1 | FEAT-058 | MovieLens: a second split, by person | 2 | FEAT-019 |
| 2 | FEAT-028 | User-KNN and Item-KNN | 5 | FEAT-058 |
| 3 | FEAT-029 | Co-occurrence, binary cosine, Jaccard, Lift | 3 | FEAT-028 |
| 4 | FEAT-030 | Biases, truncated SVD, SGD factorization | 8 | FEAT-058 |
| 5 | FEAT-031 | Explicit and implicit ALS (from sprint 6) | 5 | FEAT-030 |
| 6 | FEAT-027 | Multilingual embeddings | 5 | FEAT-026 |
| 7 | FEAT-032 | Pointwise BCE, pairwise logistic and hinge (from sprint 6) | 5 | FEAT-030 |

**Total:** 33 points, against velocities of 31, 36, 33 and 38. The four items planned before total 21, so FEAT-031 and
FEAT-032 move up. If time is short, FEAT-032 goes back to sprint 6 first, then FEAT-027: nothing here depends on them.

FEAT-058 comes first: without known people, these algorithms cannot be compared. It also takes the two actions of the
sprint 4 retrospective about the checks: the setup of the screen tests, and the slowest tests.

## Decisions to make in the plans

| Question | Item | Proposal |
| --- | --- | --- |
| A split by person lets algorithms learn from later ratings of other people. How to say it? | FEAT-058 | A separate part of the report, with this warning. The split by date stays the rule on the platform |
| Few learners rate. What does a KNN use for the others? | FEAT-028 | Decide after reading chapter 4 of the course and the specification; never invent a rating |
| The default sizes are tiny (k 3, 2 or 3 factors) and come from the course's examples | FEAT-028, 030, 031 | Keep them as defaults, as specified. Also measure the larger values that the specification suggests for tests |
| MMR is part of FEAT-027 in the backlog, but lists use it since FEAT-023 | FEAT-027 | Only measure its effect |
| What runs the embedding model? PyTorch would add gigabytes to the image | FEAT-027 | Compare a lighter runtime first. Calculate in the trainer only, never in a request |

## Risks

| Risk | Plan |
| --- | --- |
| A value of the course cannot be reproduced | Report it, as in FEAT-026; never adjust the test |
| A similarity of all people with each other does not fit in memory at the target size | Sparse matrices, in blocks; measure memory at 10,000 learners |
| Training loops in Python are too slow with 1 million events | Measure at the target size before finishing the item |
| A result depends on chance | Explicit seeds; the same seed must give the same model |
| Many algorithms compared: one wins by luck | Intervals, two parts, and MovieLens beside the demo data |
| The computer has little free memory (2 GB with other projects running) | Stop other projects before a full check or a measure at the target size |

## Review

To be completed at the end of the sprint.

## Retrospective

To be completed at the end of the sprint.
