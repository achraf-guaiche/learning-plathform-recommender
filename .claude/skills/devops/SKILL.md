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

## Configuration

- Settings come from environment variables. `.env` is ignored by git; `.env.example` lists every variable with safe placeholders.
- The application refuses to start in production with a placeholder secret.

## CI

- Lint, types, tests, then image build. Cache dependencies. Minimum token permissions.

## Logs and metrics

- JSON logs on stdout with a request id or job id.
- Never log passwords, tokens, cookies, emails or search text.
- Track request latency (p95), errors, queue length and job duration.

## Checks

Run `docker compose config`, then start the stack and confirm that every service is healthy.
