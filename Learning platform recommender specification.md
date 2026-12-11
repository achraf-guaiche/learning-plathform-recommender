# Learning platform recommender specification

Dec 11, 2026 · @Achraf Guaiche

## Goals and scope

The product is a learning platform for videos and PDFs where the team can switch recommendation algorithms, compare them and tune them. It answers one question: which algorithm, with which settings, suggests the most useful content?

| Role | What they do |
| --- | --- |
| Learner | Browses, watches, reads, gives feedback, receives recommendations |
| Admin | Manages users and content, reads results, publishes a configuration |
| Developer | Adds algorithms, tunes options, runs evaluations and experiments |

**In scope:** accounts, catalog, video and PDF viewing, event tracking, all course algorithms and extensions, comparison view, admin dashboard, A/B tests, data export.

**Out of scope for version 1:** payments, chat, certificates, native mobile apps, adaptive video streaming, real-time model training.

## Functional requirements

### Learner

1. Register, log in, log out and reset a password.
2. Choose topics of interest at first login, used when there is no history yet.
3. Search the catalog by title, tag, category, level, language and type.
4. Watch videos with resume from the last position; read PDFs in the browser.
5. Rate from 1 to 5, favorite, like, dislike or mark an item "not interested".
6. See a "Recommended for you" row on the home page and "Similar content" on each item page.
7. See a short reason on each suggestion, such as "Because you finished Python basics".
8. View and delete their own history.

### Admin and developer

1. Create, edit, hide and delete content; upload MP4 and PDF files; add tags and transcripts.
2. Manage users and roles.
3. Switch the algorithm being previewed and compare several side by side.
4. Edit algorithm options, save them as a version and publish or roll back.
5. Run offline evaluations and A/B tests, and read the verdicts.
6. Export pseudonymized data as CSV.

## Architecture

&#91;embedded content: system architecture\]

Training runs in the worker, so switching algorithms only changes which prepared model the API reads.

| Layer | Technology |
| --- | --- |
| Frontend | React, TypeScript, Vite, HTML5 video, PDF.js, Recharts |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Data | PostgreSQL; MinIO for files |
| Algorithms | pandas, NumPy, SciPy, scikit-learn, implicit (matrix factorization) |
| Jobs | Redis with RQ |
| Delivery | Docker Compose, GitHub Actions, pytest, Playwright |

## Data model and events

| Table | Main fields |
| --- | --- |
| users | id, email, password\_hash, role, interests, consent\_at |
| contents | id, type, title, description, transcript, level, language, duration\_s, file\_key, status |
| tags, content\_tags | tag name; content to tag links |
| events | id, user\_id, content\_id, type, value, session\_id, recommendation\_id, occurred\_at |
| progress | user\_id, content\_id, last\_position\_s, watched\_intervals, completion |
| feedback | user\_id, content\_id, favorite, like, rating (1 to 5), not\_interested; bandit\_state keeps policy counts |
| algorithm\_configs | id, algorithm, version, params (JSON), status, created\_by |
| model\_runs | id, config\_id, data\_cutoff, artifact\_key, duration\_s, status |
| recommendation\_logs | id, user\_id, model\_run\_id, items, scores, source, latency\_ms |
| evaluation\_runs, evaluation\_results | split settings; metric, k, value per run |
| experiments, assignments | variants, traffic share, dates; user to variant |

### Events to collect

| Event | When | Value |
| --- | --- | --- |
| impression | A suggestion is visible on screen | position in the list |
| click | A suggestion is opened | position |
| play, pause, seek | Player actions | video second |
| heartbeat | Every 10 s of playback | interval watched |
| complete | At least 90% of unique seconds watched | completion ratio |
| pdf\_view | A page is read for 5 s or more | page number |
| favorite, like, dislike, not\_interested | Learner action | on or off |
| search | A query is submitted | query text |

Rules:

