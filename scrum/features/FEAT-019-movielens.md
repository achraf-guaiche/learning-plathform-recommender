# FEAT-019: MovieLens import

**Status:** Review · **Sprint:** 4 · **Points:** 3 · **Branch:** `feature/FEAT-019-movielens`
**Specification section:** phase 3, "MovieLens import"

## User story

As a developer, I want to measure the algorithms on ratings from real people, so that I do not rely on simulated
learners only.

## Acceptance criteria

- [x] The small MovieLens dataset is read: 100,836 ratings, 610 people, 9,742 movies
- [x] Every algorithm is measured with the split, lists and metrics of the platform, against Popularity and Random
- [x] The results are in a report, even if poor, with the dataset's name and limits
- [x] The same file and seed give the same report
- [x] Damaged or missing files give a clear message
- [x] All checks pass

## Result

- `scripts/movielens.sh` downloads the dataset, then writes `reports/movielens.md` in about 20 s
- `recommenders/movielens.py` reads the archive; `app/movielens.py` makes the report
- `services/evaluation.py`: `prepare` is cut in two, so that `pose` accepts data from anywhere. On the development
  data, all 1,156 quality results are identical before and after

### What it says

- **No algorithm beats Popularity on both parts.** The Bayesian average is the closest: +0.034 [−0.001, 0.067], then
  +0.022 [−0.013, 0.056].
- **Content-based algorithms do not do better than Popularity here.** On the demo data, they seemed to.
- **`segment_blend` equals Popularity**, as there are no topics. Its advantage on the demo data comes from the topics,
  which the simulator makes learners follow.
- **Recent popularity is much worse** (sliding window, time decay, trending): the parts measured last years.

### The main limit

Most people rate everything in one sitting. With a split by date, only 15 of 106 people (validation) and 9 of 95 (test)
were known before. **This report cannot rank algorithms that follow each person's tastes.**

## Decisions

Approved with the plan: movies stay out of the platform; the dataset stays out of git; genres are tags, and a rating
counts as opening the movie.

Made while building:

- **A movie exists from the year after its release, or from its first rating.** Otherwise, lists would contain movies
  that are not out yet.
- **The first genre is the category**, so that the limit of 4 items per category applies as on the platform.
- **What was rated before is hidden**, even when it was disliked: it has been seen.
- **The free tags of MovieLens are not read.** Only titles and genres describe a movie.
- **The download runs in the container.** The certificate of the server could not be checked on the host, whose list of
  authorities is incomplete. The check was not turned off.

Correction to the plan: the terms do allow sharing the dataset again, under the same conditions. It stays out of git
because it is data, not code.
