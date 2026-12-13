# BUG-005: The password reset test fails by chance

**Status:** Review · **Severity:** Minor · **Found in:** FEAT-006 (GitHub run after FEAT-020) · **Branch:** `fix/BUG-005-reset-test`

## Steps to reproduce

1. Run `e2e/tests/learner.spec.ts` on a slow or busy computer.

**Expected:** "a password reset works from the email link to a new login" always passes.
**Actual:** it sometimes fails: "on its way" never appears after "Send reset link".

## Cause

After the click on "Forgot your password?", the login page stays on screen for a moment (about 25 ms on the development
site). Both pages have a field called "Email", so the test could fill in the one of the login page. The new page then
came with an empty field, and the form correctly answered "Enter a valid email address".

The application is correct, and a person cannot type that fast. FEAT-020 did not cause it.

## Fix

- The test waits for the title "Reset your password" before typing. No other test fills in a field that exists on both
  the old and the new page after following a link.
- When a browser test fails, `scripts/check.sh` prints what was on the page. Here, the error message would have been in
  the log.
- The rule is in the `frontend-ui` skill.

## Regression test

The same steps with and without the fix, 40 times each, on the production build:

| Processor slowed | Before | After |
| --- | --- | --- |
| 1×, 4×, 10× | 0 failures | 0 failures |
| 20× | 36 failures | 0 failures |

On the development site, the old steps failed 8 times in 40 and the fixed ones never in 150. The whole test, fixed,
passed 30 times in a row, half of them with a processor slowed 4×.

**Commit message:** `fix(tests): wait for the reset page before typing (BUG-005)`
