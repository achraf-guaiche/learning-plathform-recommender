# FEAT-005: Design system and login screens

**Status:** Review · **Sprint:** 1 · **Points:** 5 · **Branch:** `feature/FEAT-005-design-system`
**Specification section:** Learner 1 and 2; Interface target

## User story

As a learner, I want clear screens to register, log in and choose my topics, so that I can start learning.

## Acceptance criteria

- [x] A new learner registers, chooses topics and reaches the home page
- [x] Each role logs in and out, and sees only its own navigation
- [x] The password reset works from the email link to logging in again
- [x] Every screen works with the keyboard, at phone, tablet and desktop widths, in light and dark
- [x] Errors appear next to their field, and typed text is kept

## Result

- Design tokens, Atkinson Hyperlegible Next (a typeface made for legibility, hosted with the application), shared components
- Screens: login, registration, password reset, topics, home; system status (developers, admins); activity log (admins)
- API: `GET /topics`, `PUT /auth/me/interests`; migration 0004 remembers who has seen the topics
- Checked in Chrome: the full journey, then 13 screens at 3 widths in 2 themes with the axe accessibility tool

The browser checks become permanent with FEAT-006. The topic list is fixed until FEAT-008.

**Commit message:** `feat(ui): add design system, login screens and topic selection (FEAT-005)`
