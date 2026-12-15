"""Load test: lists at the target size, asked over HTTP by many learners at once (FEAT-050).

Use scripts/load-test.sh. It starts a separate stack, with the API of the production image:

    python -m app.loadtest fill              target-size data; refuses a database with accounts
    python -m app.loadtest train             train every algorithm measured, once
    python -m app.loadtest run --workers 2   publish each one in turn and time the lists
    python -m app.loadtest report < results.jsonl

All but `report` write JSON lines, one per measure. Learners are simulated: they log in through
sessions made in the database, as a password would be too slow to check thousands of times.
"""

import argparse
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import get_engine
from app.dependencies import cookie_name
from app.models import AlgorithmConfig, Content, Feedback, ModelRun, Role, User, UserSession
from app.services import auth, configs, runs, training

# The target of the specification: 10,000 learners, 5,000 contents, 1 million events.
TARGET = {"learners": 10_000, "contents": 5_000, "ratings": 620_000, "events": 1_000_000}
# Popularity, then one algorithm of each family that learns.
ALGORITHMS = ("unique_learners", "tf_idf", "item_knn", "implicit_als", "pairwise")
SIMILAR = "similar content"
LEVELS = (1, 8, 32)  # requests at once
REQUESTS = 320  # for each level
LEARNERS = 320  # each with a session; every request of a level is for another one
TARGET_MS = 300
TIMEOUT_S = 10
DEVELOPER = "load-developer@load.invalid"
WORDS = 300  # vocabulary of the descriptions, 40 words each


class NotEmpty(Exception):
    pass


# The data

_FILL = [
    "SELECT setseed(:seed)",
    """INSERT INTO users (email, password_hash, role, interests, consent_at, consent_answered_at,
           onboarded_at, is_simulated)
       SELECT 'load' || g || '@load.invalid', '!', 'learner', ARRAY['design'], now(), now(), now(),
           true
       FROM generate_series(1, :learners) g""",
    "CREATE TEMP TABLE load_categories AS SELECT array_agg(id ORDER BY id) ids FROM categories",
    """CREATE TEMP TABLE load_words AS
       SELECT array_agg('word' || w) words FROM generate_series(1, :words) w""",
    # "0 * k" makes it an aggregate of the inner rows: PostgreSQL refuses others.
    """INSERT INTO contents (type, title, description, level, language, category_id, duration_s,
           status, published_at)
       SELECT 'video', 'Title ' || g,
           (SELECT string_agg(words[1 + 0 * k + floor(random() * :words)::int], ' ')
            FROM generate_series(1, 40) k),
           (ARRAY['beginner', 'intermediate', 'advanced'])[1 + g % 3], 'en',
           ids[1 + g % cardinality(ids)], 300, 'published', now() - interval '90 days'
       FROM generate_series(1, :contents) g, load_categories, load_words""",
    """INSERT INTO content_tags
       SELECT c.id, t.id FROM contents c
       CROSS JOIN LATERAL (SELECT id FROM tags ORDER BY md5(tags.id || c.id::text) LIMIT 2) t""",
    "CREATE TEMP TABLE load_u AS SELECT id, row_number() OVER (ORDER BY id) n FROM users "
    "WHERE is_simulated",
    "CREATE TEMP TABLE load_i AS SELECT id, row_number() OVER (ORDER BY id) n FROM contents",
    "CREATE INDEX ON load_u (n)",
    "CREATE INDEX ON load_i (n)",
    # Some learners and some contents are much more active than others.
    """INSERT INTO feedback (user_id, content_id, rating)
       SELECT u.id, i.id, least(5, greatest(1, round(3.4 + 1.2 * cos(un % 7 + cn % 5)
           + random() - 0.5)))::int
       FROM (SELECT DISTINCT 1 + floor(:learners * power(random(), 1.5))::int un,
                1 + floor(:contents * power(random(), 2.0))::int cn
             FROM generate_series(1, :ratings)) p
       JOIN load_u u ON u.n = p.un JOIN load_i i ON i.n = p.cn""",
    """INSERT INTO events (id, user_id, content_id, type, session_id, occurred_at)
       SELECT gen_random_uuid(), u.id, i.id, 'open', gen_random_uuid(),
           now() - random() * interval '60 days'
       FROM (SELECT 1 + floor(:learners * random())::int un,
                1 + floor(:contents * power(random(), 2.0))::int cn
             FROM generate_series(1, :events)) p
       JOIN load_u u ON u.n = p.un JOIN load_i i ON i.n = p.cn""",
    "DROP TABLE load_categories, load_words, load_u, load_i",
]


