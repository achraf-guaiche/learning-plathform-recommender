# FEAT-002: Database and migrations

**Status:** Review · **Sprint:** 1 · **Points:** 3 · **Branch:** `feature/FEAT-002-database`
**Specification section:** Data model and events

## User story

As a developer, I want a versioned database with test accounts, so that every environment has the same structure.

## Acceptance criteria

- [x] `docker compose up` fully sets up a fresh database
- [x] The migration works up and down
- [x] Seeding twice creates no duplicates
- [x] The database refuses duplicate emails (ignoring case) and unknown roles
- [x] Passwords are stored only as Argon2 hashes

## Result

- `users` table and migration 0001; a `migrate` service runs before the API and the worker
- `python -m app.seed` creates one account per role, and refuses to run in production
- Tests use a separate database, rebuilt from the migrations at each run

Each other table arrives with the feature that uses it.

**Commit message:** `feat(db): add users table, migrations and seed accounts (FEAT-002)`
