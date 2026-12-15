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

All 7 items are done: 33 points, and BUG-006, found on the way. FEAT-031 and FEAT-032 came from sprint 6.

What the product does now:

- The team has 28 algorithms, 12 more than at the start of the sprint: 4 that compare people or contents (User-KNN,
  Item-KNN, co-occurrence, cosine, Jaccard or lift), 5 factorizations (biases, truncated SVD, SGD, explicit and implicit
  ALS), embeddings that read titles and descriptions in several languages, and 2 ranking losses (pointwise and pairwise).
- MovieLens is measured a second way, split by person: about 580 known people instead of 15 and 9. The report also
  compares several settings of each algorithm, chosen on validation and measured once on the test part.
- One command runs every check: 737 backend tests (99% coverage), 118 frontend tests and 23 browser tests, in 532 s.

**The goal is reached: four algorithms beat Popularity on real people, on both parts of the split by person.** None does
with its default settings.

| Algorithm, best setting | Validation (Popularity 0.075) | Test (Popularity 0.055) | Gain on test |
| --- | --- | --- | --- |
| Truncated SVD, k 10 | 0.112 | 0.078 | **+0.024 [0.014, 0.034]** |
| Co-occurrence, 10,000 days | 0.094 | 0.070 | **+0.016 [0.009, 0.021]** |
| Implicit ALS, 32 factors, α 1 | 0.094 | 0.070 | **+0.015 [0.003, 0.026]** |
| Pointwise, 64 factors | 0.081 | 0.069 | **+0.014 [0.004, 0.023]** |
| Pairwise, logistic, 32 factors | 0.082 | 0.065 | +0.010 [−0.001, 0.020] |
| Cosine (same learners) | 0.086 | 0.056 | +0.002 [−0.010, 0.014] |

These comparisons use ratings that other people gave later, so they are easier than reality (FEAT-058). None of these
four reaches the "Good" verdict of the specification: 10% above Popularity and a coverage of 20% (they cover 1% to 5%).

What predicts ratings ranks badly: User-KNN, Item-KNN, SGD, explicit ALS and the biases are close to Random. A movie
rated 5 by a single person comes first. Requiring many neighbors helped, but did not beat Popularity (FEAT-028). MAE and
RMSE, which judge these predictions, are measured in FEAT-059.

On the demo data, no algorithm of this sprint is clearly better or worse than Popularity: 24 contents and about 2.5
ratings per learner decide nothing.

Specification phase 6 is complete. Phase 5 is complete with embeddings. Phase 7 has started: BPR-MF with uniform contrasts
exists, as pairwise with the logistic loss.

How the risks turned out:

| Risk | Outcome |
| --- | --- |
| A value of the course cannot be reproduced | Did not happen: every value used is a test, and gradients are checked |
| Similarities of all people do not fit in memory | Did not happen: at most 505 MB for a training at the target size |
| Training loops in Python are too slow | Did not happen: 19 to 60 s at the target size. SGD reads in waves, with the same result |
| A result depends on chance | Seeds everywhere. On MovieLens, three seeds of pairwise give 0.072 to 0.074 |
| One algorithm wins by luck | Settings chosen on validation, test opened once. Four wins out of 10 settings tested is more than luck |
| Little free memory | **It happened** in FEAT-058: two runs failed, with tests that had nothing wrong |

**Known limits**

- With 8 requests at once at the target size, nearly every algorithm is above 300 ms (p95): 208 to 674 ms. One at a time,
  all are between 30 and 91 ms.
- The same measure varies with the computer: SGD took 30 ms one day, 91 ms another, on battery.
- The default settings come from the examples of the course and are tiny (2 to 8 factors, k 3). With them, no algorithm of
  this sprint beats Popularity on MovieLens.
- The image grew from 604 to 727 MB for the embedding model's runtime. The model itself, 118 MB, is downloaded once.

Changes to the plan:

| Change | Reason | Recorded in |
| --- | --- | --- |
| FEAT-031 and FEAT-032 moved up from sprint 6 | The four items planned first totalled 21 points | This file |
| BUG-006 added | A test failed by chance | `bugs/BUG-006-similar-test.md` |
| Settings compared added to the MovieLens report | Defaults alone could not say whether an algorithm can beat Popularity | FEAT-028 |
| A new algorithm family, "ranking" | Pointwise and pairwise are neither neighbors nor factorizations of ratings | FEAT-032 |

## Retrospective

**What went well**

- The split by person came first, as planned. Without it, none of the results above would mean anything.
- Choosing settings on validation and opening the test part once kept wins honest: SVD went from 0.112 to 0.078.
- Training loops read in waves, proven equal to the course's loop one step at a time: fast enough without approximation.
- A lighter runtime for embeddings: 680 MB of memory instead of 1.7 GB, and no PyTorch in the image.
- Both actions of sprint 4 were done: the screen tests use one account, and take 12 to 24 s per width and theme instead
  of 30 to 45 s.

**What went badly**

| Problem | Cost | Action |
| --- | --- | --- |
| Lists take more than 300 ms with 8 requests at once, for nearly every algorithm | The target of the specification is not met | Move the load test (FEAT-050) to sprint 6, before more algorithms |
| The timing script was written again for each item, then lost twice when the computer restarted | Measures redone, scripts recovered from the history | Keep it in the repository, in FEAT-050 |
| Timings depend on battery and on the day | Two speeds for the same algorithm | Measure on mains power, and time a known algorithm the same day (done since FEAT-031) |
| The defaults never beat Popularity, larger settings do | Someone who trains with the defaults concludes the algorithm is useless | Show the best measured values beside the defaults, in the settings form (FEAT-038) |
| A test lists the library versions exactly, and failed after a new library (FEAT-027) | One failed full check | Search the tests for a list before adding to it |
| Two full checks ran at the same time in the same Compose project (FEAT-031) | One failed run | Check that none is running before starting one |
| A full check still takes about 9 minutes, above the 8 set after sprint 2 | Slower feedback | Measure again in sprint 6, after FEAT-050; the backend tests take 4 of them |

**Velocity:** 31, 36, 33, 38, then 33 points. Sprints stay planned at about 34.