def fill(db: Session, learners: int, contents: int, ratings: int, events: int) -> dict[str, int]:
    """Simulated learners, contents, ratings and events. Never in a database with accounts."""
    if db.scalar(select(func.count()).select_from(User)):
        raise NotEmpty("This database has accounts: the load test only fills an empty one.")
    values = {
        "seed": 0.5,
        "learners": learners,
        "contents": contents,
        "ratings": ratings,
        "events": events,
        "words": WORDS,
    }
    for statement in _FILL:
        db.execute(text(statement), values)
    # "!" is no hash, so nobody can log in with a password.
    db.add(User(email=DEVELOPER, password_hash="!", role=Role.DEVELOPER))  # noqa: S106
    db.commit()
    counts = {
        table: db.scalar(text(f"SELECT count(*) FROM {table}")) or 0  # noqa: S608 (fixed names)
        for table in ("users", "contents", "feedback", "events")
    }
    db.execute(text("ANALYZE"))
    return counts


def _developer(db: Session) -> uuid.UUID:
    return db.scalars(select(User.id).where(User.email == DEVELOPER)).one()


def sessions(db: Session, count: int) -> list[str]:
    """Cookies of learners who rated something, always the same ones."""
    chosen = db.scalars(
        select(User.id)
        .where(User.is_simulated, select(Feedback).where(Feedback.user_id == User.id).exists())
        .order_by(func.md5(User.email))
        .limit(count)
    ).all()
    tokens = [secrets.token_urlsafe(32) for _ in chosen]
    expires = datetime.now(UTC) + auth.SESSION_LIFETIME
    db.add_all(
        UserSession(user_id=user_id, token_hash=auth.hash_token(token), expires_at=expires)
        for user_id, token in zip(chosen, tokens, strict=True)
    )
    db.commit()
    return tokens


def contents(db: Session, count: int) -> list[str]:
    ids = db.scalars(select(Content.id).order_by(func.md5(Content.title)).limit(count)).all()
    return [str(id_) for id_ in ids]


# Training


def train(db: Session, algorithm: str) -> dict[str, Any]:
    """In this process: the load test runs no trainer."""
    config = configs.save(db, algorithm, {}, _developer(db))
    run_id = training.request(db, config.id).id
    with runs.alive(get_engine(), run_id):
        training.execute(db, run_id)
    run = db.get_one(ModelRun, run_id, populate_existing=True)
    if run.error:
        raise RuntimeError(f"{algorithm}: {run.error}")
    return {
        "kind": "training",
        "algorithm": algorithm,
        "duration_s": run.duration_s,
        "memory_mb": run.memory_mb,
        "model_mb": round((run.artifact_bytes or 0) / 1024**2, 1),
    }


def publish(db: Session, algorithm: str) -> None:
    config = db.scalars(
        select(AlgorithmConfig.id)
        .where(AlgorithmConfig.algorithm == algorithm)
        .order_by(AlgorithmConfig.version.desc())
        .limit(1)
    ).one()
    configs.publish(db, config, _developer(db))


# The requests


@dataclass(frozen=True)
class Answer:
    ms: float
    status: int  # 0: no answer in time, or no connection
    algorithm: str | None


