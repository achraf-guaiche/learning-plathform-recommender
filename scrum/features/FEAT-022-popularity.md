# FEAT-022: Baseline and popularity algorithms

**Status:** Review · **Sprint:** 4 · **Points:** 5 · **Branch:** `feature/FEAT-022-popularity`
**Specification section:** "Baselines and popularity" (course chapter 2)

## User story

As a developer, I want the simple algorithms of the course, so that the platform can already recommend, and so that every
later algorithm has something to beat.

## Acceptance criteria

- [x] All nine can be configured and trained without any other code change
- [x] The worked examples of the course pass as tests; differences are listed below
- [x] "Recent" is measured from the data cutoff, so the same data gives the same list
- [x] An item without data has no score
- [x] Each suggestion has a clear reason, such as "Popular this month"
- [x] All checks pass

## Result

`algorithms/popularity.py`, beside `Random` in `baselines.py`:

| Algorithm | Score | Options (defaults) |
| --- | --- | --- |
| `event_count` | Number of events of one type | `event_type` open |
| `unique_learners` | Number of learners who showed interest | none |
| `weighted_events` | Opened, completed, kept as favorite | 1, 3, 5 |
| `smoothed_click_rate` | (clicks + m·p0) / (impressions + m) | `m` 200, `p0` 5% |
| `bayesian_average` | Ratings pulled toward the average | `m` 20 |
| `sliding_window` | Opened in the last days | `days` 30 |
| `time_decay` | Opened, halved every h days | `half_life_days` 7 |
| `trending` | (recent + δ) / (previous + δ) | `delta` 5, `days` 7 |
| `segment_blend` | Share of learners with the same topics, mixed with everyone | `group_weight` 0.5 |

Migration 0016 adds the event types `impression` and `click`. Both need a `recommendation_id` and a position from 1.

## Compared with the course

Same values: click rates 8.33%, 6.36% and 4.02%; averages 4.409, 3.920 and 3.636, with the order changing at m ≈ 1.015;
time decay 30 and 40.758, with the order changing at 9.19 days.

| Difference | Reason |
| --- | --- |
| An item without ratings has no score; the course gives it the average | Specification: a missing score is not invented. The fallback fills the list |
| `trending` has a second option, the length of the periods | The specification gives δ only, but the formula needs a length: 7 days is a proposal |

## Decisions

Approved with the plan: "Popularity" is `unique_learners`; segments are the topics chosen at sign-up; the two event types.

Made while building:

- **Interest** means opened, played, completed, read, kept or liked. Being shown or disliked does not count.
- **Segment scores are shares of active learners**, as the course warns that raw counts make a small group negligible.
  With several topics, the groups are averaged.
- **Clicks never exceed impressions**, because an impression can be lost on the way.

## Limits

- `smoothed_click_rate` gives an empty list until FEAT-024 sends its events.
- PDFs have no "completed" event, so `weighted_events` favors videos.
- A learner who signed up after the training gets overall popularity from `segment_blend` until the next night.
- No list leaves out what the learner already finished: this option is shared by all algorithms (FEAT-023).

## Tests

35 tests for these algorithms, besides the contract that all algorithms pass. Eight deliberate faults were all caught. All
ten were trained by the real worker on 300 simulated learners, in less than 1 second each. At the target size (10,000
learners, 5,000 items, 1 million random events), fitting takes at most 0.15 s without loading the data, and a list 1.6 ms
(p95) for the slowest.

**Commit message:** `feat(recommenders): add the nine popularity algorithms (FEAT-022)`
