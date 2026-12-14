# BUG-006: The similar content test fails by chance

**Status:** To do · **Severity:** Minor · **Found in:** FEAT-026 (while working on FEAT-058) · **Branch:** `fix/BUG-006-similar-test`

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

## Regression test

**Commit message:**
