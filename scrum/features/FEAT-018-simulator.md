# FEAT-018: Simulated learners

**Status:** Review · **Sprint:** 3 · **Points:** 5 · **Branch:** `feature/FEAT-018-simulator`
**Specification section:** "Demo data" (test learners with distinct interests, results labelled as simulated)

## User story

As a developer, I want learners with realistic activity before the platform has real ones, so that I can build and test
the recommendation algorithms.

## Acceptance criteria

- [x] The same seed and end date give the same data
- [x] Learners clearly prefer their own topics, and a test measures it
- [x] Every simulated account is labelled, and none can log in
- [x] Deleting removes all simulated data and touches no real account
- [x] Running it twice does not double the data
- [x] 300 learners take under a minute (6 seconds)
- [x] All checks pass

## Result

- Migration 0013: `users.is_simulated`. The database refuses such an account with a usable password or another role
- `services/simulator.py` and `python -m app.simulate`; `scripts/simulate.sh` runs it in the running stack
- Each learner has 1 to 3 topics, a level, a frequency of visits and a patience. They search, open, watch (sometimes
  jumping ahead), come back, read and give opinions
- Local data with seed 1: 300 learners, 13,536 events, 1,494 videos watched

| | Favorite topics | Other topics |
| --- | --- | --- |
| Share of the catalog, on average | 25% | 75% |
| Items opened | 47% | 53% |
| Average share watched | 80% | 53% |

## Decisions

Approved with the plan: only published items are used, and creation is refused in production.

Made while building:

- **Running it again replaces** all simulated learners, in one transaction: a failure leaves the previous ones.
- **A random stream for each learner**, so that adding learners does not change the first ones.
- **Few visits** (0.7 a week for the median learner). With the first settings the median learner opened 15 of the 24
  items, which left little to recommend; now it is 7.
- **numpy was added**: the project's conventions ask for `np.random.default_rng`, and the algorithms need it next.
- **PDF readers stop at page 2**, because the database does not know the number of pages.

## Limits

- The behavior was invented, not measured. Good results on it show that an algorithm works, not that people would like it.
- An algorithm based on topics has an advantage here, because topics drive the simulated choices.
- Simulated activity can be older than the publication date of an item, as the demo catalog is recent.
- Videos without a duration are left out.

## Tests

20 backend tests. One replays simulated viewing through the code of FEAT-017 and finds the same intervals, completion
and `complete` events; another checks each event with the rules of the API. In the local database: two runs gave
identical rows, and real accounts, their activity and the catalog did not change.

**Commit message:** `feat(data): add simulated learners (FEAT-018)`
