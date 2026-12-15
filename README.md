# Learning platform recommender

A learning platform for videos and PDFs that suggests what to study next. Behind it, a team can train, publish and
measure 28 recommendation algorithms on the same data, under the same rules.

## What it does

**For learners**

- Browse and search a catalog by title, topic, category, level, language and type
- Watch videos and read PDFs in the page, and resume where they stopped
- Rate, like, keep as favorite, or say "not interested"
- Get "Recommended for you" and "Similar content", each with the reason for the suggestion
- Choose whether activity is recorded; see it, delete it, or delete the account

**For the team**

- Upload, describe, publish and hide contents
- Manage users and roles (learner, developer, admin), with an audit log of sensitive actions
- Save versions of an algorithm's settings, train them, and publish one to learners without a restart
- Evaluate offline: past activity to learn, later activity to check, with confidence intervals and a comparison with
  Popularity
- Follow response times, errors, jobs and logs in Grafana

## Algorithms

| Family | Algorithms |
| --- | --- |
| Baseline | Random |
| Popularity | Unique learners, event count, weighted events, smoothed click rate, Bayesian average, sliding window, time decay, trending, segment blend |
| Content | Tags, TF-IDF, recent interests, Rocchio, words + tags + category, meaning (multilingual embeddings), video signals |
| Neighborhood | User-KNN, Item-KNN, co-occurrence, implicit similarity (cosine, Jaccard or lift) |
| Factorization | Biases only, truncated SVD, SGD factorization, explicit ALS, implicit ALS |
| Learning to rank | Pointwise (used or not), pairwise (logistic or hinge) |

The formulas follow the course named in the [specification](Learning%20platform%20recommender%20specification.md), and
its worked examples are unit tests. A new algorithm is one class in `backend/app/recommenders/algorithms/`: the API, the training, the evaluation and
the shared tests find it by themselves.

Every list goes through the same steps, whatever the algorithm: finished and refused contents are hidden, the level stays
within reach, topics are varied, and Popularity completes a list that is too short.

### Measured on real ratings

`scripts/movielens.sh` measures them all on MovieLens, ratings of movies by real people. NDCG@10 for about 580 people,
on the last ratings of each person:

| Algorithm | NDCG@10 | Compared with Popularity |
| --- | --- | --- |
| Truncated SVD, k 10 | 0.078 | **+0.024 [0.014, 0.034]** |
| Co-occurrence, whole history | 0.070 | **+0.016 [0.009, 0.021]** |
| Implicit similarity, cosine | 0.056 | +0.002 [−0.010, 0.014] |
| Popularity | 0.055 | |
| Random | 0.001 | **−0.054 [−0.064, −0.044]** |

These settings were chosen on other ratings, kept apart. Movies are not courses, so this compares algorithms; it does not
tell how good they are for learners. [The full report](reports/movielens.md) has every algorithm, good and bad, and its
limits.

## Architecture

```mermaid
flowchart LR
    B[Browser] --> F[Frontend<br>React, TypeScript]
    F --> A[API<br>FastAPI]
    A --> P[(PostgreSQL)]
    A --> R[(Redis)]
    A --> S[(SeaweedFS<br>files and models)]
    R --> W[worker<br>emails]
    R --> T[trainer<br>trainings, evaluations]
    T --> P
    T --> S
```

| Folder | Content |
| --- | --- |
| `backend/` | API, workers, algorithms, evaluation, migrations (Python 3.12, SQLAlchemy, NumPy, SciPy, scikit-learn) |
| `frontend/` | Web application (React 19, Vite, TanStack Query, PDF.js) |
| `e2e/` | Browser tests (Playwright) |
| `infra/` | Monitoring (Grafana, Prometheus, Loki, Alloy) |
| `scripts/` | Checks, demo catalog, simulated learners, MovieLens, load test |
| `reports/` | Results of the algorithms |
| `scrum/` | [How we work](scrum/README.md), [backlog](scrum/backlog.md), [board](scrum/board.md), features, bugs, decisions |

## Run it

Requires Docker with Compose.

```bash
cp .env.example .env                         # first time only
docker compose up --build --wait
docker compose exec api python -m app.seed   # test accounts, first time only
scripts/demo-catalog.sh                      # demo videos and PDFs, first time only
scripts/simulate.sh                          # 300 simulated learners, optional
```

