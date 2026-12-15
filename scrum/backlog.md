# Product backlog

Source of truth: [the specification](../Learning%20platform%20recommender%20specification.md).
Items marked **(gap)** are needed but missing from the specification. Points were re-estimated after sprint 1.
Velocity was 31, 36, 33 and 38 points in sprints 1 to 4: sprints are planned at about 34.

## Epic 1: Foundation (sprint 1)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| SETUP-001 | Scrum workspace, git and project conventions | Must | 2 | 1 | Done |
| SETUP-002 | Git hook refusing commits on `main` (sprint 1 retrospective) | Should | 1 | 2 | Done |
| FEAT-001 | Compose stack: frontend, API, worker, PostgreSQL, Redis, SeaweedFS, health checks, JSON logs | Must | 5 | 1 | Done |
| FEAT-002 | Database models, Alembic migrations, seed users for three roles | Must | 3 | 1 | Done |
| FEAT-003 | Register, login, logout, password reset **(gap: reset endpoints, session and token tables)** | Must | 8 | 1 | Done |
| FEAT-004 | Server-side roles and audit log **(gap: audit table)** | Must | 3 | 1 | Done |
| FEAT-005 | Design system, app layout, auth screens, topic selection | Must | 5 | 1 | Done |
| FEAT-006 | GitHub Actions: lint, types, pytest, Playwright, image build | Must | 3 | 1 | Done |
| FEAT-007 | Logs and metrics: Grafana, Loki, Alloy, Prometheus | Should | 5 | 1 | Done |

## Epic 2: Content (sprint 2)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-008 | Catalog API: search by title, tag, category, level, language, type **(gap: no category field; topics of FEAT-005 become tags)** | Must | 5 | 2 | Done |
| FEAT-009 | Admin content: create, edit, hide, delete; upload MP4 and PDF; tags, transcripts | Must | 8 | 2 | Done |
| FEAT-010 | Catalog and item pages | Must | 5 | 2 | Done |
| FEAT-011 | Video player with resume, signed links **(gap: progress endpoint; storage not reachable by browsers)** | Must | 8 | 2 | Done |
| FEAT-012 | PDF viewer | Must | 3 | 2 | Done |
| FEAT-013 | Feedback: rating, favorite, like, dislike, not interested | Must | 3 | 2 | Done |
| FEAT-014 | Admin management of users and roles **(gap: endpoints)** | Must | 3 | 4 | Done |
| FEAT-057 | Demo catalog: openly licensed videos and PDFs, labelled as demo content | Should | 3 | 2 | Done |

## Epic 3: Data (sprint 3)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-015 | Event batch API: client ids, no duplicates, rate limit; browser tracker | Must | 8 | 3 | Done |
| FEAT-016 | Consent; view and delete history; delete account **(gap: endpoints)** | Must | 5 | 3 | Done |
| FEAT-017 | Unique watched intervals, completion, PDF page views | Must | 5 | 3 | Done |
| FEAT-018 | Simulator of test learners, labelled as simulated | Must | 5 | 3 | Done |
| FEAT-019 | MovieLens import; MOOCCube optional, subject to its terms | Must | 3 | 4 | Done |

## Epic 4: Baselines and evaluation (sprints 3 to 5)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-020 | Recommender interface, registry, dataset loader, configuration tables | Must | 5 | 3 | Done |
| FEAT-021 | Training jobs in the worker, model runs, nightly retraining | Must | 5 | 3 | Done |
| FEAT-022 | Ten baseline and popularity algorithms | Must | 5 | 4 | Done |
| FEAT-023 | Recommendation and similar APIs, logs, shared options, fallback, publish route | Must | 8 | 4 | Done |
| FEAT-024 | "Recommended for you" and "Similar content" with reasons | Must | 3 | 4 | Done |
| FEAT-025 | Offline evaluation: chronological split, metrics, bootstrap intervals | Must | 8 | 4 | Done |
| FEAT-058 | MovieLens: a second split, by person, so that algorithms that follow tastes can be compared | Must | 2 | 5 | Done |
| FEAT-059 | MAE and RMSE: how close predicted ratings are **(gap: in the specification, missing from this backlog)** | Must | 2 | 6 | Done |

## Epic 5: Content-based (sprints 4 and 5)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-026 | Tag multi-hot, TF-IDF, recency, Rocchio, block combination, video signals | Must | 8 | 4 | Done |
| FEAT-027 | Multilingual embeddings and MMR re-ranking | Must | 5 | 5 | Done |

## Epic 6: Collaborative and factorization (sprint 5)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-028 | User-KNN and Item-KNN | Must | 5 | 5 | Done |
| FEAT-029 | Co-occurrence, binary cosine, Jaccard, Lift | Must | 3 | 5 | Done |
| FEAT-030 | Biases, truncated SVD, SGD factorization | Must | 8 | 5 | Done |
| FEAT-031 | Explicit and implicit ALS | Must | 5 | 5 | Done |

