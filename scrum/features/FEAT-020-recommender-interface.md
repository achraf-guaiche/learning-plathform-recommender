# FEAT-020: Recommender interface, registry, dataset and configurations

**Status:** Review · **Sprint:** 3 · **Points:** 5 · **Branch:** `feature/FEAT-020-recommender-interface`
**Specification section:** "Common interface"; table `algorithm_configs`; `GET /admin/algorithms`, `POST /admin/configs`

## User story

As a developer, I want to add an algorithm by writing one class, so that the team can try many without changing the
rest of the platform.

## Acceptance criteria

- [x] A new algorithm needs one class and its registration, nothing else
- [x] Learners without consent are never in the dataset
- [x] Nothing after the cutoff date gets in (see the limits for data without history)
- [x] Invalid settings are refused with a clear message
- [x] A saved version cannot be modified
- [x] 1 million events load in a reasonable time and memory, measured below
- [x] All checks pass

## Result

- `backend/app/recommenders/`: `base.py` (interfaces), `registry.py`, `dataset.py`, `artifact.py` (a trained model as a
  file and back), `algorithms/` (found automatically)
- First algorithm: `Random`, seed 42 by default
- Migration 0014, table `algorithm_configs`; `GET /admin/algorithms` and `POST /admin/configs`, for developers and admins

| Measured on simulated data | Local data | Target size |
| --- | --- | --- |
| Learners, items | 300, 24 | 10,000, 5,016 |
| Events in the database | 13,536 | 1,168,140 |
| Time to load | 0.2 s | 14.3 s |
| Peak memory of the process | 100 MB | 281 MB |

## Decisions

Approved with the plan: simulated learners are included outside production and counted; feedback changed after the cutoff
is left out; scipy was added for sparse matrices.

Made while building:

- **Completion is computed again from the heartbeats** before the cutoff. `progress.completion` is today's value.
- **Saved models are numpy arrays, never pickle**, because loading a pickle can run code.
- **Defaults are written in each saved version**, so changing one in the code does not change old versions. A database
  trigger refuses changes and deletions; only the status can change, and the author's id is removed with their account.
- **One contract for all algorithms**: `test_recommenders.py` runs each registered algorithm through the same checks
  (order, ties, unknown learner, empty platform, saving and loading).
- **Staff accounts are left out of the dataset**, as they open items to test the platform.
- **Searches are left out** (personal text, about no item), and heartbeats are summed up as completion.

## Limits

- Topics of learners, and titles and tags of items, have no history: a dataset with an old cutoff uses today's.
- Items that are hidden now are left out, even for a cutoff when they were published.
- The options shared by all algorithms (list length, diversity…) come with FEAT-023.

## Tests

Backend tests for the contract, the registry, saved models, the API and the dataset. Five deliberate faults in the
dataset loader (consent ignored, cutoff included, late feedback, today's completion, switching off counted) were all
caught.

**Commit message:** `feat(recommenders): add interface, registry, dataset and saved configurations (FEAT-020)`
