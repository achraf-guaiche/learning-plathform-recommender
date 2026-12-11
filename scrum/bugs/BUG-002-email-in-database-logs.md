# BUG-002: PostgreSQL logs the email of a refused duplicate registration

**Status:** Review · **Severity:** Major (personal data in logs) · **Found in:** FEAT-003 · **Fixed in:** FEAT-007

## Steps to reproduce

1. Register with an email that already has an account.
2. Read `docker compose logs postgres`.

**Expected:** no email in the logs.
**Actual:** `DETAIL:  Key (lower(email::text))=(…@…) already exists.`

## Cause

The application hides parameters in its own errors, but PostgreSQL logs every error with its DETAIL line and
statement. A unique-constraint violation's DETAIL contains the duplicate value.

## Fix

PostgreSQL runs with `log_error_verbosity=terse` and `log_min_error_statement=panic`: errors keep their message
and constraint name, without the value or the statement. Fixed within FEAT-007, because that item sends these logs
to Loki and requires them to hold no email.

## Regression test

Checked live: after a duplicate registration, PostgreSQL's log and Loki hold no line with an email address.
FEAT-007's acceptance check repeats this. No automated test yet: it needs log collection in the check stack.

**Commit message:** part of FEAT-007's commit.