## Epic 7: Learning to rank (sprints 5 and 6)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-032 | Pointwise BCE, pairwise logistic and hinge | Must | 5 | 5 | Done |
| FEAT-033 | BPR-MF with four negative samplers; WARP | Must | 8 | 6 | To do |
| FEAT-034 | ListNet | Must | 3 | 6 | To do |
| FEAT-035 | LambdaRank and LambdaMART **(gap: LightGBM)** | Must | 5 | 6 | To do |

## Epic 8: Hybrids (sprints 6 and 7)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-036 | Weighted, adaptive, switching, fallback chain, RRF, cascade | Must | 8 | 6 | To do |
| FEAT-037 | Learned stacking; switch off each source to measure its effect | Must | 5 | 7 | To do |

## Epic 9: Lab (sprint 8)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-038 | Generated settings forms, versions, train, publish (route done in FEAT-023), rollback **(gap: rollback endpoint)** | Must | 8 | 8 | To do |
| FEAT-039 | Preview mode and compare screen | Must | 8 | 8 | To do |
| FEAT-040 | Relevance judgments **(gap: table and endpoint)** | Should | 2 | 8 | To do |
| FEAT-041 | Evaluation page and parameter sweep | Must | 5 | 8 | To do |
| FEAT-042 | Overview page, verdicts, editable thresholds | Must | 5 | 8 | To do |
| FEAT-043 | Data health page | Should | 3 | 8 | To do |

## Epic 10: Bandits, experiments and operations (sprints 6 and 9)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-044 | Greedy, ε-greedy, constant-step, UCB1, Thompson, LinUCB **(gap: selection probability)** | Must | 8 | 9 | To do |
| FEAT-045 | Bandit simulator page over 50 seeds | Must | 5 | 9 | To do |
| FEAT-046 | A/B tests: stable assignment, confidence intervals | Must | 8 | 9 | To do |
| FEAT-047 | Online metrics, Replay and IPS | Must | 5 | 9 | To do |
| FEAT-048 | Pseudonymized CSV export | Must | 2 | 9 | To do |
| FEAT-049 | Daily backups and restore test | Should | 3 | 9 | To do |
| FEAT-050 | Load test: target dataset size, p95 under 300 ms | Must | 3 | 6 | Done |
| FEAT-060 | Faster lists with many learners at once: find the cost of a list, several API processes with correct metrics **(found by FEAT-050)** | Must | 5 | 6 | Review |
| FEAT-051 | Lab mode for chosen learners | Could | 2 | 10 | To do |

## Epic 11: Extensions (sprints 10 to 12)

| ID | Item | Priority | Points | Sprint | Status |
| --- | --- | --- | --- | --- | --- |
| FEAT-052 | NCF **(gap: PyTorch)** | Could | 8 | 10 | To do |
| FEAT-053 | Two-Tower | Could | 8 | 10 | To do |
| FEAT-054 | SASRec | Could | 8 | 11 | To do |
| FEAT-055 | LightGCN | Could | 8 | 11 | To do |
| FEAT-056 | LLM and RAG: re-ranking and explanations from real items only | Could | 13 | 12 | To do |

## Bugs

| ID | Bug | Severity | Found in | Status |
| --- | --- | --- | --- | --- |
| BUG-001 | Worker stays unhealthy after the computer sleeps | Minor | FEAT-001 | Done |
| BUG-002 | PostgreSQL logs the email of a refused duplicate registration | Major | FEAT-003 | Done |
| BUG-003 | Catalog check constraints have doubled names | Minor | FEAT-008 | Done |
| BUG-004 | A database test fails by chance, about 1 run in 160 | Minor | FEAT-002 | Done |
| BUG-005 | The password reset test fails by chance on GitHub | Minor | FEAT-006 | Done |
| BUG-006 | The similar content test fails by chance | Minor | FEAT-026 | Done |

## Traceability

| Specification | Items |
| --- | --- |
| Learner 1 to 4 | FEAT-003, 005, 008, 010, 011, 012 |
| Learner 5 to 8 | FEAT-013, 024, 016 |
| Demo data | FEAT-018, 057 |
| Admin and developer 1 to 3 | FEAT-009, 014, 039 |
| Admin and developer 4 to 6 | FEAT-038, 025, 041, 046, 042, 048 |
| API: auth | FEAT-003 |
| API: contents, stream, feedback | FEAT-008, 009, 011, 013 |
| API: events | FEAT-015 |
| API: recommendations, similar | FEAT-023 |
| API: algorithms, configs | FEAT-038 |
| API: compare, evaluations, experiments, export | FEAT-039, 041, 046, 048 |
| Phases 1 to 11 | Epics 1 to 11, in the same order |
