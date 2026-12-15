---
name: backend
description: Project conventions for the FastAPI backend and RQ worker. Use when adding or changing API routes, Pydantic schemas, SQLAlchemy models, Alembic migrations, background jobs or backend tests.
---

# Backend conventions

## Structure

- `routers/` handle HTTP only; `services/` hold the logic; `models/` and `schemas/` stay separate.
- All routes are under `/api/v1`. Errors share one JSON shape.
- A protected route takes `Auth` from `app/dependencies.py`, which also checks the CSRF token.
- Admin routes go on the router in `routers/admin.py` (developers and admins by default; add `require_admin` to restrict). List each in `ALLOWED_ROLES` in `tests/test_roles.py`.
- Record sensitive actions with `services/audit.py`: ids only, never emails.
- After changing a route or schema, run `scripts/generate-api-types.sh`.
- Paginate every list. Avoid N+1 queries: load relations explicitly (catalog relations are `lazy="raise"`).
- Simulated learners are in `users` too: leave them out (`is_simulated`) of anything about accounts or people.
- The sign-up topics are the catalog's `tags`; `users.interests` holds tag ids. Learners only ever see
  published content: go through `services/catalog.py`, where drafts and hidden items look missing (404).
- Content admin logic is in `services/admin_content.py`: status changes only through publish and hide, which
  write the audit log. A raw-body upload route is `async`; database work inside it runs in the threadpool.
- In a migration, name constraints without the table prefix (`"file"`, not `"ck_contents_file"`): the naming
  convention adds it (BUG-003).
- End the transaction before streaming a response, or each viewer holds a database connection.
- Text search uses `catalog_fold()` (lower case, no accents) with a trigram index; escape `%` and `_`.

## Data

- Every schema change is an Alembic migration that has been tested up and down. Never edit a merged migration. They live in `backend/app/migrations/versions/`, numbered `0001`, `0002`, …
- Store times in UTC, with time zone.
- Put uniqueness in database constraints, not only in code: event ids, feedback per user and item, experiment assignments.

## Recommendations

- `services/serving.py` keeps the published model in memory and never waits long for storage. `services/recommendations.py`
  makes the lists. Both keep state between requests: tests reset it in `conftest.py`.
- `services/cards.py` keeps the card of each content in memory, and reads it again when `contents.updated_at` changed.
  Whatever changes a content must change that date, its tags included.
- The production image runs several API processes: keep nothing in memory that they must share, and report metrics
  through `app/metrics.py`, which adds them up.
- A list is logged only for learners who gave consent (`_tracked`).

## Jobs

- Two workers: `worker` for emails and short jobs (`get_queue`), `trainer` for long ones (`get_training_queue`). Never put
  a long job in the first queue. After changing their code, run `docker compose restart worker trainer`.
- Trainings and evaluations share `services/runs.py`: a row for each run, a lock while its process lives, and
  `maintain()` for interrupted or lost ones.
- A long job holds `training.alive(...)`, a PostgreSQL lock that ends with its process, so that an interrupted one is
  noticed. The trainer looks for lost and nightly trainings in `training.maintain`.
- Route metrics are labelled by template automatically; a job is timed by `ResilientWorker.perform_job`.
- RQ logs job descriptions: pass `description=` when an argument is personal data.
- Jobs can be retried safely, and record status, duration and error in `model_runs` or `evaluation_runs`.

## Tests

- pytest against a real PostgreSQL, because SQLite behaves differently.
- For each route: success, invalid input, not logged in, wrong role.
- A thread with its own connection cannot see the data of a test: do not let one run by accident (BUG-006).
- Coverage is at least 80%. Ruff and mypy pass.
