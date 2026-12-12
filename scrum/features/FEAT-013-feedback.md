# FEAT-013: Feedback

**Status:** Review · **Sprint:** 2 · **Points:** 3 · **Branch:** `feature/FEAT-013-feedback`
**Specification section:** Learner requirement 5; table `feedback`; `PUT /contents/{id}/feedback`

## User story

As a learner, I want to rate an item, mark it as a favorite, like or dislike it, or say I'm not interested, so that
the platform knows what suits me.

## Acceptance criteria

- [x] Each choice can be made, changed and removed, and is still there after a reload
- [x] Like and dislike replace each other; ratings outside 1 to 5 are refused, by the API and by the database
- [x] One learner never sees another's feedback
- [x] Hidden items and drafts refuse feedback
- [x] Everything works with the keyboard and screen readers
- [x] All checks pass

## Result

- `PUT /contents/{id}/feedback` changes only the fields sent; null removes a rating, a like or a dislike. Details and
  lists include the caller's own feedback
- Item page: 1 to 5 stars with "Remove rating", and Favorite, Like, Dislike, Not interested. Chosen ones have a check
  mark, not only a color
- Choices show at once, are saved one after the other, and are undone with a message if saving fails
- Cards mark favorites with a heart and the word (beyond the backlog item, announced in the plan)

## Decisions

- **`like` holds three values** (true, false, null), so an item can't be both liked and disliked.
- **Other choices are independent:** an item can be a favorite and "not interested".
- **Only the current state is kept.** The history of changes comes with the events (FEAT-015).
- Saved without tracking consent, as the learner gives it on purpose and sees it again. Whether it may train
  recommendations without consent is to be decided with FEAT-016.

## Tests

- 17 backend tests, 4 frontend tests, 1 Playwright journey (keyboard only, quick changes with the arrow keys, axe,
  reload, card, second account)
- Screens checked by eye at 375 and 1280 px, dark and light
- `test_constraint_names_match_the_models` took `ck_feedback_rating` for a doubled name ("feedba*ck_*"): it now looks
  for `_ck_`

## Found along the way

BUG-004: an older test fails by chance, about once in 160 runs.

**Commit message:** `feat(feedback): add ratings, favorites and reactions (FEAT-013)`
