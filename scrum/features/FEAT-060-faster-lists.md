# FEAT-060: Faster lists with many learners at once

**Status:** Review · **Sprint:** 6 · **Points:** 5 · **Branch:** `feature/FEAT-060-faster-lists`
**Specification section:** non-functional requirements (recommendation response under 300 ms, p95)

## User story

As a learner, I want my list at once even when many others ask for theirs, so that the home page never feels slow.

## Acceptance criteria

- [x] The cost of a complete list is known, measured at the target size
- [x] The same lists, scores, reasons and cards as before
- [x] p95 under 300 ms with 8 requests at once, for every list measured
- [x] `/metrics` is correct with several API processes
- [x] The load test shows before and after, and says where the target is still missed
- [x] All checks pass

## Where the time went

One list took 26 to 38 ms of processor time in Python, and the API only uses one processor in each process. PostgreSQL
was not the limit. Target size, one request at a time, without HTTP:

| List | Processor time before | After | Queries before | After |
| --- | --- | --- | --- | --- |
| Popularity | 31 ms | 12 ms | 11 | 8 |
| TF-IDF | 38 ms | 25 ms | 11 | 8 (11 when some cards are new) |
| Similar content | 26 ms | 15 ms | 14 | 10 (12 when some cards are new) |

| Cost found | Change |
| --- | --- |
| Category, level, tags and card of each content, read and built again for each list | Kept in memory (`services/cards.py`). One short query says which are published, and when each last changed |
| TF-IDF and the other content-based algorithms calculated the profile again for each of the 10 reasons | Kept from the list to its reasons, separately for each thread |
| "Similar content" multiplied two sparse matrices | One of them is now a dense vector, with the same result |
| Variety compared each content with slow general code | Simpler loop, same result |

**The lists did not change:** 320 learners for each of 5 algorithms, and 320 contents for "Similar content", gave exactly
the same 1,920 answers before and after.

## Result: the target is met with 8 requests at once, not with 32

Slowest list by p95. Before: second run of FEAT-050.

| API processes | 8 at once, before | After | 32 at once, before | After | Memory after |
| --- | --- | --- | --- | --- | --- |
| 1 | 870 ms | **286 ms** | 4,241 ms | 1,699 ms | 608 MB |
| 2 | 579 ms | **251 ms** | 1,802 ms | 933 ms | 966 MB |
| 4 | 438 ms | **219 ms** | 1,242 ms | 751 ms | 1,536 MB |

- With 4 processes and 32 at once, lists take 387 to 751 ms (p95): still above the target. The API makes 66 to 126 lists
  per second then, against 39 to 74 before.
- One run after the changes. The same test varied by up to two times between runs in FEAT-050, so part of the gain can be
  luck; the processor time above does not depend on the other requests.
- What is left for Item-KNN is mostly its own calculation.

## Decisions

- **The production image starts 4 processes** (`WEB_CONCURRENCY`, read by uvicorn). With one, 286 ms leaves no margin. It
  costs about 900 MB more: set it to 1 or 2 on a small server.
- **Not in `.env.example`,** unlike the plan: Compose runs the development API, which restarts at each change and has one
  process. The variable would do nothing there.
- **A change shows at once:** a card is read again when `updated_at` changed, and a hidden content is never shown. So
  whatever changes a content must change `updated_at`, its tags included (now in the backend skill).
- **`/metrics` adds up all the processes,** through files in `/tmp/metrics`. Checked on the production image: 200 requests
  over 4 processes were counted as 200 at each of 20 readings.
- With several processes, each keeps its own cards, model and index: the first lists after a start are slower in each.

## Tests

- `tests/test_cards.py`: an edit and a hidden content show at once, nothing of a learner reaches another, number of queries
- Numbers of two processes added up; requests side by side do not mix learners; exact similarities
- 13 deliberate faults. 10 were caught at first; three tests were added or made stronger for the others

**Commit message:** `perf(recommendations): make lists faster and allow several API processes (FEAT-060)`
