# FEAT-023: Recommendation API

**Status:** Review · **Sprint:** 4 · **Points:** 8 · **Branch:** `feature/FEAT-023-recommendation-api`
**Specification section:** `GET /recommendations`, `GET /contents/{id}/similar`; "Options shared by all algorithms"; table
`recommendation_logs`; `POST /admin/configs/{id}/publish`

## User story

As a learner, I want a list of contents chosen for me, so that I find what to open next, even when something fails.

## Acceptance criteria

- [x] A learner never gets a hidden, finished or "not interested" item
- [x] Without a working model, the list comes from Popularity, and the log says so
- [x] Publishing another algorithm changes the lists without a restart
- [x] One learner cannot read another's recommendations; deleting the history deletes the logs
- [x] Response time under 300 ms (p95) at the target size, measured below
- [x] All checks pass

## Result

- `recommenders/options.py`: the six shared options and the re-ranking; `services/serving.py`: the published model in
  memory; `services/recommendations.py`: the lists, the fallback and the log
- Migration 0017: `algorithm_configs.options`, one published version at most, table `recommendation_logs`
- Publishing is recorded in the activity log. The published version is trained every night
- Each item comes with its score, its reason and the same card data as the catalog

| Measured with 10,000 learners, 5,000 items, 1 million events | Median | p95 |
| --- | --- | --- |
| Published `segment_blend`, one request at a time | 22 ms | 30 ms |
| The same, 8 learners asking without a pause | 173 ms | 249 ms |
| 50 items asked | 41 ms | 53 ms |
| Similar content | 69 ms | 164 ms |
| Storage switched off after a restart, 8 at a time (before the improvements below) | 193 ms | 285 ms |

The first measurement gave 506 ms with 8 learners: `segment_blend` converted its list of learners again for each item, and
long lists read the whole catalog. Both were corrected.

## Decisions

Approved with the plan: the publish route comes here; learners without consent get popular items of their topics, without
a log; "Similar content" uses shared tags; the level filter starts when an item is finished.

Made while building:

- **Level filter:** nothing more than one level above what was finished, as the specification asks. Easier items are not
  forbidden, but only complete a list that is too short: otherwise, finishing one advanced item could empty the list.
- **Shared options are saved with each version** of a configuration, so a result always means the same options. Changing
  one needs a new version.
- **Popularity is read from the database**, every 10 minutes, so it does not depend on storage or on a training.
- **An item nobody opened** can end the list, the newest first, with "Recently added".
- **While a new model loads, the previous one serves.** After a failure, storage is tried again after 30 seconds.

## Security review (by hand)

| Risk | Answer |
| --- | --- |
| Reading the list of someone else | The learner comes from the session only |
| Publishing without the right | Admins only, checked on the server, and recorded |
| Recording without consent | Checked for each request; withdrawing it applies at once |
| Drafts and hidden items | Checked in the database when the list is made, then again for the cards |

## Limits

- One request every 10 minutes waits for the count of popularity: 1.4 s at the target size.
- PDFs are never "finished", so only "not interested" removes them.
- A "dislike" does not remove an item: only "not interested" does.
- Deleting the history of one item also deletes the logs of the lists that showed it.
- "Your data" does not show these lists, but deletes them. Their screen belongs to FEAT-024.

## Tests

33 tests, and one more for saved versions. Ten deliberate faults: two were first missed, so the tests were completed; all
are now caught.

**Commit message:** `feat(recommendations): add lists, fallback, logs and publishing (FEAT-023)`
