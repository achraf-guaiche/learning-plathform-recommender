# FEAT-006: Automatic checks

**Status:** Done · **Sprint:** 1 · **Points:** 3 · **Branch:** `feature/FEAT-006-ci`
**Specification section:** Delivery (GitHub Actions, pytest, Playwright); Quality

## User story

As a developer, I want every change checked automatically, so that a broken change is noticed before it is merged.

## Acceptance criteria

- [x] `scripts/check.sh` passes locally
- [x] A planted error fails the right check: backend lint, types and test; frontend lint and types; outdated API types
- [x] The browser tests pass three times in a row (13 tests, 3 fresh stacks)
- [x] The workflow is green on GitHub: first seen on FEAT-017 and FEAT-018

## Result

- `scripts/check.sh`: 10 checks in a separate stack, about 5 minutes
- `.github/workflows/ci.yml`: runs it on every push and pull request, read-only permissions
- `e2e/`: Playwright tests for registration, topics, roles and password reset, plus every screen at 3 widths and
  2 themes with axe
- Biome lints and formats the frontend; `scripts/generate-api-types.sh --check` detects outdated types

Design: [decision 004](../decisions/004-checks.md).

**Commit message:** `ci: add check script, browser tests and github workflow (FEAT-006)`
