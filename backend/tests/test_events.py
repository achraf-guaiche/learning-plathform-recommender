import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Content, ContentType, Event, EventType, Role, Status, User
from tests.test_catalog import add
from tests.test_roles import log_in, make_user

BATCH = "/api/v1/events/batch"
VISIT = str(uuid.uuid4())


def consenting(session: Session) -> User:
    user = make_user(session, Role.LEARNER)
    user.consent_at = user.consent_answered_at = datetime.now(UTC)
    session.commit()
    return user


@pytest.fixture
def user(session: Session) -> User:
    return consenting(session)


@pytest.fixture
def headers(client: TestClient, session: Session, user: User) -> dict[str, str]:
    return log_in(client, session, user)


@pytest.fixture
def video(session: Session) -> Content:
    return add(session, "Video")


def event(type_: str, content: Content | None, value: Any = None, **rest: Any) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "session_id": VISIT,
        "type": type_,
        "content_id": str(content.id) if content else None,
        "value": value,
        "occurred_at": datetime.now(UTC).isoformat(),
        **({"duration_s": 100} if type_ == "heartbeat" else {}),
        **rest,
    }


def send(
    client: TestClient, headers: dict[str, str], *events: Any, sent_at: datetime | None = None
) -> Any:
    body = {"sent_at": (sent_at or datetime.now(UTC)).isoformat(), "events": list(events)}
    return client.post(BATCH, json=body, headers=headers)


def count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Event)) or 0


def test_every_type_is_stored(
    client: TestClient, session: Session, headers: dict[str, str], user: User, video: Content
) -> None:
    suggestion = str(uuid.uuid4())
    events = [
        event("impression", video, 3, recommendation_id=suggestion),
        event("click", video, 3, recommendation_id=suggestion),
        event("open", video, recommendation_id=suggestion),
        event("play", video, 0),
        event("heartbeat", video, [0, 10.5]),
        event("seek", video, 30.2),
        event("pause", video, 31),
        event("favorite", video, True),
        event("like", video, True),
        event("dislike", video, False),
        event("not_interested", video, True),
        event("search", None, "  python  "),
        event("pdf_view", add(session, "Document", type_=ContentType.PDF), 3),
    ]
    # The server makes "complete" itself.
    assert {e["type"] for e in events} == set(EventType) - {EventType.COMPLETE}
    response = send(client, headers, *events)
    assert response.status_code == 200, response.text
    assert response.json() == {"stored": 13, "duplicates": 0, "refused": []}

    stored = {e.type: e for e in session.scalars(select(Event))}
    assert {e.user_id for e in stored.values()} == {user.id}
    assert stored["heartbeat"].value == [0, 10.5]
    assert stored["search"].value == "python"
    assert stored["search"].content_id is None
    assert stored["like"].value is True
    assert stored["impression"].value == stored["click"].value == 3
    assert str(stored["open"].recommendation_id) == suggestion
    assert str(stored["open"].session_id) == VISIT


