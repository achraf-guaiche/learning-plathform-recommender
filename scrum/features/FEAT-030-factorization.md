# FEAT-030: Biases, truncated SVD, SGD factorization

**Status:** Review · **Sprint:** 5 · **Points:** 8 · **Branch:** `feature/FEAT-030-factorization`
**Specification section:** "Matrix factorization"; course chapter 5

## User story

As a learner, I want suggestions that fit my tastes even when nobody rated exactly the same contents as me.

## Acceptance criteria

- [x] Biases only, truncated SVD and SGD factorization, with the options and defaults of the specification
- [x] The values of chapter 5 pass as tests
- [x] The three pass the tests shared by every algorithm
- [x] 3, 32, 64 and 128 factors are compared on the validation part of MovieLens, then the best once on the test part;
  the three are measured on the demo data
- [x] The same seed gives the same model
- [x] Lists stay under 300 ms (p95) with 10,000 learners and 5,000 contents, one request at a time
- [x] Added by the product owner: the README describes the current version of the project
- [x] All checks pass

## Result

- `recommenders/algorithms/factorization.py`: the three algorithms
- `recommenders/base.py`: `CannotLearn`, for settings that do not work. Its message appears in the list of trainings
- `app/movielens.py`: their values in "Settings compared"
- `README.md`: rewritten

### Quality on MovieLens: truncated SVD ranks best, SGD ranks badly

Split by person, about 580 people, NDCG@10 and gain over Popularity. Details in `reports/movielens.md`.

| Algorithm | Validation | Gain | Test | Gain |
| --- | --- | --- | --- | --- |
| Popularity | 0.075 | | 0.055 | |
| Truncated SVD, k 10 (best) | 0.112 | **+0.037 [0.026, 0.049]** | 0.078 | **+0.024 [0.014, 0.034]** |
| Truncated SVD, k 3 (default) | 0.084 | +0.009 [0.000, 0.019] | 0.066 | **+0.012 [0.003, 0.022]** |
| SGD, 32 factors (best) | 0.021 | **−0.054 [−0.065, −0.044]** | 0.015 | **−0.040 [−0.049, −0.030]** |
| SGD, 3 factors (default) | 0.012 | **−0.063 [−0.075, −0.052]** | 0.008 | **−0.046 [−0.056, −0.037]** |
| Biases only | 0.000 | **−0.074 [−0.086, −0.063]** | 0.000 | **−0.054 [−0.064, −0.045]** |

- **Why SVD wins:** it reads a missing rating as 0. As a rating, that is false; as "did this person rate it", it is true,
  and the test asks what people will rate next. k 10 was added to the values of the specification after seeing that 32
  was better than 128.
- **Why SGD and the biases lose:** they only learn how well a content is rated, not how many people rated it. A movie
  with one rating of 5 comes first. With the penalty of the course, a bias does not depend on the number of ratings. This
  is the weakness seen with KNN (FEAT-028). The course says it too: a good prediction is not a good ranking.
- **The seed matters little:** with seeds 42, 1 and 2, SGD gives 0.012 on validation.
- **MAE and RMSE are not measured yet** (FEAT-059). They are what SGD tries to improve.

### On the demo data: nothing conclusive

| NDCG@10, gain over Popularity | Validation (61 learners) | Test (58 learners) |
| --- | --- | --- |
| Truncated SVD | −0.015 [−0.066, 0.037] | +0.052 [−0.002, 0.113] |
| Biases only | −0.007 [−0.103, 0.093] | +0.022 [−0.046, 0.093] |
| SGD | −0.029 [−0.083, 0.028] | −0.014 [−0.066, 0.038] |

The learners are simulated, and Popularity completes 57% to 71% of these lists.

### Speed: 10,000 learners, 5,000 contents, 607,000 ratings

| Measure | Biases | SVD, k 3 | SGD, 3 factors |
| --- | --- | --- | --- |
| Complete request (p95), one at a time | 73 ms | 33 ms | 30 ms |
| Complete request (p95), 8 at once | 518 ms | 219 ms | 208 ms |
| Training, with the loading of the data | 51 s | 41 s | 42 s |
| Memory of the training | 504 MB | 505 MB | 505 MB |

With 8 requests at once, biases are above 300 ms.

## Decisions

- **SGD reads ratings in waves.** Ratings without any learner or content in common are read together. The result is
  exactly the one of the course's loop, one rating at a time, and a test proves it.
- **SGD keeps 10% of its own ratings aside** to know when to stop (`validation_share`), as the course does. They are drawn
  at random: ratings have no date in a dataset. They are never ratings of the evaluation.
- **With the default patience of 8, SGD can stop too early.** On made-up ratings with 3 real factors, it stops at an error
  of 0.68, and reaches 0.33 with a rate of 0.05. The defaults stay as specified.
- **Truncated SVD predicts no rating,** because its numbers are not ratings.
- **No rating, no score,** for a learner or a content. Popularity answers.
- **Reasons do not name the factors:** nothing says what each one means. "Matches the pattern of your ratings" appears
  when the match counts more than how well the content is rated.

**Commit message:** `feat(recommenders): add matrix factorization and update the README (FEAT-030)`
