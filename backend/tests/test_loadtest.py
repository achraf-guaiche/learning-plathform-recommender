"""The load test itself runs in its own stack: scripts/load-test.sh. Here, its parts."""

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import loadtest
from app.dependencies import cookie_name
from app.models import Content, Event, Feedback, Role, User
from app.services import auth, recommendations
from tests.test_roles import make_user

SMALL = {"learners": 40, "contents": 15, "ratings": 200, "events": 300}


def test_the_database_is_filled_at_the_size_asked(session: Session) -> None:
    counts = loadtest.fill(session, **SMALL)
    assert (counts["users"], counts["contents"], counts["events"]) == (41, 15, 300)
    # Drawn at random, doubles removed.
    assert 100 < counts["feedback"] <= 200
    assert session.scalar(select(func.count()).select_from(Event)) == 300
    ratings = session.scalars(select(Feedback.rating).distinct()).all()
    assert set(ratings) <= {1, 2, 3, 4, 5}
    texts = session.scalars(select(Content.description)).all()
    assert len(set(texts)) == 15
    assert {len(text.split()) for text in texts} == {40}
    # Only the developer is not simulated, and has no password.
    real = session.scalars(select(User).where(~User.is_simulated)).all()
    assert [(user.email, user.password_hash) for user in real] == [(loadtest.DEVELOPER, "!")]


def test_a_database_with_accounts_is_refused(session: Session) -> None:
    make_user(session, Role.LEARNER)
    with pytest.raises(loadtest.NotEmpty, match="only fills an empty one"):
        loadtest.fill(session, **SMALL)
    assert session.scalar(select(func.count()).select_from(Content)) == 0


def test_each_session_belongs_to_another_learner_with_ratings(session: Session) -> None:
    loadtest.fill(session, **SMALL)
    tokens = loadtest.sessions(session, 10)
    assert len(tokens) == 10
    users = [auth.find_user_by_session(session, token) for token in tokens]
    assert all(user is not None and user.is_simulated for user in users)
    assert len({user.id for user in users if user}) == 10
    rated = set(session.scalars(select(Feedback.user_id)))
    assert {user.id for user in users if user} <= rated


def test_an_algorithm_is_trained_then_published(session: Session) -> None:
    loadtest.fill(session, **SMALL)
    found = loadtest.train(session, "unique_learners")
    assert (found["kind"], found["algorithm"]) == ("training", "unique_learners")
    assert found["model_mb"] >= 0
    loadtest.publish(session, "unique_learners")
    (token,) = loadtest.sessions(session, 1)
    user = auth.find_user_by_session(session, token)
    assert user is not None
    shown = recommendations.for_user(session, user)
    assert (shown.algorithm, shown.version) == ("unique_learners", 1)


# The measures


def test_percentiles_by_hand() -> None:
    values = [50.0, 10.0, 40.0, 20.0, 30.0]
    assert loadtest.percentile(values, 0.5) == 30
    # Position 0.95 x 4 = 3.8: 40 plus 0.8 of the way to 50.
    assert loadtest.percentile(values, 0.95) == pytest.approx(48)


def test_failed_requests_count_with_their_time() -> None:
    def send(url: str, token: str) -> loadtest.Answer:
        number = int(token)
        if number == 0:
            return loadtest.Answer(1000, 0, None)
        if number == 1:
            return loadtest.Answer(500, 500, None)
        return loadtest.Answer(10, 200, "a" if number < 6 else "unique_learners")

    tokens = [str(i) for i in range(10)]
    found = loadtest.measure(["u"], tokens, 4, 10, workers=2, algorithm="a", send=send)
    assert (found.errors, found.requests, found.max_ms) == (2, 10, 1000)
    assert found.from_model == 0.5  # 4 of the 8 lists received
    # Sorted: eight times 10, then 500, 1000. Position 0.95 x 9 = 8.55.
    assert found.p95_ms == pytest.approx(500 + 0.55 * 500)
    assert found.p50_ms == 10


def test_every_request_is_for_another_learner() -> None:
    seen: list[tuple[str, str]] = []

    def send(url: str, token: str) -> loadtest.Answer:
        seen.append((url, token))
        return loadtest.Answer(1, 200, "a")

    tokens = [str(i) for i in range(30)]
    loadtest.measure(["x", "y"], tokens, 8, 30, workers=1, algorithm="a", send=send)
    assert sorted(token for _, token in seen) == sorted(tokens)
    assert {url for url, _ in seen} == {"x", "y"}


@pytest.fixture
def server() -> Iterator[str]:
    """Answers by path: a list, an error, or nothing in time."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/slow":
                time.sleep(0.5)
            logged_in = f"{cookie_name()}=secret" in self.headers.get("Cookie", "")
            status = 500 if self.path == "/broken" else 200 if logged_in else 401
            body = json.dumps({"algorithm": "tf_idf"}).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
        httpd.shutdown()


def test_answers_over_http(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    good = loadtest.ask(f"{server}/list", "secret")
    assert (good.status, good.algorithm) == (200, "tf_idf")
    assert good.ms > 0
    assert loadtest.ask(f"{server}/list", "wrong").status == 401
    assert loadtest.ask(f"{server}/broken", "secret").status == 500
    monkeypatch.setattr(loadtest, "TIMEOUT_S", 0.1)
    late = loadtest.ask(f"{server}/slow", "secret")
    assert (late.status, late.algorithm) == (0, None)
    assert 90 < late.ms < 400
    assert loadtest.ask("http://127.0.0.1:1/", "secret").status == 0


# The report


def line(workers: int, p95: float, concurrency: int = 32) -> str:
    return json.dumps(
        {
            "kind": "lists",
            "workers": workers,
            "algorithm": "tf_idf",
            "concurrency": concurrency,
            "requests": 320,
            "p50_ms": 50.0,
            "p95_ms": p95,
            "max_ms": 900.0,
            "errors": 3,
            "from_model": 0.95,
            "per_second": 12.5,
        }
    )


def test_the_report_says_whether_the_target_is_met() -> None:
    training = {
        "kind": "training",
        "algorithm": "tf_idf",
        "duration_s": 30.4,
        "memory_mb": 505,
        "model_mb": 4.0,
    }
    memory = json.dumps({"kind": "memory", "workers": 2, "mb": 410.6})
    data = {"kind": "data", "users": 41, "contents": 15, "feedback": 150, "events": 300}
    text = loadtest.report(
        [
            json.dumps(data),
            json.dumps(training),
            line(1, 800),
            line(2, 299),
            line(2, 5000, 8),
            line(2, 100, 8),
            memory,
            "\n",
        ]
    )
    assert "40 simulated learners, 15 contents, 150 ratings and 300 events" in text
    assert "| 1 |  |  | 800 ms: **no** |  |" in text
    assert "| 2 |  | 5,000 ms: **no** | 299 ms: yes | 411 MB |" in text
    assert "| tf_idf | 32 | 50 ms | **800 ms** | 900 ms | 3 | 95% | 12.5 |" in text
    assert "| tf_idf | 32 | 50 ms | 299 ms | 900 ms | 3 | 95% | 12.5 |" in text
    assert "| tf_idf | 30 s | 505 MB | 4.0 MB |" in text
