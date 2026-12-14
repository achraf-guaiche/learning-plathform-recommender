# FEAT-029: Co-occurrence, binary cosine, Jaccard and Lift

**Status:** Review · **Sprint:** 5 · **Points:** 3 · **Branch:** `feature/FEAT-029-co-occurrence`
**Specification section:** "Neighborhood collaborative filtering"; course chapter 4, section 11

## User story

As a learner who rarely rates, I want suggestions from what people who used the same contents also used.

## Acceptance criteria

- [x] "Co-occurrence" counts the learners that two contents share, in a time window
- [x] "Same learners" corrects this count: binary cosine, Jaccard or Lift
- [x] The values of chapter 4 pass as tests
- [x] Both pass the tests shared by every algorithm
- [x] Time windows and similarities are compared on the validation part of MovieLens, then the best of each once on the
  test part; both are measured on the demo data
- [x] Lists stay under 300 ms (p95) with 10,000 learners and 5,000 contents, one request at a time
- [x] All checks pass

## Result

- `recommenders/algorithms/co_occurrence.py`: both algorithms, `co_occurrence` and `implicit_similarity`
- `app/movielens.py`: their values in "Settings compared"

### Quality on MovieLens: the first algorithm that beats Popularity on both parts

Split by person, about 580 people, NDCG@10 and gain over Popularity. Details in `reports/movielens.md`.

| Algorithm | Validation | Gain | Test | Gain |
| --- | --- | --- | --- | --- |
| Popularity | 0.075 | | 0.055 | |
| Co-occurrence, whole history (best window) | 0.094 | **+0.020 [0.013, 0.026]** | 0.070 | **+0.016 [0.009, 0.021]** |
| Cosine (default and best similarity) | 0.086 | +0.011 [−0.001, 0.026] | 0.056 | +0.002 [−0.010, 0.014] |
| Co-occurrence, 365 days (default) | 0.061 | **−0.014 [−0.024, −0.005]** | 0.051 | −0.004 [−0.012, 0.005] |
| Jaccard | 0.079 | +0.004 [−0.010, 0.019] | not measured | |
| Lift | 0.004 | **−0.071 [−0.083, −0.059]** | not measured | |

- **Longer windows are better**, at every step from 30 days to everything. MovieLens covers 22 years: this says little
  about the right window for a platform of a few months.
- **The cosine suggests more varied movies:** 4.6% of the catalog, against 1.2% (co-occurrence, 365 days).
- **Lift prefers rare pairs.** With 20 learners in common instead of 2, it goes from 0.004 to 0.076 on validation, and
  the cosine from 0.086 to 0.098. Not measured on the test part: it was not among the values planned.
- **This split is easier than reality:** it learns from later ratings of other people. In the split by date, only 15 and
  9 people are known, too few to conclude.

### On the demo data: like Popularity

| NDCG@10, gain over Popularity | Validation (61 learners) | Test (58 learners) |
| --- | --- | --- |
| Co-occurrence | −0.008 [−0.067, 0.042] | −0.005 [−0.050, 0.040] |
| Cosine | −0.014 [−0.082, 0.048] | +0.001 [−0.054, 0.053] |

They fill their lists nearly as often as Popularity does, unlike User-KNN (FEAT-028). The learners are simulated.

### Speed: 10,000 learners, 5,000 contents, 1 million events

| Measure | Co-occurrence | Cosine |
| --- | --- | --- |
| Complete request (p95), one at a time | 85 ms | 89 ms |
| Complete request (p95), 8 at once | 389 ms | 424 ms |
| Training | 21 s, 501 MB | 20 s, 501 MB |
| Saved model | 4 MB | 4 MB |

With 8 requests at once, lists are above 300 ms on this computer, as for the other algorithms.

## Decisions

Approved with the plan: at least 2 learners in common for two contents to be related (setting `min_shared`).

Made while building:

- **The default window is 365 days.** The specification gives none, and longer was better on validation.
- **The window limits what is compared, not what is remembered.** Someone back after a year still gets a list, and what
  they used is never suggested again.
- **What was rejected does not speak:** disliked, refused or rated 1 or 2, as in the content-based algorithms.
- **Compared when a list is asked.** Nearly all pairs of contents share someone: keeping them would take up to 200 MB.

**Commit message:** `feat(recommenders): add co-occurrence, cosine, Jaccard and lift (FEAT-029)`
