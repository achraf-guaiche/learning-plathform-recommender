import itertools
import threading
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import Content, ContentType, Event, Progress, Role, User
from app.services import events, watched
from tests.test_catalog import add
from tests.test_events import consenting, event, send
from tests.test_roles import log_in, make_user

HISTORY = "/api/v1/me/history"


@pytest.fixture
def user(session: Session) -> User:
    return consenting(session)


@pytest.fixture
def headers(client: TestClient, session: Session, user: User) -> dict[str, str]:
    return log_in(client, session, user)


@pytest.fixture
def video(session: Session) -> Content:
    return add(session, "Video")


def beat(video: Content, start: float, end: float, duration_s: float = 100) -> dict[str, object]:
    return event("heartbeat", video, [start, end], duration_s=duration_s)


def completion(session: Session) -> float | None:
    session.expire_all()
    return session.scalars(select(Progress.completion)).one()


def completes(session: Session) -> list[Event]:
    return list(session.scalars(select(Event).where(Event.type == "complete")))


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        ([(0, 10)], 0.1),
        ([(0, 10), (10, 20)], 0.2),
        ([(0, 10), (0, 10), (5, 15)], 0.15),  # watched again
        ([(0, 5), (95, 100)], 0.1),  # skipped to the end
        ([(90, 130)], 0.1),  # never more than the video
        ([(0.1, 0.3), (0.3, 0.4)], 0.003),
    ],
)
def test_only_unique_seconds_count(
    client: TestClient,
    session: Session,
    headers: dict[str, str],
    video: Content,
    parts: list[tuple[float, float]],
    expected: float,
) -> None:
    answer = send(client, headers, *(beat(video, *part) for part in parts))
    assert answer.json()["stored"] == len(parts), answer.text
    assert completion(session) == pytest.approx(expected)


def test_order_and_duplicates_change_nothing(
    client: TestClient, session: Session, video: Content
) -> None:
    parts = [(0, 10), (30, 45), (8, 20), (40, 50)]
    for order in itertools.permutations(parts):
        headers = log_in(client, session, consenting(session))
        batches = [beat(video, *part) for part in order]
        for batch in (batches[:1], batches[1:3], batches[:3], batches[3:], batches):
            send(client, headers, *batch)
    rows = session.scalars(select(Progress)).all()
    assert len(rows) == 24
    for row in rows:
        assert row.completion == pytest.approx(0.4)
        assert list(row.watched_intervals) == [
            Range(Decimal(0), Decimal(20)),
            Range(Decimal(30), Decimal(50)),
        ]


def test_an_event_already_stored_cannot_add_time(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    first = beat(video, 0, 10)
    send(client, headers, first)
    assert send(client, headers, first | {"value": [50, 90]}).json()["duplicates"] == 1
    assert completion(session) == pytest.approx(0.1)


def test_complete_is_recorded_once(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    send(client, headers, beat(video, 0, 50), beat(video, 50, 89))
    assert completes(session) == []
    suggestion = str(uuid.uuid4())
    send(client, headers, beat(video, 89, 90) | {"recommendation_id": suggestion})
    (complete,) = completes(session)
    assert (complete.value, str(complete.recommendation_id)) == (0.9, suggestion)
    # Watching on, again, and with another duration that goes below the limit and back.
    send(client, headers, beat(video, 90, 100))
    send(client, headers, beat(video, 0, 50))
    send(client, headers, beat(video, 0, 50, duration_s=1000))
    send(client, headers, beat(video, 0, 50))
    assert len(completes(session)) == 1
    assert completion(session) == 1


def test_position_and_watched_time_do_not_disturb_each_other(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    detail = f"/api/v1/contents/{video.id}"
    send(client, headers, beat(video, 0, 10))
    assert client.get(detail).json()["progress"]["last_position_s"] == 10
    body = {"position_s": 97, "duration_s": 100}
    client.put(f"{detail}/progress", json=body, headers=headers)
    assert completion(session) == pytest.approx(0.1)
    send(client, headers, beat(video, 10, 20))
    progress = client.get(detail).json()["progress"]
    # Skipped to the end: finished for the learner, barely watched for the recommendations.
    assert (progress["last_position_s"], progress["finished"]) == (97, True)
    assert completion(session) == pytest.approx(0.2)


def test_nothing_is_measured_without_consent(
    client: TestClient, session: Session, video: Content
) -> None:
    headers = log_in(client, session, make_user(session, Role.LEARNER))
    assert send(client, headers, beat(video, 0, 10)).status_code == 403
    body = {"position_s": 50, "duration_s": 100}
    client.put(f"/api/v1/contents/{video.id}/progress", json=body, headers=headers)
    row = session.scalars(select(Progress)).one()
    assert (list(row.watched_intervals), row.duration_s, row.completion) == ([], None, None)


def test_the_history_shows_and_deletes_it(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    document = add(session, "Document", type_=ContentType.PDF)
    pages = [event("pdf_view", document, page) for page in (1, 2, 1, 10)]
    send(client, headers, beat(video, 0, 60), *pages)
    items = {item["title"]: item for item in client.get(HISTORY).json()["items"]}
    assert items["Video"]["completion"] == pytest.approx(0.6)
    assert (items["Document"]["pages_read"], items["Document"]["events"]) == (3, 4)
    assert items["Document"]["completion"] is None

    client.delete(f"{HISTORY}/{video.id}", headers=headers)
    send(client, headers, beat(video, 0, 5))
    assert completion(session) == pytest.approx(0.05)  # starts again from nothing


def test_completion_of_odd_intervals() -> None:
    parts = [Range(Decimal(0), Decimal(5)), Range(Decimal(200), Decimal(210))]
    assert watched.completion(parts, 10) == 0.5
    assert watched.completion([], 10) == 0


def test_batches_at_the_same_time_lose_nothing() -> None:
    """With real transactions, so this test cleans up after itself."""
    with Session(get_engine(), expire_on_commit=False) as db:
        user, videos = consenting(db), [add(db, "One"), add(db, "Two")]
    failures: list[Exception] = []
    start = threading.Barrier(8)

    def run(number: int) -> None:
        beats = [beat(v, number * 10, number * 10 + 10, 80) for v in videos]
        if number % 2:
            beats.reverse()
        try:
            with Session(get_engine()) as db:
                start.wait()
                events.record(db, user.id, datetime.now(UTC), beats)
        except Exception as exc:
            failures.append(exc)

    threads = [threading.Thread(target=run, args=(number,)) for number in range(8)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert failures == []
        with Session(get_engine()) as db:
            rows = db.scalars(select(Progress).where(Progress.user_id == user.id)).all()
            assert [row.completion for row in rows] == [1, 1]
            assert len(completes(db)) == 2
    finally:
        with Session(get_engine()) as db:
            db.execute(delete(User).where(User.id == user.id))
            db.execute(delete(Content).where(Content.id.in_([v.id for v in videos])))
            db.commit()
