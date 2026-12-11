# Learning platform recommender

A learning platform for videos and PDFs where a team can switch recommendation algorithms, compare them and tune them.

**Status:** sprint 1, foundation. accounts, roles and topic selection work; courses arrive in sprint 2.

- [Specification](Learning%20platform%20recommender%20specification.md)
- [Scrum guide](scrum/README.md)
- [Backlog](scrum/backlog.md)
- [Current board](scrum/board.md)

## Run it

Requires Docker with Compose.

```bash
cp .env.example .env      # first time only
docker compose up --build --wait
docker compose exec api python -m app.seed   # test accounts and sample catalog, first time only
```

Database migrations run automatically at each start. The test accounts are `learner@example.com`,
`admin@example.com` and `developer@example.com`; their passwords are in `.env`.
The seed also adds 11 sample catalog entries without files (9 published, 1 draft, 1 hidden) when the catalog is empty.

| Address | What |
| --- | --- |
| http://localhost:5173 | Application |
| http://localhost:8000/api/docs | API documentation |
| http://localhost:8025 | Emails sent in development |

```bash
docker compose logs -f api worker                    # logs
docker compose exec worker python -m app.enqueue_ping  # test the worker
docker compose exec api python -m app.set_role person@example.com admin  # change a role
docker compose down                                  # stop and keep the data
```

Python and frontend source changes reload automatically, except in the worker: run
`docker compose restart worker`. After a dependency change, run `docker compose up --build --wait` again.
If containers become unhealthy after switching branches, run `docker compose up -d --force-recreate --wait`.

After changing a route or a schema, run `scripts/generate-api-types.sh` to update the frontend types.

Create a migration after changing a model, then review the file:

```bash
docker compose run --rm --user "$(id -u):$(id -g)" -v ./backend:/work -w /work api alembic revision --autogenerate --rev-id 0005 -m "short name"
```

## Logs and metrics (optional)

```bash
docker compose --profile observability up -d --wait
```

Grafana opens at http://localhost:3000 (user `admin`, password `GRAFANA_ADMIN_PASSWORD` in `.env`) on the
*Learning platform* dashboard: response time against the 300 ms target, traffic, errors, workers, queue, logs.
To follow one request, paste its id (the `X-Request-Id` response header) in the *Request id* box.
Stop it with `docker compose --profile observability stop`. Edit the dashboard in
`infra/observability/grafana/build_dashboard.py`, then run it.

## Git hook (once per clone)

```bash
git config core.hooksPath .githooks
```

It refuses commits on `main`: work on a branch, then merge. Merges still work. Test it with
`scripts/test-githooks.sh`; bypass it once with `git commit --no-verify`.

## Check it

Before pushing, run the same checks as GitHub:

```bash
scripts/check.sh                 # everything, about 5 minutes
scripts/check.sh backend         # or some of: backend, frontend, types, e2e, images
```

It uses a separate stack, so your data is untouched. On GitHub, every push runs it (`.github/workflows/ci.yml`).
To fix formatting: `docker compose exec frontend npm run format` and `docker compose exec api ruff format app tests`.
