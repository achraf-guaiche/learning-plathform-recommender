# FEAT-001: Docker Compose stack

**Status:** Review · **Sprint:** 1 · **Points:** 5 · **Branch:** `feature/FEAT-001-compose-stack`
**Specification section:** Architecture; Delivery plan, phase 1

## User story

As a developer, I want one command to start the whole application, so that every feature has a place to run.

## Acceptance criteria

- [x] All six services report healthy
- [x] The page shows "API connected"
- [x] The worker completes the test job
- [x] The readiness check fails when PostgreSQL stops and recovers when it restarts
- [x] Files and database data survive `docker compose down` and `up`

## Result

- FastAPI with liveness and readiness endpoints, JSON logs with request and job ids, and one error format
- RQ worker sharing the API code; React page showing the state of each service
- PostgreSQL, Redis and SeaweedFS on the internal network only
- Development and production image targets, both running without root

Known limits: frontend lint comes with FEAT-006; API types are handwritten until FEAT-003.

**Commit message:** `feat(infra): add docker compose stack with api, worker and frontend (FEAT-001)`