- Each event carries a client-generated id, so a retry is never counted twice.
- Watch ratio comes from unique watched intervals, so skipping to the end does not count.
- The recommendation\_id links a click or a watch to the algorithm that produced it.

## Algorithms and options

The catalog covers the algorithms in [chapters 1 to 7 of the course](https://recsys-theta.vercel.app/index.html), plus extensions. Option values come from the course where it gives one; values marked \* are proposed starting points.

### Baselines and popularity ([chapter 2](https://recsys-theta.vercel.app/Chapitre_2_Baselines_Exploration_Recommandation.html))

| Algorithm | How it ranks | Options |
| --- | --- | --- |
| Random | Uniform shuffle, the control | seed 42 |
| Event count | Number of interactions | event type |
| Unique learners | Number of distinct learners | none |
| Weighted events | Weighted sum of views, completions, favorites | weights 1, 3, 5\* |
| Smoothed click rate | (clicks + m·p0) / (impressions + m) | m 200, p0 5% |
| Bayesian average | Ratings shrunk toward the global mean | m 20 |
| Sliding window | Popularity in the last W days | W 30\* |
| Time decay | Each event loses half its weight every h days | h 7 (test 7, 30, 180) |
| Trending | Recent window compared with the previous one | δ 5\* |
| Segment blend | Mix of group and global popularity | w\_g 0.5\* |

### Content-based ([chapter 3](https://recsys-theta.vercel.app/Chapitre_3_Recommandation_Contenu.html))

| Algorithm | How it ranks | Options |
| --- | --- | --- |
| Tag multi-hot | Cosine between learner tags and item tags | relevance threshold |
| TF-IDF | Cosine between item text and the weighted profile | ngram 1–2, min\_df 1, accents stripped, sublinear\_tf off |
| Recency profile | Older items count less in the profile | half-life 14\* days |
| Rocchio signed profile | Interests, plus liked items, minus disliked | α 1\*, β 0.75\*, γ 0.25\* |
| Block combination | Weighted text, tag and author vectors | 0.5, 0.3, 0.2\* |
| Embeddings | Cosine on sentence embeddings | paraphrase-multilingual-MiniLM-L12-v2 |
| Video signals (added) | Profile weighted by watch ratio, rewatch, skip | complete 2\*, rewatch 0.5\*, skip −1\* |

### Neighborhood collaborative filtering ([chapter 4](https://recsys-theta.vercel.app/Chapitre_4_Filtrage_Collaboratif.html))

| Algorithm | How it ranks | Options |
| --- | --- | --- |
| User-KNN | Ratings of similar learners, mean-centered | Pearson or cosine; k 3 (test 5, 10, 20) |
| Item-KNN | Similar items, adjusted cosine | k 3 (test 5, 10, 20) |
| Co-occurrence | Learners shared by two items | time window |
| Binary cosine, Jaccard, Lift | Normalized co-occurrence for implicit data | similarity choice |

Both KNN methods share shrinkage λ 2 and minimum support 2. Only positive similarities are kept.

### Matrix factorization ([chapter 5](https://recsys-theta.vercel.app/Chapitre_5_Factorisation_Matricielle.html))

| Algorithm | How it ranks | Options |
| --- | --- | --- |
| Biases only | Global mean + learner bias + item bias | regularization 0.05 |
| Truncated SVD | Low-rank reconstruction, teaching reference only | k 3\* |
| SGD factorization | Biases and latent factors | factors 3, regularization 0.05, rate 0.02, epochs 40, patience 8 |
| Explicit ALS | Alternating least squares on ratings | factors 3, regularization 0.05 |
| Implicit ALS | Confidence 1 + α × interaction strength | α 10, regularization 0.1, factors 2, epochs 20 |

Course factor counts are for small examples. On real data, try 32 to 128\*.

### Learning to rank ([chapter 6](https://recsys-theta.vercel.app/Chapitre_6_Learning_to_Rank.html))

| Algorithm | What it learns | Options |
| --- | --- | --- |
| Pointwise BCE | Probability that one item is relevant | rate, epochs |
| Pairwise logistic or hinge | A chosen item above a not-chosen one | hinge margin 1 |
| BPR-MF | Pairwise ranking with latent factors | factors 8, λ 0.01, rate 0.05, epochs 30, patience 6 |
| WARP | Focuses on mistakes near the top | 50 sampling trials |
| ListNet | Order of the whole list | rate, epochs |
| LambdaRank, LambdaMART | Pairs weighted by NDCG change; trees for LambdaMART | trees 100\*, rate 0.1\* |

BPR negative samplers: uniform, popularity (frequency^0.75), hard (best of 5), and shown-but-not-clicked.

### Hybrids ([chapter 7](https://recsys-theta.vercel.app/Chapitre_7_Systemes_Hybrides.html))

| Strategy | How it combines | Options |
| --- | --- | --- |
| Weighted | Content, collaborative and popularity scores | 0.9(1−α), 0.9α, 0.1; α 0.5 |
| Adaptive | Collaborative weight grows with history n / (n + τ) | τ 5 |
| Switching | Content for new learners, collaborative after | threshold 5 events |
| Fallback chain | Next source when one has no score | order |
| Rank fusion (RRF) | Sum of 1 / (k + rank) | k 60, depth 5, source weights |
| Cascade | Candidates from several sources, then re-ranking | depth per source |
| Learned stacking | A model combines scores, popularity, history, age | model type |

Scores are normalized per learner (min-max or z-score) before mixing. A missing score is not treated as zero.

### Bandits (chapter 2)

Bandits learn while serving. Here they choose among candidate items, or among algorithms.

| Policy | Rule | Options |
| --- | --- | --- |
| Greedy, ε-greedy | Best average, with random exploration | ε 0.10 (test 0.01 to 0.20) |
| Constant-step ε-greedy | Follows changing tastes | step 0.05 |
| UCB1 | Average plus an uncertainty bonus | c √2 |
| Thompson Sampling | Samples from a Beta distribution | α0 1, β0 1 |
| LinUCB | Uses learner and item context | exploration 1.0\* |

### Extensions

The course lists these for chapters 8 to 13, which are not published yet. Build them after the algorithms above.

| Algorithm | Use |
| --- | --- |
| NCF | Neural learner-item interaction |
| Two-Tower | Fast candidate retrieval |
| SASRec (Transformer) | Predicts the next item from the order of actions |
| LightGCN | Learns from the learner-item graph |
| LLM and RAG | Re-ranking and explanations limited to real catalog items |

### Options shared by all algorithms

| Option | Default | Effect |
| --- | --- | --- |
| top\_n | 10 | Length of the list |
| exclude\_completed | true | Hides finished items |
| diversity\_lambda | 0.8 | Re-ranking; 1.0 is pure relevance, lower is more varied |
| max\_per\_category | 4 | Stops one topic filling the list |
| level\_filter | same or next | Avoids content far above the learner |
| fallback | Popularity | Used when a model returns too few items |

### Common interface

```python
class Recommender(ABC):          # offline-trained algorithms
    name: str
    family: str
    params_model: type[BaseModel]   # defaults, ranges, help text

    def fit(self, data: Dataset, params: BaseModel) -> None: ...
    def recommend(self, user_id: str, n: int) -> list[Scored]: ...
    def explain(self, user_id: str, content_id: str) -> str: ...
    def predict_rating(self, user_id: str, content_id: str) -> float | None: ...

class BanditPolicy(ABC):         # online-learning policies
    def select(self, arms: list[str], context: dict) -> str: ...
    def update(self, arm: str, reward: float, context: dict) -> None: ...
```

Adding an algorithm means writing one class and registering it. The dashboard builds its settings form from params\_model, so no frontend change is needed.

## Switching and comparing algorithms

Admins and developers can change the algorithm from a dropdown and see the list update, without affecting learners.

### Three modes

| Mode | Who | What changes |
| --- | --- | --- |
| Preview | Admin, developer | Only their own screen, for any chosen learner |
| Publish | Admin | The default algorithm for all learners |
| Experiment | Admin, developer | Learners are split between two or more variants |

### Compare screen

1. Pick a learner (real pseudonym or test persona) or a source item.
2. Pick two to four algorithm configurations.
3. Show one column per configuration, with rank, title, score and reason for each item.
4. Highlight items shared by columns and show how their rank moved.
5. Show overlap between lists (Jaccard), category spread and response time.
6. Show the learner's recent history beside the columns, to judge relevance by eye.
7. Let the reviewer mark items relevant or not, and save these judgments.

### Rules

- All columns use the same data cutoff, so differences come from the algorithm alone.
- Preview requests are logged with source = preview and excluded from all metrics.
- A learner in an experiment keeps the same variant for its whole duration.
- An optional "lab mode" lets chosen learners switch algorithms themselves. Their events are kept out of A/B results.

## Admin and developer dashboard

The dashboard gives each configuration a verdict, so nobody has to interpret raw numbers alone.

| Page | Content |
| --- | --- |
| Overview | Live algorithm, verdict, main metrics, trend, alerts |
| Compare | Side-by-side lists, as described above |
| Evaluation | Run offline tests; table and chart of all configurations |
| Experiments | Create A/B tests; results with confidence intervals |
| Algorithms | Settings forms, version history, train, publish, roll back |
| Data health | Event volume, learners with too little history, items never recommended, failed jobs |

### Settings workflow

1. Choose an algorithm; the form shows each option with its range and help text.
2. Save as a new version. Published versions are never edited.
3. Train, then evaluate on the same split as the current live version.
4. Review the differences and publish.
5. Roll back to any earlier version in one click.

A "parameter sweep" button runs several values of up to two options and ranks the results.

### Offline metrics

| Metric | Question it answers |
| --- | --- |
| MAE, RMSE | How close are predicted ratings? |
| Precision@K | How many suggested items were relevant? |
| Recall@K | How many relevant items were found? |
| NDCG@K | Were the relevant ones near the top? |
| Candidate recall | Did the first stage keep the relevant items? |
| Cold-item and cold-learner recall | Does it work without history? |
| Coverage, fill rate | How much of the catalog is used, and are lists full? |
| Diversity (ILD), novelty | Are lists varied and beyond the popular items? |
| Fallback rate | How often did a backup source answer? |
| Training time, latency p95, memory | What does it cost? |
| Cumulative regret, arm share | How well does a bandit explore (simulator)? |
| Replay, IPS | How would a new policy have done on logged data? |

The split is chronological, 70/15/15 by default or 60/20/20. Options are tuned on validation, and the test set is opened once. An item is relevant if completed, favorited or rated 4 or more. Compare against Popularity and Random, with bootstrap intervals.

A Simulator page runs bandit policies over 50 seeds, including a change in preferences halfway. Replay and IPS need logged selection probabilities.

### Online metrics

Click-through rate, watch start rate, completion rate, average watch ratio, favorites and dislikes per 100 impressions, and 7-day return rate.

### Verdict rules

These thresholds are proposed starting values, editable in settings.

| Verdict | Condition |
| --- | --- |
| Good | NDCG@10 at least 10% above Popularity, coverage 20% or more, p95 under 300 ms |
| Mixed | Beats Popularity on NDCG@10 but misses one of the other conditions |
| Poor | NDCG@10 no better than Popularity |
| Not enough data | Fewer than 50 test learners or 500 relevant events |

Offline results only filter candidates. An A/B test decides whether learners actually benefit.

## API endpoints

All routes are under /api/v1 and return JSON.

| Method and path | Purpose | Access |
| --- | --- | --- |
| POST /auth/register, /auth/login, /auth/logout | Accounts and sessions | Public |
| GET /contents, GET /contents/{id} | Search and details | Learner |
| GET /contents/{id}/stream | Short-lived signed file link | Learner |
| POST /events/batch | Send tracked events | Learner |
| PUT /contents/{id}/feedback | Favorite, rating, not interested | Learner |
| GET /recommendations | Home page list | Learner |
| GET /contents/{id}/similar | Related items | Learner |
| POST /admin/contents | Create and upload content | Admin |
| GET /admin/algorithms | List algorithms and option schemas | Developer |
| POST /admin/configs | Save a configuration version | Developer |
| POST /admin/configs/{id}/train | Queue training | Developer |
| POST /admin/configs/{id}/publish | Make it live | Admin |
| POST /admin/compare | Lists from several configurations | Developer |
| POST /admin/evaluations, GET /admin/evaluations/{id} | Run and read offline tests | Developer |
| POST /admin/experiments, GET /admin/experiments/{id} | Run and read A/B tests | Developer |
| GET /admin/export | Pseudonymized CSV | Admin |

Admins have all developer rights.

```json
GET /api/v1/recommendations?limit=10

{
  "recommendation_id": "rec_8f2c",
  "algorithm": "video_signals",
  "config_version": 4,
  "items": [
    { "content_id": "c_102", "score": 0.83, "reason": "Because you finished Python basics" }
  ]
}
```

## Security, privacy and quality

- Hash passwords with Argon2; use HttpOnly, Secure cookies and CSRF protection.
- Check the role on the server for every admin route.
- Validate uploads by type and size; keep storage private and serve signed links.
- Rate-limit login and event routes.
- Ask consent for tracking; let learners delete their history and account.
- Replace user ids with salted pseudonyms in dashboards and exports.
- Log who published or rolled back each configuration.

| Target | Value |
| --- | --- |
| Recommendation response, p95 | under 300 ms |
| Test dataset size | 10,000 learners, 5,000 items, 1 million events |
| Retraining | nightly, plus on demand |
| Backend test coverage | at least 80% |
| Backups | daily database dump, restore tested monthly |
| Interface | usable on mobile, keyboard accessible |

## Delivery plan

The course algorithms take about 18 weeks for one full-time developer, plus about 6 weeks for the extensions. These are estimates.

| Phase | Weeks | Deliverable | Done when |
| --- | --- | --- | --- |
| 1. Foundation | 1–2 | Auth, roles, database, Docker setup | Three roles can log in; CI passes |
| 2. Content | 3–4 | Catalog, uploads, video and PDF viewers | A learner resumes a video |
| 3. Data | 5 | Tracking, simulator data, MovieLens import | Duplicate and skipped events are handled correctly |
| 4. Baselines and evaluation | 6–7 | Interface, popularity family, metrics | The same settings give the same results |
| 5. Content-based | 8 | TF-IDF, Rocchio, embeddings, MMR | Course TF-IDF examples are reproduced |
| 6. Collaborative and factorization | 9–11 | KNN, SGD, ALS | Course reference values pass as unit tests |
| 7. Learning to rank | 12–13 | BPR, WARP, ListNet, LambdaMART | Gradient checks pass |
| 8. Hybrids | 14 | Seven combination strategies | Each source can be switched off to measure its effect |
| 9. Lab | 15–16 | Compare screen, settings, dashboard, verdicts | An option change is visible without code |
| 10. Bandits and A/B tests | 17–18 | Policies, simulator, experiments, export | Results show confidence intervals |
| 11. Extensions | 19–24 | NCF, Two-Tower, SASRec, LightGCN, LLM and RAG | Each is compared on the same split |

### Demo data

A new platform has no history, so ship a generator that creates test learners with distinct interests. Label its results as simulated. For realistic offline testing, a public dataset such as MOOCCube can be imported, subject to its terms.
