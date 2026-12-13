# FEAT-024: Recommendations on screen

**Status:** Review · **Sprint:** 4 · **Points:** 3 · **Branch:** `feature/FEAT-024-recommendations-on-screen`
**Specification section:** "Recommended for you" and "Similar content"; events `impression` and `click`

## User story

As a learner, I want to see what is suggested to me and why, so that I can choose what to open next.

## Acceptance criteria

- [x] The home page shows the list, with a short reason on each card
- [x] An item page shows similar content, or nothing if there is none
- [x] Loading, empty and error states are clear, and an error never blocks the rest of the page
- [x] With consent, a card that was really visible is recorded once per list, and so is opening it
- [x] What the learner then watches is linked to the suggestion that led there
- [x] It works at 375, 768 and 1280 px, in light and dark themes, and with the keyboard
- [x] All checks pass

## Result

- `content/Suggestions.tsx`: both lists. `tracking/useSeen.ts`: at least half of a card, during one second, in a visible tab
- `tracking/tracker.ts` remembers which list led to a content, and adds it to every event there. Another visit without a
  suggestion ends the link
- "Your data" says how many lists are saved, and "Delete all history" is offered even when nothing was opened.
  `GET /me/history` has a new field for this: `suggestion_lists`
- The consent text mentions the suggestions seen and opened

## Decisions

Approved with the plan: what "visible" means; "Your data" does not list items that were only suggested; learners who
already agreed are not asked again.

Made while building:

- **A list stays for 5 minutes**, because each answer is a new list in the logs. An opinion or a finished video renews it
  at the next page, never under the learner's finger.
- **Only learners see "Recommended for you".** Staff see "Similar content", without any log.
- **"New in the catalog" stays** under the suggestions: new items have no popularity yet.
- **Being shown is not an action:** it is not counted in "recorded actions".

## Limits

- A suggestion opened in a new tab is not linked to what is watched there. With the middle button, the click is not
  recorded either.
- An item can be in "Recommended for you" and in "New in the catalog" at the same time.

## Tests

1 backend test, 13 component tests, and a browser journey from a suggestion seen to the click and the opening, which
also checks on the server that nothing is lost when the page is left at once. Ten deliberate faults: two were first
missed (half of the card, hidden tab), so tests were added; all are now caught.

**Commit message:** `feat(recommendations): show suggestions and similar content (FEAT-024)`
