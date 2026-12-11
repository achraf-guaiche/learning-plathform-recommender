# BUG-001: Worker stays unhealthy after the computer sleeps

**Status:** Review · **Severity:** Minor · **Found in:** FEAT-001 · **Branch:** `fix/BUG-001-worker-health`

## Steps to reproduce

1. Start the stack, then suspend the computer for more than 2 minutes.
2. Resume, and wait one minute.

**Expected:** the worker is healthy.
**Actual:** it stays unhealthy until restarted, although it still runs jobs.

## Cause

The worker's Redis record expired during the sleep. At its next heartbeat, RQ only writes the time, so
the record comes back without its host name and state. The health check looks for the host name, so it
fails until the worker restarts.

## Fix

`ResilientWorker` restores the whole record when its host name is missing, then sends the normal heartbeat.

## Regression test

`backend/tests/test_worker.py`: deletes the record, or leaves it as RQ does after an expiry, then checks that
the next heartbeat restores it and that the health check passes.

**Commit message:** `fix(worker): restore the worker record after it expires (BUG-001)`
