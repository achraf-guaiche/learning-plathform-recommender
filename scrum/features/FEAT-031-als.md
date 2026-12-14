# FEAT-031: Explicit and implicit ALS

**Status:** Review · **Sprint:** 5 · **Points:** 5 · **Branch:** `feature/FEAT-031-als`
**Specification section:** "Matrix factorization"; course chapter 5

## User story

As a learner who rarely rates, I want suggestions that fit me because of what I open, watch and read.

## Acceptance criteria

- [x] Explicit and implicit ALS, with the options and defaults of the specification
- [x] The values of chapter 5 pass as tests: 5/6 for the explicit example, confidence 1 + α × strength, and the factors of
  the course's implicit program on its example. The training cost never rises
- [x] Both pass the tests shared by every algorithm
- [x] The default, 32, 64 and 128 factors are compared on the validation part of MovieLens, then the best once on the test
  part; both are measured on the demo data
- [x] Lists stay under 300 ms (p95) with 10,000 learners and 5,000 contents, one request at a time
- [x] All checks pass

## Result

- `recommenders/algorithms/factorization.py`: both algorithms. SGD and explicit ALS share one training loop; truncated SVD
  and implicit ALS share what concerns scores that are not ratings
- `recommenders/algorithms/co_occurrence.py`: `signs_of_use`, shared with implicit ALS
- `app/movielens.py`: their values in "Settings compared"; `reports/movielens.md` regenerated. The results of the other
  algorithms did not change

### Quality on MovieLens

Split by person, about 580 people, NDCG@10 and gain over Popularity. Details in `reports/movielens.md`.

| Algorithm | Validation | Gain | Test | Gain |
| --- | --- | --- | --- | --- |
| Popularity | 0.075 | | 0.055 | |
| Implicit ALS, 32 factors, α 1 (best) | 0.094 | **+0.020 [0.009, 0.032]** | 0.070 | **+0.015 [0.003, 0.026]** |
| Implicit ALS, 2 factors, α 10 (default) | 0.073 | −0.002 [−0.012, 0.008] | 0.054 | −0.001 [−0.010, 0.008] |
| Explicit ALS, 64 factors (best) | 0.019 | **−0.056 [−0.067, −0.045]** | 0.015 | **−0.040 [−0.049, −0.030]** |
| Explicit ALS, 3 factors (default) | 0.001 | **−0.074 [−0.086, −0.063]** | 0.000 | **−0.055 [−0.065, −0.045]** |

- **Implicit ALS beats Popularity, but not with its default settings.** 10 factors, and 32 factors with α 1, were added to
  the planned values after a first look at validation. The test part was opened once, for the best one.
- **Its best score is close to co-occurrence (0.070) and below truncated SVD with 10 factors (0.078).** No interval compares
  them directly.
- **Explicit ALS ranks as badly as SGD,** for the same reason: a movie with a single rating of 5 comes first.
- MovieLens has one rating per person and movie, so every strength is 1 there: counting repeated use was not tested.

### On the demo data: nothing conclusive

| NDCG@10, gain over Popularity | Validation (61 learners) | Test (58 learners) |
| --- | --- | --- |
| Implicit ALS | +0.006 [−0.068, 0.081] | −0.020 [−0.082, 0.047] |
| Explicit ALS | +0.022 [−0.051, 0.092] | −0.011 [−0.084, 0.060] |

The learners are simulated. Popularity completes 31% to 53% of the lists of implicit ALS, 57% to 69% of explicit ALS.

### Speed: 10,000 learners, 5,000 contents, 607,000 ratings, 1 million events

| Measure | Explicit ALS | Implicit ALS | SGD, the same day |
| --- | --- | --- | --- |
| Complete request (p95), one at a time | 89 ms | 90 ms | 91 ms |
| Complete request (p95), 8 at once | 633 ms | 674 ms | 571 ms |
| Training, with the loading of the data | 37 s | 46 s | 55 s |
| Memory of the training | 505 MB | 505 MB | 505 MB |

The computer was slower than for FEAT-030, where SGD took 30 ms, and 208 ms with 8 at once (it was on battery). With 8
requests at once, all three were above 300 ms this time.

## Decisions

- **Strength is the number of days of use.** The specification says "interaction strength" without defining it. Counting
  events would favor PDFs, which make one event for each page.
- **What counts as use** is the same as for co-occurrence. Something used and then rejected teaches nothing, and is not
  suggested again.
- **Implicit ALS predicts no rating,** because its numbers are not ratings.
- **Explicit ALS keeps ratings aside and stops early** like SGD, with at most 20 epochs. The specification gives no number of
  epochs for it.
- **Regularization cannot be 0:** a learner with fewer ratings than factors would have many equally good solutions.

**Commit message:** `feat(recommenders): add explicit and implicit ALS (FEAT-031)`
