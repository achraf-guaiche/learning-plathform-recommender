# BUG-003: Catalog check constraints have doubled names

**Status:** Review · **Severity:** Minor · **Found in:** FEAT-008 (found during FEAT-009) · **Branch:** `fix/BUG-003-constraint-names`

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

## Fix

Migration `0007_constraint_names` renames the 6 constraints; its downgrade restores the old names. `0005` is
merged and stays unchanged. The backend skill now says to name constraints without the table prefix.

## Regression test

`test_constraint_names_match_the_models` builds the schema from the models in a scratch PostgreSQL schema and
compares every constraint name with the migrated database, for all tables, not only this one. Without the fix it
failed on exactly the 6 doubled names. The catalog tests now match the full quoted name, `constraint "…"`.
Migrations go down and up; the development database was migrated and checked. All 10 checks pass.

**Commit message:** `fix(catalog): rename doubled check constraint names (BUG-003)`
