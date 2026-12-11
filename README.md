# Learning platform recommender

A learning platform for videos and PDFs where a team can switch recommendation algorithms, compare them and tune them.

**Status:** sprint 1, foundation. The stack runs; it has no features yet.

- [Specification](Learning%20platform%20recommender%20specification.md)
- [Scrum guide](scrum/README.md)
- [Backlog](scrum/backlog.md)
- [Current board](scrum/board.md)

## Run it

Requires Docker with Compose.

```bash
cp .env.example .env      # first time only
docker compose up --build --wait
```

| Address | What |
| --- | --- |
| http://localhost:5173 | Application |
| http://localhost:8000/api/docs | API documentation |

```bash
docker compose logs -f api worker                    # logs
docker compose exec worker python -m app.enqueue_ping  # test the worker
docker compose down                                  # stop and keep the data
```

Python and frontend source changes reload automatically, except in the worker: run
`docker compose restart worker`. After a dependency change, run the first command with `--build` again.

## Check it

```bash
docker compose run --rm -e ENVIRONMENT=test api pytest
docker compose exec api sh -c "ruff check app tests && ruff format --check app tests && mypy"
docker compose exec frontend npm run typecheck
docker compose exec frontend npm test
```
