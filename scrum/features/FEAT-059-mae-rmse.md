# FEAT-059: MAE and RMSE

**Status:** Review · **Sprint:** 6 · **Points:** 2 · **Branch:** `feature/FEAT-059-mae-rmse`
**Specification section:** "Offline evaluation" (MAE, RMSE: how close are predicted ratings?)

## User story

As a developer, I want to know how close the predicted ratings are to the ones learners gave, so that I can judge the
algorithms that predict ratings on what they try to do, not only on their lists.

## Acceptance criteria

- [x] Values calculated by hand pass as tests
- [x] Only the algorithms that predict a rating get MAE, RMSE and the share predicted; a rating that cannot be predicted
  is left out, never counted as a guess
- [x] Each evaluation stores them for all, real and simulated learners, with 95% intervals
- [x] The MovieLens report shows them for the 6 algorithms that predict ratings, beside the Bayesian average
- [x] All checks pass: 740 backend tests (99% coverage), 118 frontend, 23 browser

## Result

- `recommenders/metrics.py`: `mae`, `mean_squared`, `rmse`, and `root` for the interval of RMSE
- `services/evaluation.py`: the ratings given during the part, and their errors for each learner. Stored with no list
  length, like the costs
- `app/movielens.py`: a table "Predicted ratings" under each part; `reports/movielens.md` regenerated

### On MovieLens, split by person: what predicts ratings best ranks worst

About 15,000 ratings by 610 people in each part. Lower is better; difference with the Bayesian average in bold when its
interval excludes 0.

| Algorithm | MAE, validation | Difference | MAE, test | Difference | RMSE, test | NDCG@10, test |
| --- | --- | --- | --- | --- | --- | --- |
| SGD factorization | 0.719 | **−0.077** | 0.737 | **−0.074** | 0.968 | 0.008 |
| Biases only | 0.724 | **−0.072** | 0.741 | **−0.070** | 0.973 | 0.000 |
| Explicit ALS | 0.744 | **−0.051** | 0.769 | **−0.042** | 1.014 | 0.000 |
| Item-KNN | 0.777 | −0.016 | 0.793 | −0.018 | 1.059 | 0.004 |
| User-KNN | 0.786 | −0.008 | 0.800 | −0.010 | 1.064 | 0.001 |
| Bayesian average | 0.796 | | 0.811 | | 1.025 | 0.055 |

- **SGD, the biases and explicit ALS predict ratings better than the Bayesian average,** on both parts. They are what
  their training improves.
- **The same algorithms are close to Random in the lists** (sprint 5): a good average error does not make a good top 10.
  The course says so too; this is now measured.
- User-KNN and Item-KNN have a lower MAE but a higher RMSE than the Bayesian average: fewer small errors, more large ones.
- They predict 91% to 97% of the ratings: the others are of movies or people they do not know.
- **Split by date:** only 3% to 9% of the ratings can be predicted (106 and 96 people, mostly new). The intervals are wide;
  these numbers only give a hint.

## Decisions

Approved with the plan:

- **Each learner counts the same,** as in the other metrics: errors are averaged for each learner, then over learners.
  RMSE is the root of the average of each learner's mean squared error, so its interval is the root of that interval.
- **The share predicted** is shown beside them: an algorithm that predicts only easy ratings would look better.
- **Compared with the Bayesian average,** the simplest prediction of a rating. Popularity predicts none. The difference
  is measured on the learners for whom both predicted something.

Made while building:

- **The ratings are those given during the part,** whatever their value, by every learner who gave consent, not only by
  those who have something to find in the lists.
- **An algorithm that predicted nothing gets no row,** rather than a share of 0% on every evaluation.
- **No gain over Popularity** is stored for them: it predicts no rating.

## Tests

- Metrics calculated by hand, and the root of an interval
- An evaluation with made-up predictions: a rating that cannot be predicted, two groups, an algorithm that predicts none
- Ratings before the part are not counted (`test_what_there_is_to_find`)
- The MovieLens report: the 6 algorithms, sorted, and the sign of the difference
- 12 deliberate faults: MAE without absolute value, RMSE without its root (in two places), a missing prediction
  counted, ratings before the part, the share always 1, rows for an algorithm that predicts none, the mean squared error
  stored as RMSE, groups ignored, the report sorted the wrong way, the difference with the wrong sign, and the first
  rating kept instead of the last. 11 are caught. The last changes nothing: there is one rating per learner and content.

**Commit message:** `feat(evaluation): add MAE and RMSE for predicted ratings (FEAT-059)`
