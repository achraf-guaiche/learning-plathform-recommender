# FEAT-010: Catalog and item pages

**Status:** Review · **Sprint:** 2 · **Points:** 5 · **Branch:** `feature/FEAT-010-catalog-pages`
**Specification section:** Learner requirement 3 (search the catalog); `GET /contents`, `GET /contents/{id}`

## User story

As a learner, I want to browse, search and filter the catalog and open an item, so that I find something to
learn.

## Acceptance criteria

- [x] Search and every filter (type, level, language, category, topics) narrow the cards and combine
- [x] The search lives in the address: reload, back button and shared links keep it
- [x] An unpublished or unknown item shows "Content not found"; an invalid address offers to clear the filters
- [x] Keyboard use and axe pass at 375, 768 and 1280 px, light and dark
- [x] All checks pass

## Result

- `/catalog`: search by title, filters in a collapsible panel (count of chosen filters), result count announced to
  screen readers, cards (type in words and shape, duration, level, language, category, topics; the whole card is
  clickable), pages of 12, empty, loading and error states
- `/contents/:id`: details, description, topics linking to the filtered catalog, transcript in a disclosure, a
  marked place for the player (FEAT-011) or viewer (FEAT-012); the back link returns to the same search
- Home: the 4 newest items and a link to the catalog, until suggestions exist
- "Catalog" in the navigation for every role
- Labels and formats shared in `src/content/` (moved from the admin pages)

**Differences from the plan:** PDF cards show no page count, as the API has no such field; the home page shows the
newest items (a small addition, in place of the "No courses yet" box).

## Tests

6 new frontend tests (filters in the address, pages, invalid address, card to item and back, missing item, home),
one Playwright journey (accent- and case-insensitive search, filter, reload, item with axe, back, missing item),
3 catalog and item screens in the sweep (with content published by the tests). Checked by eye on the demo catalog.

## Found along the way

With the router applying address changes in a React transition, a checkbox snapped back until the transition
ended. Filters now show their new state at once (`useOptimistic`). Caught by the Playwright test.

**Commit message:** `feat(catalog): add catalog search and content pages (FEAT-010)`
