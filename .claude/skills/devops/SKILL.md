---
name: devops
description: Project conventions for Docker, Docker Compose, GitHub Actions, logs, metrics and backups. Use when changing Dockerfiles, compose files, CI workflows, environment variables or monitoring.
---

# DevOps conventions

## Docker

- Multi-stage builds, non-root user, pinned versions (never `latest`), and a `.dockerignore`.
- Compose sets an explicit project name, because the folder path contains spaces. Quote paths in scripts.
- Every service has a health check; dependents wait for `service_healthy`.
- Only the ports needed in development are published, bound to `127.0.0.1`.
- Monitoring lives in the `observability` profile.
- Tools used only by scripts, such as FFmpeg for `scripts/demo-catalog.sh`, are pinned by digest and are not
  Compose services.

## Configuration

- Settings come from environment variables. `.env` is ignored by git; `.env.example` lists every variable with safe placeholders.
- The application refuses to start in production with a placeholder secret.

## CI

- `scripts/check.sh` is the only definition of the checks: CI runs it, so it passes locally if and only if it passes on GitHub.
- It runs `compose.yaml` plus `compose.test.yaml` as project `learning-recommender-check`, with the production frontend.
- Pin actions to a commit, with the version in a comment. Minimum token permissions.
- Browser tests run in `e2e/` (Playwright image). Registration allows 10 accounts per hour per address: keep the suite under that.

## Logs and metrics

- JSON logs on stdout with a request id or job id.
- Never log passwords, tokens, cookies, emails or search text.
- Track request latency (p95), errors, queue length and job duration. Metrics live in `backend/app/metrics.py`.
- Metric labels hold route templates and job names only: never ids, emails or query text.
- Alloy sends only application containers to Loki; Mailpit is excluded because it logs addresses.
- Services that log by themselves must be checked too: PostgreSQL runs with terse errors so a constraint
  violation does not print the value.

## Checks

Run `scripts/check.sh` before reporting an item as done.
