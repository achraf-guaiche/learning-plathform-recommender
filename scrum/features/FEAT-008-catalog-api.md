# FEAT-008: Catalog API

**Status:** Review · **Sprint:** 2 · **Points:** 5 · **Branch:** `feature/FEAT-008-catalog-api`
**Specification section:** Learner requirement 3; data model (contents, tags, content_tags); `GET /contents`

## User story

As a learner, I want to search the catalog by title, tag, category, level, language and type, so that I find
a video or PDF worth my time.

## Acceptance criteria

- [x] Each filter narrows the results, and filters combine (any value within one filter, all filters together)
- [x] Pages are stable, with a total count (newest first, ties broken by id)
- [x] Draft and hidden items never appear, and return 404 by id like a missing item
- [x] Title search ignores case and accents: "intro" finds "Introduction", "ecoute" finds "Écoute"; `%` and `_` are literal
- [x] Logged-out requests get 401
- [x] Search text appears in no log
- [x] All checks pass

## Result

- Migration `0005_catalog`: `categories`, `tags`, `contents`, `content_tags`; `catalog_fold()` with a trigram index
- `GET /api/v1/contents` (q, tag, category, level, language, type, page, page_size), `GET /api/v1/contents/{id}`,
  `GET /api/v1/categories`; `GET /api/v1/topics` now reads the tags table
- Storage keys are never sent; the transcript only in the details
- `python -m app.seed` adds 11 sample entries when the catalog is empty

**Scope beyond the backlog item, agreed before "go":** the category field (missing from the specification), and
the 12 sign-up topics becoming the catalog's tags, with the same ids, so existing interests stay valid.

## Tests

43 new backend tests: filters alone and combined, search, pagination, invalid values (422), visibility, every
role, database constraints, tag deletion, seed, logs. Migration down and up; models match the migrations.
Checked live against the seeded catalog; the search index is used.

**Commit message:** `feat(catalog): add catalog search API with categories and tags (FEAT-008)`