def ask(url: str, token: str) -> Answer:
    request = urllib.request.Request(url, headers={"Cookie": f"{cookie_name()}={token}"})  # noqa: S310 (our own URL)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
            body = json.load(response)
            status = response.status
    except urllib.error.HTTPError as exc:
        return Answer((time.perf_counter() - started) * 1000, exc.code, None)
    except (OSError, ValueError):
        return Answer((time.perf_counter() - started) * 1000, 0, None)
    return Answer((time.perf_counter() - started) * 1000, status, body.get("algorithm"))


def percentile(values: Sequence[float], share: float) -> float:
    """Between the two nearest values, as numpy does by default."""
    return float(np.percentile(values, share * 100))


@dataclass(frozen=True)
class Measure:
    kind: str
    workers: int
    algorithm: str
    concurrency: int
    requests: int
    p50_ms: float
    p95_ms: float
    max_ms: float
    errors: int  # every failed request counts, and its time too
    from_model: float  # share of the lists made by the algorithm published, not by the fallback
    per_second: float


def measure(
    urls: Sequence[str],
    tokens: Sequence[str],
    concurrency: int,
    count: int,
    *,
    workers: int,
    algorithm: str,
    send: Callable[[str, str], Answer] = ask,
) -> Measure:
    jobs = [(urls[i % len(urls)], tokens[i % len(tokens)]) for i in range(count)]
    started = time.perf_counter()
    with ThreadPoolExecutor(concurrency) as pool:
        answers = list(pool.map(lambda job: send(*job), jobs))
    elapsed = time.perf_counter() - started
    times = [answer.ms for answer in answers]
    succeeded = [answer for answer in answers if answer.status == 200]
    return Measure(
        kind="lists",
        workers=workers,
        algorithm=algorithm,
        concurrency=concurrency,
        requests=count,
        p50_ms=round(percentile(times, 0.5), 1),
        p95_ms=round(percentile(times, 0.95), 1),
        max_ms=round(max(times), 1),
        errors=count - len(succeeded),
        from_model=round(
            sum(answer.algorithm == algorithm for answer in succeeded) / max(len(succeeded), 1), 3
        ),
        per_second=round(count / elapsed, 1),
    )


def warm(url: str, tokens: Sequence[str], algorithm: str, workers: int) -> None:
    """Every API process loads the model at its first list, in the background: wait for it."""
    deadline = time.monotonic() + 180
    previous = -1.0
    while time.monotonic() < deadline:
        found = measure(
            [url], tokens[: 8 * workers], 4, 8 * workers, workers=0, algorithm=algorithm
        )
        if found.errors == 0 and found.from_model == previous:
            return
        previous = found.from_model
        time.sleep(2)


def run(db: Session, base: str, workers: int) -> Iterable[Measure]:
    tokens = sessions(db, LEARNERS)
    mine = f"{base}/api/v1/recommendations"
    for algorithm in ALGORITHMS:
        publish(db, algorithm)
        print(f"{workers} processes: {algorithm}", file=sys.stderr, flush=True)
        warm(mine, tokens, algorithm, workers)
        for level in LEVELS:
            yield measure([mine], tokens, level, REQUESTS, workers=workers, algorithm=algorithm)
    pages = [f"{base}/api/v1/contents/{id_}/similar" for id_ in contents(db, REQUESTS)]
    print(f"{workers} processes: {SIMILAR}", file=sys.stderr, flush=True)
    measure(pages[:40], tokens, 4, 40, workers=workers, algorithm=SIMILAR)  # indexes are made
    for level in LEVELS:
        yield measure(pages, tokens, level, REQUESTS, workers=workers, algorithm=SIMILAR)


# The report


