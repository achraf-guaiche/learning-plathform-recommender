# BUG-003: Catalog check constraints have doubled names

**Status:** To do · **Severity:** Minor · **Found in:** FEAT-008 (found during FEAT-009)

## Steps to reproduce

1. `docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c '\d contents'`

**Expected:** `ck_contents_type`, `ck_contents_level`, …
**Actual:** `ck_contents_ck_contents_type`, `ck_contents_ck_contents_level`, … (6 constraints)

## Cause

Migration `0005_catalog` gives the full name to each check constraint, and the naming convention in
`models/base.py` adds the `ck_contents_` prefix again. The constraints work; only their names are wrong, so
error messages and future migrations that refer to them by name would not match the model.

The tests did not catch it: they look for the name as part of the error message, and Alembic's model check does
not compare check constraints.

## Fix (proposed)

Migration that renames the 6 constraints (`ALTER TABLE contents RENAME CONSTRAINT …`), and a test listing the
constraint names from the database and comparing them with the model's. `0005` is merged and stays unchanged.
