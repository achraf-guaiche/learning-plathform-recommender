# FEAT-025: Offline evaluation

**Status:** Review · **Sprint:** 4 · **Points:** 8 · **Branch:** `feature/FEAT-025-offline-evaluation`
**Specification section:** "Offline metrics"; tables `evaluation_runs`, `evaluation_results`; `POST /admin/evaluations`,
`GET /admin/evaluations/{id}`

## User story

As a developer, I want to compare configurations on past data, so that only those that beat Popularity reach learners.

## Acceptance criteria

- [x] Data is split by date, 70/15/15 or 60/20/20, and everything is fitted on the training part only
- [x] Results include Precision, Recall and NDCG at K, coverage, fill rate, diversity, novelty, fallback rate, recall for
  new items and new learners, training time, p95 latency and memory
- [x] Every run also measures Popularity and Random, with 95% bootstrap intervals over learners
- [x] The same settings and seed give the same quality results
- [x] The test part opens only once per configuration version
- [x] Developers and admins can start and read a run; learners cannot
- [x] All checks pass

## Result

- `recommenders/metrics.py`: the formulas and the intervals. `services/evaluation.py`: the split, the lists, the results
- `recommenders/listing.py`: how scores become a list, taken out of the live code. Learners and the evaluation now use
  the same code, and a test compares their lists
- `services/runs.py`: what trainings and evaluations share (queue, interruption, errors)
- Migration 0018: `evaluation_runs`, `evaluation_configs`, `evaluation_results`

### First results: 24 items, 300 simulated learners, NDCG@10

| Algorithm | Validation (61 learners) | Gain over Popularity | Test (58 learners) | Gain over Popularity |
| --- | --- | --- | --- | --- |
| Popularity | 0.305 | | 0.291 | |
| Random | 0.254 | −0.050 [−0.129, 0.034] | 0.307 | +0.016 [−0.065, 0.105] |
| Segment blend | 0.384 | **+0.079 [0.043, 0.118]** | 0.348 | **+0.057 [0.021, 0.094]** |
| Weighted events | 0.354 | +0.049 [0.008, 0.087] | 0.299 | +0.008 [−0.020, 0.034] |

Only `segment_blend` beats Popularity on both parts. This was expected: simulated learners follow their topics.
**Popularity is not clearly better than Random here**, because a list of 10 shows almost half of the 24 items.

### Cost: 10,000 learners, 5,000 items, 1 million events

12 algorithms on 7,703 learners: 87 s and 313 MB. Meanwhile the catalog answered in 33 ms (p95).

## Decisions

Approved with the plan: simulated learners count, also apart; what was finished is not suggested; no MAE, RMSE nor
candidate recall yet.

Made while building:

- **The split follows the activity**, not the calendar: 70% of it is before the first date.
- **Only discoveries count:** what a learner already finished, kept or rated well before the part is not an answer.
- **Finished, refused and level are those at the start of the part measured**, as on the website. On the test part, this
  includes the validation period; the algorithms still learn from the training part only.
- **Each result has its gain over Popularity** on the same learners, with an interval. Two separate intervals would
  often overlap even when one algorithm is better for almost everyone.
- **One evaluation at a time**, of up to 20 configurations. A failed one does not use up the test part.
- `data_cutoff` can be given again, to repeat an evaluation on the same data.

## Security review (by hand)

| Risk | Answer |
| --- | --- |
| A learner starts or reads an evaluation | Role checked on the server, like every admin route |
| Personal data in results or logs | Averages only, no id of a learner; no email in the logs of the running stack |
| Someone who withdrew their consent | Left out when the data is read, tested |
| Filling the worker with requests | One evaluation at a time |

## Limits

- Latency is the time to make a list, without reading the database: a live answer takes longer.
- With many configurations, one can look better by chance. Confirm it on the test part, then with an A/B test.
- Saving the same settings as a new version opens the test part again. This is a matter of discipline.
- Only the latest rating is known, and its date is the last change of any opinion about the item.
- A video skipped to its end is finished for the website, not for the evaluation.
- The "real" group can be very small: its averages are then close to the behavior of one person.
- A long evaluation makes the nightly trainings wait.

## Tests

23 tests, among them metrics calculated by hand, two deliberate leaks that stop the evaluation, and later activity that
changes the answers but never the lists. Twelve deliberate faults: one was first missed, so a test was completed; all are
now caught. On a separate running stack, a trainer killed in the middle was reported within 30 s, without any result.

**Commit message:** `feat(evaluation): compare algorithms on past data (FEAT-025)`
