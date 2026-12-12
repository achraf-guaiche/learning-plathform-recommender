import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Content, Feedback, Role, Status
from tests.test_catalog import add
from tests.test_roles import log_in, make_user

EMPTY = {"favorite": False, "like": None, "rating": None, "not_interested": False}


@pytest.fixture
def headers(client: TestClient, session: Session) -> dict[str, str]:
    return log_in(client, session, make_user(session, Role.LEARNER))


@pytest.fixture
def content(session: Session) -> Content:
    return add(session, "Video")


def send(client: TestClient, headers: dict[str, str], content: Content, **changes: Any) -> Any:
    path = f"/api/v1/contents/{content.id}/feedback"
    return client.put(path, json=changes, headers=headers)


def test_each_choice_is_made_changed_and_removed(
    client: TestClient, headers: dict[str, str], content: Content
) -> None:
    detail = f"/api/v1/contents/{content.id}"
    assert client.get(detail).json()["feedback"] is None
    expected: dict[str, Any] = dict(EMPTY)
    # One at a time: the choices made before must stay.
    for change in (
        {"favorite": True},
        {"rating": 4},
        {"like": True},
        {"not_interested": True},
        {"rating": 2},
        {"like": False},  # a dislike replaces the like
        {"favorite": False},
        {"like": None},
        {"rating": None},
        {"not_interested": False},
    ):
        expected |= change
        response = send(client, headers, content, **change)
        assert response.status_code == 200, response.text
        assert response.json() == expected
        assert client.get(detail).json()["feedback"] == expected
        assert client.get("/api/v1/contents").json()["items"][0]["feedback"] == expected
    assert expected == EMPTY


def test_several_choices_at_once(
    client: TestClient, session: Session, headers: dict[str, str], content: Content
) -> None:
    response = send(client, headers, content, favorite=True, rating=5)
    assert response.json() == EMPTY | {"favorite": True, "rating": 5}
    send(client, headers, content, rating=5)
    assert session.scalar(select(func.count()).select_from(Feedback)) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"rating": 0},
        {"rating": 6},
        {"rating": 3.5},
        {"rating": True},
        {"rating": "3"},
        {"favorite": None},
        {"not_interested": None},
        {"like": "yes"},
        {"dislike": True},
        {"favorite": True, "user_id": str(uuid.uuid4())},
    ],
)
def test_invalid_feedback_is_refused(
    client: TestClient,
    session: Session,
    headers: dict[str, str],
    content: Content,
    body: dict[str, Any],
) -> None:
    assert send(client, headers, content, **body).status_code == 422
    assert session.scalar(select(func.count()).select_from(Feedback)) == 0


def test_the_database_refuses_other_ratings(session: Session, content: Content) -> None:
    user = make_user(session, Role.LEARNER)
    session.add(Feedback(user_id=user.id, content_id=content.id, rating=6))
    with pytest.raises(IntegrityError, match="ck_feedback_rating"):
        session.flush()


def test_feedback_is_private(client: TestClient, session: Session, content: Content) -> None:
    first = log_in(client, session, make_user(session, Role.LEARNER))
    send(client, first, content, rating=1, favorite=True)
    for role in Role:
        other = log_in(client, session, make_user(session, role))
        assert client.get(f"/api/v1/contents/{content.id}").json()["feedback"] is None
        assert client.get("/api/v1/contents").json()["items"][0]["feedback"] is None
        assert send(client, other, content, rating=5).json() == EMPTY | {"rating": 5}
    ratings = session.scalars(select(Feedback.rating).order_by(Feedback.rating))
    assert ratings.all() == [1, 5, 5, 5]


def test_feedback_access(
    client: TestClient, session: Session, headers: dict[str, str], content: Content
) -> None:
    assert send(client, {}, content, rating=3).status_code == 403  # no CSRF token
    for status in (Status.HIDDEN, Status.DRAFT):
        unpublished = add(session, f"Not published: {status}", status=status)
        assert send(client, headers, unpublished, rating=3).status_code == 404
    client.cookies.clear()
    assert send(client, headers, content, rating=3).status_code == 401


def test_deleting_an_account_or_a_content_deletes_its_feedback(
    client: TestClient, session: Session
) -> None:
    count = select(func.count()).select_from(Feedback)
    for target in ("user", "content"):
        user, content = make_user(session, Role.LEARNER), add(session, "Video")
        send(client, log_in(client, session, user), content, rating=3)
        assert session.scalar(count) == 1
        session.delete(user if target == "user" else content)
        session.commit()
        assert session.scalar(count) == 0