| Address | What |
| --- | --- |
| http://localhost:5173 | Application |
| http://localhost:8000/api/docs | API documentation |
| http://localhost:8025 | Emails sent in development |

The test accounts are `learner@example.com`, `admin@example.com` and `developer@example.com`; their passwords are in
`.env`. Database migrations run at each start.

**Demo catalog:** 24 items (16 short videos, 8 PDFs, in English and French), made by FFmpeg and a small PDF writer from
`scripts/demo/catalog.json`. Each video shows its elapsed time, so that seeking and resuming are easy to check. Running
the script again adds nothing.

**Simulated learners** give the algorithms data to learn from. They are labelled (`users.is_simulated`), cannot log in,
and are refused in production. Running the script again replaces them, `--delete` removes them, and `--help` lists the
options. Real accounts are never touched.

## Train, publish, evaluate

These routes are for developers, except publishing, which needs an admin. Try them in the
[API documentation](http://localhost:8000/api/docs), after logging in.

| Step | Route, under `/api/v1` |
| --- | --- |
| List the algorithms and their settings | `GET /admin/algorithms` |
| Save a version of the settings | `POST /admin/configs` |
| Train it | `POST /admin/configs/{id}/train` |
| See each training and its result | `GET /admin/model-runs` |
| Compare versions offline | `POST /admin/evaluations`, then `GET /admin/evaluations/{id}` |
| Give a version to learners | `POST /admin/configs/{id}/publish` |

The first training of *Meaning (embeddings)* downloads its text model (130 MB) from Hugging Face, checks it and keeps it in
the file storage. Nothing about the platform is sent, and no other algorithm needs internet.

The `trainer` service trains again every night at 03:00 UTC, or as soon as the computer is on again. As long as no
version is published, learners get what is popular.

## Develop

```bash
docker compose logs -f api worker trainer                 # logs
docker compose restart worker trainer                     # after changing their code
scripts/generate-api-types.sh                             # after changing a route or a schema
docker compose exec api python -m app.set_role person@example.com admin   # change a role
docker compose exec worker python -m app.enqueue_ping     # test the worker
docker compose down                                       # stop and keep the data
```

Python and frontend changes reload by themselves, except in the workers. After a dependency change, run
`docker compose up --build --wait` again. If containers become unhealthy after switching branches, run
`docker compose up -d --force-recreate --wait`.

Create a migration after changing a model, with the next number, then review the file:

```bash
docker compose run --rm --user "$(id -u):$(id -g)" -v ./backend:/work -w /work api alembic revision --autogenerate --rev-id 0020 -m "short name"
```

### Check

Before pushing, run the same checks as GitHub. They use a separate stack, so your data is untouched:

```bash
scripts/check.sh                 # everything, about 6 minutes
scripts/check.sh backend         # or some of: backend, frontend, types, e2e, images
```

`scripts/load-test.sh` is separate, and not part of them: it times lists with 10,000 learners and 1 million events, in
about 25 minutes. Results are in `reports/load-test.md`.

The checks cover formatting, types, backend tests on a real PostgreSQL (at least 80% coverage), frontend tests, browser tests
with accessibility rules at three widths and in two themes, and the production images. On GitHub, every push runs them
(`.github/workflows/ci.yml`). To fix formatting:

```bash
docker compose exec frontend npm run format
docker compose exec api ruff format app tests
```

### Git hook

```bash
git config core.hooksPath .githooks      # once per clone
```

It refuses commits on `main`: work on a branch, then merge. Merges still work. Test it with `scripts/test-githooks.sh`;
bypass it once with `git commit --no-verify`.

## Logs and metrics

```bash
docker compose --profile observability up -d --wait
```

Grafana opens at http://localhost:3000 (user `admin`, password `GRAFANA_ADMIN_PASSWORD` in `.env`) on the *Learning
platform* dashboard: response time against the 300 ms target, traffic, errors, workers, queue, logs. To follow one
request, paste its id (the `X-Request-Id` response header) in the *Request id* box.

Stop it with `docker compose --profile observability stop`. To change the dashboard, edit
`infra/observability/grafana/build_dashboard.py`, then run it.

## Security and privacy

- Passwords are hashed with Argon2id; sessions use HttpOnly cookies with CSRF protection, and every role is checked on
  the server
- Files are private: links are signed and last 10 minutes
- Activity is not recorded before a learner agrees. Once they withdraw, the next trainings leave their data out
- Saved models are plain numbers, never code
- The application refuses to start in production with a placeholder secret