def test_a_batch_sent_again_is_stored_once(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    first, second = event("play", video, 0), event("pause", video, 5)
    assert send(client, headers, first).json()["stored"] == 1
    again = send(client, headers, first, second, second).json()
    assert again == {"stored": 1, "duplicates": 2, "refused": []}
    assert count(session) == 2


def test_an_event_of_someone_else_cannot_be_replaced(
    client: TestClient, session: Session, headers: dict[str, str], user: User, video: Content
) -> None:
    mine = event("play", video, 1)
    send(client, headers, mine)
    other = log_in(client, session, consenting(session))
    assert send(client, other, mine | {"value": 99}).json()["stored"] == 0
    stored = session.scalars(select(Event)).one()
    assert (stored.user_id, stored.value) == (user.id, 1)


def test_nothing_is_stored_without_consent(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    consent = "/api/v1/auth/me/consent"
    unasked = log_in(client, session, make_user(session, Role.LEARNER))
    assert send(client, unasked, event("open", video)).status_code == 403
    for allow, status in ((False, 403), (True, 200), (False, 403)):
        client.put(consent, json={"allow": allow}, headers=unasked)
        assert send(client, unasked, event("open", video)).status_code == status
    assert count(session) == 1


def test_invalid_events_do_not_lose_the_others(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    document = add(session, "Document", type_=ContentType.PDF)
    hidden = add(session, "Hidden", status=Status.HIDDEN)
    cases: list[tuple[Any, str]] = [
        ("not an event", "invalid"),
        (event("dance", video), "invalid"),
        (event("play", video), "invalid"),
        (event("impression", video, 1), "invalid"),  # from which recommendation?
        (event("click", video, 0, recommendation_id=VISIT), "invalid"),
        (event("play", video, -1), "invalid"),
        (event("play", None, 1), "invalid"),
        (event("play", document, 1), "invalid"),
        (event("heartbeat", video, [10, 5]), "invalid"),
        (event("heartbeat", video, [0, 3600]), "invalid"),
        (event("heartbeat", video, [1]), "invalid"),
        (event("heartbeat", document, [0, 5]), "invalid"),
        (event("heartbeat", video, [0, 5], duration_s=0), "invalid"),
        (event("complete", video, 1), "invalid"),
        (event("pdf_view", video, 1), "invalid"),
        (event("pdf_view", document, 0), "invalid"),
        (event("pdf_view", document, 1.5), "invalid"),
        (event("like", video, "yes"), "invalid"),
        (event("open", video, 3), "invalid"),
        (event("search", video, "python"), "invalid"),
        (event("search", None, "   "), "invalid"),
        (event("search", None, "x" * 101), "invalid"),
        (event("open", video, user_id=str(uuid.uuid4())), "invalid"),
        (event("open", video, id="1"), "invalid"),
        (event("open", video, occurred_at="2026-12-12T10:00:00"), "invalid"),  # no time zone
        (event("open", hidden), "unknown_content"),
        (event("open", video, content_id=str(uuid.uuid4())), "unknown_content"),
    ]
    response = send(client, headers, event("open", video), *(c[0] for c in cases))
    assert response.status_code == 200, response.text
    assert response.json()["stored"] == 1
    expected = [{"index": i, "reason": reason} for i, (_, reason) in enumerate(cases, 1)]
    assert response.json()["refused"] == expected


def test_old_and_future_events_are_refused(
    client: TestClient, headers: dict[str, str], video: Content
) -> None:
    now = datetime.now(UTC)
    moments = [-25 * 60, -23 * 60, 0, 5, -(10**8)]  # minutes
    events = [
        event("open", video, occurred_at=(now + timedelta(minutes=m)).isoformat()) for m in moments
    ]
    result = send(client, headers, *events, sent_at=now).json()
    assert result["stored"] == 2
    assert result["refused"] == [
        {"index": 0, "reason": "too_old"},
        {"index": 3, "reason": "in_the_future"},
        {"index": 4, "reason": "too_old"},
    ]


@pytest.mark.parametrize("wrong_by", [timedelta(days=-400), timedelta(days=400)])
def test_a_wrong_clock_is_corrected(
    client: TestClient,
    session: Session,
    headers: dict[str, str],
    video: Content,
    wrong_by: timedelta,
) -> None:
    now = datetime.now(UTC)
    moment = now + wrong_by - timedelta(minutes=10)
    old = event("open", video, occurred_at=moment.isoformat())
    assert send(client, headers, old, sent_at=now + wrong_by).json()["stored"] == 1
    stored = session.scalars(select(Event.occurred_at)).one()
    assert abs(stored - (now - timedelta(minutes=10))) < timedelta(seconds=10)


def test_batch_limits(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    assert send(client, headers).status_code == 422
    assert send(client, headers, *[event("open", video)] * 51).status_code == 422
    assert send(client, {}, event("open", video)).status_code == 403  # no CSRF token
    answers = [send(client, headers, event("open", video)).status_code for _ in range(61)]
    assert set(answers[:50]) == {200}
    assert answers[-1] == 429
    client.cookies.clear()
    assert send(client, headers, event("open", video)).status_code == 401


# History


def test_events_join_the_history_and_its_deletion(
    client: TestClient, session: Session, headers: dict[str, str], video: Content
) -> None:
    other_video = add(session, "Other")
    other = consenting(session)
    other_headers = log_in(client, session, other)
    send(client, other_headers, event("open", video), event("search", None, "private"))
    headers = log_in(
        client, session, session.scalars(select(User).where(User.id != other.id)).one()
    )
    send(
        client,
        headers,
        event("open", video),
        event("play", video, 0),
        event("open", other_video),
        event("search", None, "python"),
        event("search", None, "sleep"),
    )
    history = "/api/v1/me/history"
    items = client.get(history).json()["items"]
    assert {item["title"]: item["events"] for item in items} == {"Video": 2, "Other": 1}
    searches = client.get(f"{history}/searches").json()
    assert searches["total"] == 2
    assert {item["text"] for item in searches["items"]} == {"python", "sleep"}

    assert client.delete(f"{history}/{video.id}", headers=headers).status_code == 204
    assert [i["title"] for i in client.get(history).json()["items"]] == ["Other"]
    assert client.delete(f"{history}/searches", headers=headers).status_code == 204
    assert client.get(f"{history}/searches").json()["items"] == []
    assert len(client.get(history).json()["items"]) == 1

    send(client, headers, event("search", None, "again"))
    assert client.delete(history, headers=headers).status_code == 204
    assert session.scalars(select(Event.user_id)).all() == [other.id, other.id]
