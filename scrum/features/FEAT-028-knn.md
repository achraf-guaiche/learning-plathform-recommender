# FEAT-028: User-KNN and Item-KNN

**Status:** Review · **Sprint:** 5 · **Points:** 5 · **Branch:** `feature/FEAT-028-knn`
**Specification section:** "Neighborhood collaborative filtering"; course chapter 4

## User story

As a learner, I want suggestions based on the ratings of people with similar tastes, so that I find contents I would not
have searched for.

## Acceptance criteria

- [x] User-KNN (Pearson or cosine) and Item-KNN (adjusted cosine), with k 3, shrinkage 2, minimum support 2, and only
  positive similarities
- [x] The values of chapter 4 pass as tests
- [x] Both pass the tests shared by every algorithm
- [x] k 3, 5, 10 and 20 are compared on the validation part of MovieLens; the test part only for the best one
- [x] Lists stay under 300 ms (p95) with 10,000 learners and 5,000 contents, one request at a time; training time and
  memory are reported
- [x] All checks pass

## Result

- `recommenders/algorithms/neighbors.py`: both algorithms. The settings form and the API did not change
- `app/movielens.py`: a section "Settings compared". A later algorithm only adds its values to `SETTINGS`
- Every prediction is also compared with the program of the course, rewritten in the tests, on made-up ratings

### Quality on MovieLens: as weak as Random

Split by person, about 580 people, NDCG@10. Details in `reports/movielens.md`.

| Algorithm | Validation | Test |
| --- | --- | --- |
| Popularity | 0.075 | 0.055 |
| Item-KNN, k 3 (best) | 0.007 | 0.004 |
| User-KNN, Pearson, k 3 | 0.002 | 0.001 |
| Random | 0.002 | 0.001 |

**More neighbors do not help:** k 5, 10 and 20 are equal or worse.

**Why:** the prediction is an average, and an average of one rating counts as much as one of twenty. About 80% of the
contents suggested by User-KNN, and half of those of Item-KNN, rest on a single neighbor: rarely seen movies that one
similar person loved. The shrinkage of the course does not change this, as its section 5 says: with one neighbor, the
weight cancels out.

An experiment on the validation part only, not kept in the code: requiring at least 60 neighbors who rated the content
(k 20) gives 0.064 for User-KNN and 0.054 for Item-KNN. That is close to Popularity, but not above it. This setting is
not in the specification.

### On the demo data: nearly always Popularity

590 ratings by 234 simulated learners, about 2.5 each. User-KNN finds about one content per learner, and Popularity
completes 100% of its lists (98% for Item-KNN).

| NDCG@10, gain over Popularity | Validation (61 learners) | Test (58 learners) |
| --- | --- | --- |
| User-KNN | −0.001 [−0.043, 0.038] | +0.005 [−0.027, 0.039] |
| Item-KNN | **−0.053 [−0.102, −0.012]** | −0.023 [−0.069, 0.020] |

### Speed: 10,000 learners, 5,000 contents, 1 million events, 607,000 ratings

| Measure | User-KNN | Item-KNN |
| --- | --- | --- |
| Complete request (p95), one at a time | 53 ms | 52 ms |
| Complete request (p95), 8 at once | 438 ms | 314 ms |
| Training | 19 s, 501 MB | 29 s, 500 MB |
| Saved model | 2 MB | 26 MB |

With 8 requests at once, lists are above 300 ms on this computer, as for the content-based algorithms (FEAT-026).

## Decisions

- **No neighbor, no score.** The course gives the average of the learner, the same for every such content. Here the
  content is left out, and Popularity completes the list.
- **Ranked before the limit of 5.** The predicted rating is limited to 1 to 5; the order is not, or many would be equal.
- **Only ratings count.** Likes and finished videos are not turned into ratings: that would invent them. FEAT-029 uses
  these other signals.
- **User-KNN compares when a list is asked; Item-KNN in advance.** All the similar contents are kept, not only k: the k
  nearest must be chosen among what each learner rated.
- **Reasons tell the truth.** User-KNN speaks of "learners", never of one person, and says "Well rated" only if these
  neighbors rated the content above their own average. Item-KNN names a content that the learner rated, and says "which
  you liked" only from 4.

**Commit message:** `feat(recommenders): add User-KNN and Item-KNN (FEAT-028)`
