---
name: data-science
description: Project conventions for recommendation algorithms, training, evaluation metrics, bandits and experiments. Use when implementing or changing an algorithm, dataset, metric, offline evaluation or A/B analysis.
---

# Data science conventions

## Algorithms

- A new algorithm is one class with `@register` in `backend/app/recommenders/algorithms/`. Nothing else changes: the API
  lists it, and `test_recommenders.py` runs every registered algorithm through the same contract.
- `get_state` returns plain numpy arrays, never Python objects: a saved model must not be able to run code.
- Never rename an algorithm or a setting: saved configurations refer to them, and the database refuses to change one.
- `params_model` declares each default, range and help text, taken from the specification.
- Values to compare beside the defaults go in `SETTINGS` of `app/movielens.py`: chosen on validation, then one test.
- Reproduce the course's worked example as a unit test, and link to its chapter. If a value differs, report it; never adjust the test to fit.
- An algorithm only scores. What is hidden, finished or refused, variety, levels and the fallback belong to
  `recommenders/options.py` and `services/recommendations.py`, for all algorithms.
- `recommend` and `explain` run in a request, `explain` once per item: prepare everything in `fit`, and do not convert a
  list to an array in them.
- Never turn a whole text or catalog matrix dense in a request. `features.compact` removes the columns that compare
  nothing. Time a full request under the target size: the algorithm alone hides the cost of `explain` (FEAT-026).
- Return fewer items rather than invented scores: a missing score is not zero.
- The meaning of a text comes from `recommenders/encoder.py`, in trainings and evaluations only. Change its model only
  with a new fingerprint. Tests replace it (`WordEncoder` in `conftest.py`) and download nothing.

## Events

- `events` holds actions (`schemas/events.py` gives the value of each type). Ratings are not events: read `feedback`.
- `progress.completion` is the share of unique seconds watched, filled only with consent (`services/watched.py`). Never use
  the number of heartbeats, the last position or `progress.finished`, which a skip to the end also sets.
- The server makes one `complete` event per learner and video, at 90%. PDFs have `pdf_view` (page read), no completion.
- `open` means an item was opened from anywhere; `click` is kept for suggestions (FEAT-024).

## No leakage

- Read data only through `recommenders/dataset.py`: it applies the consent and the cutoff. Do not query `progress`,
  `feedback` or `events` from an algorithm. `progress.completion` is today's value: use `Dataset.completion`.
- Split chronologically (70/15/15). Fit everything on train only, including vocabularies, popularity counts, normalization and idf.
- Tune on validation. Open the test set once.
- All compared configurations share the same split and data cutoff.

## Reproducible

- Pass seeds explicitly through `np.random.default_rng(seed)`. Break ties by content id.
- `services/training.py` stores parameters, data cutoff, library versions and a data summary with every model run. The
  same cutoff and data must give the same file: do not put the time or an unseeded number in a model.

## Evaluation

- Relevant means completed, favorited or rated 4 or more.
- "Popularity" is the algorithm `unique_learners`, also used as fallback.
- Always compare with Popularity and Random, with bootstrap intervals over learners.
- Use `services/evaluation.py`. It measures the lists of `recommenders/listing.py`, the same code as the website:
  never make lists another way. New formulas go in `recommenders/metrics.py`, with a test calculated by hand.
- Report coverage, fill rate and fallback rate beside NDCG. Never hide a poor result.
- Label simulated data wherever its results appear: `users.is_simulated`. It shows that an algorithm works, never how
  good it is for real people, because `services/simulator.py` decides what learners like.
- Simulated events can be older than `contents.published_at`, which is real: do not filter them by that date.
- MovieLens (`scripts/movielens.sh`, `reports/movielens.md`) is the check on real people. Run it again after adding or
  changing an algorithm. Compare algorithms that follow tastes in its split by person:
  the split by date leaves few known people.
- Exclude preview and lab-mode traffic from metrics.

## Cost

Use sparse matrices. Record training time, memory and p95 latency. Target: 10,000 learners, 5,000 items, 1 million events.
Measure with `scripts/load-test.sh`, over HTTP (add the algorithm to `ALGORITHMS` in `app/loadtest.py`), on mains power.