def report(lines: Iterable[str]) -> str:
    records = [json.loads(line) for line in lines if line.strip()]
    trainings = [r for r in records if r["kind"] == "training"]
    data = next(r for r in records if r["kind"] == "data")
    memory = {r["workers"]: r["mb"] for r in records if r["kind"] == "memory"}
    lists = [Measure(**r) for r in records if r["kind"] == "lists"]
    by_workers: dict[int, list[Measure]] = defaultdict(list)
    for found in lists:
        by_workers[found.workers].append(found)
    worst = {
        (workers, level): max(found.p95_ms for found in measures if found.concurrency == level)
        for workers, measures in by_workers.items()
        for level in {found.concurrency for found in measures}
    }
    out = [
        "# Load test",
        "",
        "Made by `scripts/load-test.sh`. Do not edit: run it again.",
        "",
        f"{data['users'] - 1:,} simulated learners, {data['contents']:,} contents, "
        f"{data['feedback']:,} ratings and {data['events']:,} events. The API runs the",
        "production image; each list is asked over HTTP by another learner, logged in. "
        f"{REQUESTS} requests for each",
        "number of requests at once. The client and the database run on the same computer, and",
        "take some of its time too.",
        "",
        "## Lists under 300 ms?",
        "",
        "The slowest of these lists, by p95:",
        "",
        f"| API processes | {' | '.join(f'{level} at once' for level in LEVELS)} | Memory |",
        f"| --- | {'--- | ' * len(LEVELS)}--- |",
    ]
    for workers in sorted(by_workers):
        cells = []
        for level in LEVELS:
            slowest = worst.get((workers, level))
            verdict = "" if slowest is None else ": yes" if slowest < TARGET_MS else ": **no**"
            cells.append("" if slowest is None else f"{slowest:,.0f} ms{verdict}")
        cells.append(f"{memory[workers]:,.0f} MB" if workers in memory else "")
        out.append(f"| {workers} | {' | '.join(cells)} |")
    for workers in sorted(by_workers):
        out += [
            "",
            f"## {workers} API process{'es' if workers > 1 else ''}",
            "",
            "| List | At once | p50 | p95 | Max | Errors | From the algorithm | Lists per second |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for found in by_workers[workers]:
            p95 = f"{found.p95_ms:,.0f} ms"
            own = "" if found.algorithm == SIMILAR else f"{found.from_model:.0%}"
            out.append(
                f"| {found.algorithm} | {found.concurrency} | {found.p50_ms:,.0f} ms | "
                f"{p95 if found.p95_ms < TARGET_MS else f'**{p95}**'} | {found.max_ms:,.0f} ms | "
                f"{found.errors} | {own} | {found.per_second:,.1f} |"
            )
    out += [
        "",
        "## Training",
        "",
        "| Algorithm | Time | Memory | Model |",
        "| --- | --- | --- | --- |",
        *(
            f"| {t['algorithm']} | {t['duration_s']:,.0f} s | {t['memory_mb']:,} MB | "
            f"{t['model_mb']} MB |"
            for t in trainings
        ),
        "",
        "## How to read it",
        "",
        "- **p95**: 95% of the lists took less. In bold: above the 300 ms of the specification.",
        "  A failed request counts with the time it took; **Errors** says how many failed.",
        "- **From the algorithm**: the share of lists that the published algorithm made, at least",
        "  in part. The others came from Popularity, the fallback.",
        f"- **{SIMILAR}** does not depend on the published algorithm.",
        "- Memory of the API: all its processes, after the measures, as `docker stats` gives it.",
        "",
    ]
    return "\n".join(out)


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="loadtest", description="Time lists at the target size.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fill")
    commands.add_parser("train")
    running = commands.add_parser("run")
    running.add_argument("--workers", type=int, required=True, help="API processes, for the report")
    running.add_argument("--base", default="http://api:8000")
    commands.add_parser("report")
    args = parser.parse_args(arguments)
    if args.command == "report":
        print(report(sys.stdin), end="")
        return
    with Session(get_engine()) as db:
        if args.command == "fill":
            try:
                print(json.dumps({"kind": "data", **fill(db, **TARGET)}))
            except NotEmpty as exc:
                sys.exit(str(exc))
        elif args.command == "train":
            for algorithm in ALGORITHMS:
                print(f"training {algorithm}", file=sys.stderr, flush=True)
                print(json.dumps(train(db, algorithm)), flush=True)
        else:
            for found in run(db, args.base, args.workers):
                print(json.dumps(asdict(found)), flush=True)


if __name__ == "__main__":
    main()
