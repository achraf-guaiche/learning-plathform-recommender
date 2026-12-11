# FEAT-003: Authentication API

**Status:** Review · **Sprint:** 1 · **Points:** 8 · **Branch:** `feature/FEAT-003-auth`
**Specification section:** Learner 1; API endpoints; Security

## User story

As a learner, I want an account protected by a password, so that my history and preferences are mine alone.

## Acceptance criteria

- [x] The three test accounts log in and out
- [x] Login and reset never reveal whether an email has an account
- [x] A reset link works once, expires after 30 minutes, and ends every session
- [x] Requests without a valid CSRF token are refused
- [x] Repeated attempts are blocked temporarily
- [x] A security review finds no serious problem

## Result

- Routes under `/api/v1/auth`: `register`, `login`, `logout`, `me`, `password-reset/request`, `password-reset/confirm`
- Migration 0002: `sessions` and `password_reset_tokens`
- Mailpit catches development emails; frontend types are generated from the API

Security review: done by hand on 2026-12-11, because the built-in `security-review` skill needs a git remote.
Accepted limits: a login exactly during a password reset could survive it; registration is limited to 10 per hour
per network, which a whole class behind one address could reach.

Design: [decision 003](../decisions/003-sessions.md). The screens come with FEAT-005.

**Commit message:** `feat(auth): add registration, login, logout and password reset (FEAT-003)`
