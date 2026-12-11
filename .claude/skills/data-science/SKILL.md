---
name: data-science
description: Project conventions for recommendation algorithms, training, evaluation metrics, bandits and experiments. Use when implementing or changing an algorithm, dataset, metric, offline evaluation or A/B analysis.
---

# Data science conventions

## Algorithms

- Implement the `Recommender` or `BanditPolicy` interface and register the class. Nothing else should need to change.
- `params_model` declares each default, range and help text, taken from the specification.
- Reproduce the course's worked example as a unit test, and link to its chapter. If a value differs, report it; never adjust the test to fit.
- Return fewer items rather than invented scores: a missing score is not zero.

## No leakage

- Split chronologically (70/15/15). Fit everything on train only, including vocabularies, popularity counts, normalization and idf.
- Tune on validation. Open the test set once.
- All compared configurations share the same split and data cutoff.

## Reproducible

- Pass seeds explicitly through `np.random.default_rng(seed)`. Break ties by content id.
- Store parameters, data cutoff and library versions with every model run.

## Evaluation

- Relevant means completed, favorited or rated 4 or more.
- Always compare with Popularity and Random, with bootstrap intervals over learners.
- Report coverage, fill rate and fallback rate beside NDCG. Never hide a poor result.
- Label simulated data wherever its results appear.
- Exclude preview and lab-mode traffic from metrics.

## Cost

Use sparse matrices. Record training time, memory and p95 latency. Target: 10,000 learners, 5,000 items, 1 million events.
