# FEAT-007: Logs and metrics

**Status:** Review · **Sprint:** 1 · **Points:** 5 · **Branch:** `feature/FEAT-007-observability`
**Specification section:** Delivery; Security (logs); targets (p95 under 300 ms)

## User story

As a developer, I want logs and metrics in one place, so that I can see what the platform does without reading
container output.

## Acceptance criteria

- [x] Grafana opens on the dashboard, already set up
- [x] A request id finds its trail in the logs
- [x] The response-time chart follows real requests
- [x] Stopping the worker shows on the dashboard (workers 0, its job waiting)
- [x] No password, token, email or search text in logs or metrics
- [x] Without the profile, the stack has the same 8 services as before

## Result

- API: `/metrics` (not reachable through the frontend), request duration by route template and status class, queue state
- Worker: job duration by job, collected from its forked processes, on port 9100
- Profile `observability`: Prometheus (7 days, 1 alert: p95 above 300 ms for 5 minutes), Loki (7 days), Alloy
  through a read-only Docker socket proxy, Grafana with one dashboard
- Found and fixed [BUG-002](../bugs/BUG-002-email-in-database-logs.md); production nginx logs no query strings

Known limit: the worker serves metrics from a thread and forks for each job; Python warns this can deadlock.
Logging resets its locks after a fork, so the risk is low; to watch.

**Commit message:** `feat(observability): add metrics, log collection and grafana dashboard (FEAT-007)`
