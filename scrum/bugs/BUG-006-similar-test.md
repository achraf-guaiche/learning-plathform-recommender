# BUG-006: The similar content test fails by chance

**Status:** Review · **Severity:** Minor · **Found in:** FEAT-026 (while working on FEAT-058) · **Branch:** `fix/BUG-006-similar-test`

## Steps to reproduce

1. Run all the backend tests several times.

**Expected:** `test_similar_content_uses_words_tags_and_category` always passes.
**Actual:** it failed once in a complete run on 2026-12-13.

## Cause

The first request of the test starts the calculation of the index in the background. The test then makes its own index.
The background one uses another connection, which cannot see the uncommitted data of a test: it finds 0 contents. When it
finishes last, it replaces the good index, and the page falls back to shared tags.

Checked by forcing this order: the test then always fails. This does not happen in the application, where a single
thread makes the indexes, one after the other, from committed data.

## Fix

In `backend/tests/conftest.py`, the index of the API is never made in the background during tests. A test that needs one
makes it itself. The application does not change. The other cache filled in the background, the published model, reads
only storage, so it does not have this problem.

## Regression test

- `test_similar_content_uses_words_tags_and_category` now waits for the background task and checks that it made nothing.
  Without the fix it always fails, whatever the order.
- `test_the_index_is_made_in_the_background` covers the real background calculation, with its own connection. Until now
  it was only covered by accident, by requests of other tests.

| Background calculation forced to finish last | Before | After |
| --- | --- | --- |
| The test as it was | fails | passes |

With the fix, all the tests of the file passed 30 times in a row.

**Commit message:** `fix(tests): keep the background index out of the tests (BUG-006)`
