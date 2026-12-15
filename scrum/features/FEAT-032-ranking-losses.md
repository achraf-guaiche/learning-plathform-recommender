# FEAT-032: Pointwise and pairwise ranking losses

**Status:** Review · **Sprint:** 5 · **Points:** 5 · **Branch:** `feature/FEAT-032-ranking-losses`
**Specification section:** "Learning to rank"; course chapter 6

## User story

As a learner, I want suggestions learned to come first in my list, not to guess my ratings.

## Acceptance criteria

- [x] Pointwise BCE, and pairwise with a logistic or hinge loss (margin 1), with the options of the specification
- [x] The values of chapter 6 pass as tests, and each gradient matches centered finite differences with a step of 1e-6
- [x] Both pass the tests shared by every algorithm; the same seed gives the same model
- [x] Compared with Popularity, implicit ALS and truncated SVD on MovieLens (settings chosen on validation, the best opened
  once on test) and on the demo data
- [x] Lists stay under 300 ms (p95) at the target size, one request at a time; training time and memory are reported
- [x] All checks pass

## Result

- `recommenders/algorithms/ranking.py`: both algorithms, a new family "ranking"
- `recommenders/algorithms/factorization.py`: `used_and_kept` and `check_finite`, now shared
- `app/movielens.py`: their values in "Settings compared"; `reports/movielens.md` regenerated. The results of the other
  algorithms did not change

### Quality on MovieLens

Split by person, about 580 people, NDCG@10 and gain over Popularity. Details in `reports/movielens.md`.

| Algorithm | Validation | Gain | Test | Gain |
| --- | --- | --- | --- | --- |
| Popularity | 0.075 | | 0.055 | |
| Truncated SVD, k 10 (FEAT-030) | 0.112 | **+0.037** | 0.078 | **+0.024** |
| Implicit ALS, 32 factors, α 1 (FEAT-031) | 0.094 | **+0.020** | 0.070 | **+0.015** |
| Pointwise, 64 factors (best) | 0.081 | +0.006 [−0.005, 0.018] | 0.069 | **+0.014 [0.004, 0.023]** |
| Pairwise, logistic, 32 factors (best) | 0.082 | +0.007 [−0.004, 0.020] | 0.065 | +0.010 [−0.001, 0.020] |
| Pointwise, default (8 factors) | 0.073 | −0.001 [−0.006, 0.003] | 0.053 | −0.002 [−0.006, 0.002] |
| Pairwise, default (8 factors) | 0.074 | −0.000 [−0.004, 0.004] | 0.054 | −0.001 [−0.005, 0.004] |

- **With 8 factors, both rank like Popularity.** The content bias learns how often a content is used; 8 factors add little.
- **The hinge loss is always below the logistic one,** by 0.006 to 0.012.
- **Seeds 1, 2 and 42** give 0.072 to 0.074 for both on validation.
- **They learn the order, but do not beat the earlier ones.** Truncated SVD and implicit ALS read every content not
  used; these two read one drawn at random for each use.

### On the demo data: nothing conclusive

| NDCG@10, gain over Popularity | Validation (61 learners) | Test (58 learners) |
| --- | --- | --- |
| Pointwise | −0.021 [−0.095, 0.049] | +0.027 [−0.033, 0.093] |
| Pairwise, logistic | −0.017 [−0.089, 0.051] | +0.022 [−0.043, 0.094] |
| Pairwise, hinge | −0.006 [−0.086, 0.065] | +0.021 [−0.042, 0.085] |
| Implicit ALS | +0.006 [−0.068, 0.081] | −0.020 [−0.082, 0.047] |
| Truncated SVD | −0.015 [−0.066, 0.037] | +0.052 [−0.002, 0.113] |

The learners are simulated. Popularity completes 31% to 50% of the lists of both.

### Speed

10,000 learners, 5,000 contents, 1 million events, on mains power:

| Measure | Pointwise | Pairwise | Implicit ALS, the same day |
| --- | --- | --- | --- |
| Complete request (p95), one at a time | 46 ms | 52 ms | 43 ms |
| Complete request (p95), 8 at once | 372 ms | 327 ms | 385 ms |
| Training, with the loading of the data | 60 s | 55 s | 44 s |
| Memory of the training | 505 MB | 505 MB | 505 MB |
| Saved model | 3.4 MB | 3.4 MB | 2.6 MB |

With 8 requests at once, all three are above 300 ms.

## Decisions

- **Pairwise with the logistic loss is the course's BPR-MF,** with uniform contrasts: the same score (content bias plus
  factors), the same corrections, the same drawing of uses. FEAT-033 adds its three other samplers and WARP.
- **One model for both losses,** so that only the loss differs. The defaults of BPR-MF (factors 8, λ 0.01, rate 0.05,
  epochs 30, patience 6) are used: the specification gives none for these two.
- **They learn from what was used,** as implicit ALS does: a content used then rejected teaches nothing, and is not
  suggested again. A rejected content can be drawn as a contrast.
- **A contrast is any content not used by the learner,** among those that someone used, all equally likely. Contents kept
  aside are not removed from them: that would use the answer, as the course says.
- **When to stop:** NDCG@10 on 10% of the uses kept aside, for at most 1,000 learners, as in the course. The best epoch is
  kept, never the one before learning.
- **Pointwise reads one contrast for each use** (`contrasts`). With so few uses, it can learn too much: on small data,
  more epochs made it worse.
- **No rating is predicted:** a score is not a rating, nor a probability.
- **Reasons:** "Matches the pattern of what you used" when the factors count most, otherwise "Popular with learners" or
  "Used by other learners".

**Commit message:** `feat(recommenders): add pointwise and pairwise ranking losses (FEAT-032)`
