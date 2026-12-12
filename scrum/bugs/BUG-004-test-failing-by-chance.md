# BUG-004: A database test fails by chance

**Status:** Review · **Severity:** Minor · **Found in:** FEAT-002 (found during FEAT-013) · **Branch:** `fix/BUG-004-random-test`

## Steps to reproduce

1. Run the backend tests many times.

**Expected:** `test_new_user_gets_the_defaults` always passes.
**Actual:** it fails about once in 160 runs: `assert 'ada' not in '<User aeff35ae-a374-4ffc-ada4-1ada034378a6 learner>'`

## Cause

The test checks that a printed user does not show the email `ada@example.com` by looking for `ada`. The printed user
contains a random id in hexadecimal, and `a` and `d` are hexadecimal digits: the id itself can contain `ada`
(0.6% of 300,000 random ids). The application is correct.

## Fix

The check moved to a test of its own, `test_a_printed_user_shows_no_email_or_hash`. It looks for the whole email and
the password hash, which an id cannot contain. No application code changed.

## Regression test

The test uses the id of the failed run, which contains `ada`. With that id the old check fails every time and the new
one passes. The new one still fails when the email is printed on purpose.

**Commit message:** `fix(tests): stop a user test failing by chance (BUG-004)`
