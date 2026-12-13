# FEAT-021: Training jobs

**Status:** Review · **Sprint:** 3 · **Points:** 5 · **Branch:** `feature/FEAT-021-training-jobs`
**Specification section:** "Training runs in the worker"; table `model_runs`; `POST /admin/configs/{id}/train`;
"Retraining: nightly, plus on demand"

## User story

As a developer, I want saved configurations trained in the background and every night, so that recommendations follow
what learners do without slowing the website.

## Acceptance criteria

- [x] Training never blocks the website
- [x] The same configuration, data and cutoff give the same model
- [x] A failed training shows a clear error and leaves the previous model usable
- [x] Asking twice does not start two trainings of the same configuration
- [x] A training interrupted by a restart is marked as failed, not left running for ever
- [x] Nightly training runs once, even with several workers
- [x] All checks pass

## Result

- Migration 0015, table `model_runs`; `POST /admin/configs/{id}/train` and `GET /admin/model-runs`, for developers and
  admins
- `services/training.py`: loads the data, trains, saves the model in the private bucket `models`, reads it back and
  compares its answers with the original
- New service `trainer`, with its own queue. The dashboard, metrics and logs include it
- "Your data" says when deleted data leaves the suggestions

## Decisions

Approved with the plan: nightly training of the latest version of each algorithm that was trained at least once; a
second worker; deleted data leaves the models at the next nightly training.

Made while building:

- **The new queue is the one for trainings.** Emails stay in the queue they had, so none is lost during the update.
- **An interrupted training is recognised by a PostgreSQL lock**, which ends with the process, whatever the reason.
- **The night is a row in the database**, unique for each configuration. If the computer is off at 03:00, the training
  starts when it is on again, with the data up to 03:00.
- **Models older than 30 days are deleted**, except the latest one of a configuration trained every night. Without this,
  a version that is not trained any more would keep deleted data for ever.
- **Database and storage errors show only their type**, as their text can contain addresses or data.

## Security review (by hand)

| Risk | Answer |
| --- | --- |
| A learner or a visitor starts trainings | Role checked on the server, like every admin route |
| Filling the worker with requests | One training at a time for each configuration |
| A model file that runs code | Plain arrays only (FEAT-020) |
| Models read from outside | Private bucket: 403 without credentials, tested on the running stack |
| Deleted data kept in old models | Three models kept, 30 days at most for those not replaced |

## Limits

- One training at a time with one `trainer`. `docker compose up --scale trainer=2` adds another.
- A failed nightly training is not tried again before the next night, but can be started by hand.
- Stopping the containers during a training interrupts it.

## Tests

25 backend tests, some with real connections and a real worker process. On a separate running stack: during a training of
25 seconds an email arrived in 0.5 s and the catalog answered in 11 ms (p95); a killed container was noticed after 4 s
and a killed training process after 90 s; with two trainers, each algorithm was trained once for the night. Four
deliberate faults were all caught.

**Commit message:** `feat(training): train configurations in the background and every night (FEAT-021)`
