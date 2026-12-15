# FEAT-050: Load test

**Status:** Review · **Sprint:** 6 · **Points:** 3 · **Branch:** `feature/FEAT-050-load-test`
**Specification section:** non-functional requirements (recommendation response under 300 ms, p95)

## User story

As a developer, I want to time lists as the website asks for them, with many learners at once, so that I know whether the
300 ms target is met before adding algorithms that cost more.

## Acceptance criteria

- [x] One command fills 10,000 learners, 5,000 contents and 1 million events, and reproduces the measures
- [x] Popularity, one algorithm of each learning family and "Similar content" are timed at 1, 8 and 32 requests at once
- [x] The report says plainly whether 300 ms is met, with failed requests counted
- [x] 1, 2 and 4 API processes are compared, with their memory
- [x] The main database is never touched: a separate stack, and a database with accounts is refused
- [x] All checks pass

## Result: the target is met one request at a time, not with 8 or 32 at once

Slowest list by p95, in two complete runs (`reports/load-test.md` is the second one). No request failed.

| API processes | 1 at once | 8 at once | 32 at once | Memory |
| --- | --- | --- | --- | --- |
| 1 | 268 and 222 ms | 902 and 870 ms | 4,876 and 4,241 ms | 612 and 640 MB |
| 2 | 259 and 223 ms | 516 and 579 ms | 1,916 and 1,802 ms | 918 and 949 MB |
| 4 | 155 and 229 ms | 398 and 438 ms | 1,210 and 1,242 ms | 1,441 and 1,492 MB |

- **One API process makes 12 to 34 lists per second** with 8 or 32 requests at once: more requests only wait longer.
- **Four processes help but are not enough:** with 8 at once, 4 of the 6 kinds of lists are under 300 ms in the second
  run, and TF-IDF and Item-KNN are not. With 32 at once, none is.
- **TF-IDF is the slowest algorithm under load,** and "Similar content" the slowest list one at a time.
- **Single numbers vary a lot:** with one process and 8 at once, pairwise took 312 then 539 ms, implicit ALS 608 then
  286 ms. Compare algorithms only when the gap is large, or over several runs.
- Client, database and API share one computer with 8 processors, beside other projects. A server of its own would be faster.

## Decisions

- **The number of API processes does not change here,** although the plan allowed it. `/metrics` only knows the process
  that answers: with several, Prometheus would show wrong numbers. Four processes also miss the target alone. FEAT-060
  does both.
- **Sessions are made in the database:** checking 320 passwords with Argon2 would meet the limit on logins.
- **Training runs in the load test itself,** one algorithm after the other, without a trainer.
- **A failed request counts with its time,** and in "Errors".
- `auth.hash_token` is now public, as the load test needs it.

## Tests

- The data at a small size, the refusal of a database with accounts, one learner for each session
- Percentiles calculated by hand; errors, late answers and refused connections against a small web server
- 13 deliberate faults. Two were missed at first: one led to a new test, and the other showed that a condition in the SQL
  was useless, so it was removed

**Commit message:** `feat(devops): add a load test at the target size (FEAT-050)`
