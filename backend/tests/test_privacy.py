import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select, text, update
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import AuditEntry, Content, ContentType, Feedback, Progress, Role, Status, User
from app.services import history
from app.services.passwords import hash_password
from tests.test_catalog import add
from tests.test_events import event, send
from tests.test_roles import log_in, make_user

ME = "/api/v1/auth/me"
HISTORY = "/api/v1/me/history"
PASSWORD = "a long password"


@pytest.fixture
def user(session: Session) -> User:
    return make_user(session, Role.LEARNER)


@pytest.fixture
def headers(client: TestClient, session: Session, user: User) -> dict[str, str]:
    return log_in(client, session, user)


def watch(
    client: TestClient, headers: dict[str, str], content: Content, position: int = 14
) -> None:
    path = f"/api/v1/contents/{content.id}/progress"
    body = {"position_s": position, "duration_s": 36}
    assert client.put(path, json=body, headers=headers).status_code == 200


def rate(client: TestClient, headers: dict[str, str], content: Content, rating: int = 4) -> None:
    path = f"/api/v1/contents/{content.id}/feedback"
    assert client.put(path, json={"rating": rating}, headers=headers).status_code == 200


def make_older(session: Session, content: Content, minutes: int) -> None:
    """A test is one transaction, in which now() never moves."""
    moved = func.now() - timedelta(minutes=minutes)
    for table in (Progress, Feedback):
        where = table.content_id == content.id
        session.execute(update(table).where(where).values(updated_at=moved))
    session.commit()


def titles(client: TestClient, query: str = "") -> list[str | None]:
    response = client.get(HISTORY + query)
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


# Consent


def test_nothing_is_allowed_before_an_answer(
    client: TestClient, session: Session, user: User, headers: dict[str, str]
) -> None:
    assert client.get(ME).json()["consent"] is None
    assert user.consent_at is None

    for allow in (False, True, False):
        response = client.put(f"{ME}/consent", json={"allow": allow}, headers=headers)
        assert response.status_code == 200
        assert response.json()["consent"] is allow
        assert client.get(ME).json()["consent"] is allow
        session.refresh(user)
        assert (user.consent_at is not None) is allow
        assert user.consent_answered_at is not None


def test_allowing_twice_keeps_the_first_date(
    client: TestClient, session: Session, user: User, headers: dict[str, str]
) -> None:
    client.put(f"{ME}/consent", json={"allow": True}, headers=headers)
    session.refresh(user)
    first = user.consent_at
    client.put(f"{ME}/consent", json={"allow": True}, headers=headers)
    session.refresh(user)
    assert user.consent_at == first


@pytest.mark.parametrize("body", [{}, {"allow": None}, {"allow": "yes"}, {"allow": 1}])
def test_consent_must_be_explicit(
    client: TestClient, headers: dict[str, str], body: dict[str, Any]
) -> None:
    assert client.put(f"{ME}/consent", json=body, headers=headers).status_code == 422
    assert client.get(ME).json()["consent"] is None


def test_refusing_limits_nothing_and_withdrawing_keeps_the_history(
    client: TestClient, session: Session, headers: dict[str, str]
) -> None:
    content = add(session, "Video")
    client.put(f"{ME}/consent", json={"allow": True}, headers=headers)
    watch(client, headers, content)
    client.put(f"{ME}/consent", json={"allow": False}, headers=headers)
    assert titles(client) == ["Video"]
    watch(client, headers, content, 20)
    rate(client, headers, content)
    detail = client.get(f"/api/v1/contents/{content.id}").json()
    assert detail["progress"]["last_position_s"] == 20
    assert detail["feedback"]["rating"] == 4


# History


def test_history_shows_each_content_once_latest_first(
    client: TestClient, session: Session, headers: dict[str, str]
) -> None:
    first, second = add(session, "First"), add(session, "Second", type_=ContentType.PDF)
    assert titles(client) == []
    watch(client, headers, first)
    make_older(session, first, 5)
    rate(client, headers, second)
    make_older(session, second, 2)
    assert titles(client) == ["Second", "First"]
    rate(client, headers, first, 2)
    page = client.get(HISTORY)
    assert page.headers["cache-control"] == "no-store"
    items = page.json()["items"]
    assert [item["title"] for item in items] == ["First", "Second"]
    assert items[0]["progress"]["last_position_s"] == 14
    assert items[0]["feedback"]["rating"] == 2
    assert items[1]["progress"] is None
    assert items[1]["type"] == "pdf"


def test_history_pages(client: TestClient, session: Session, headers: dict[str, str]) -> None:
    for number in range(5):
        content = add(session, f"Item {number}")
        rate(client, headers, content)
        make_older(session, content, 10 - number)
    pages = [titles(client, f"?page={page}&page_size=2") for page in (1, 2, 3)]
    assert pages == [["Item 4", "Item 3"], ["Item 2", "Item 1"], ["Item 0"]]
    assert client.get(HISTORY + "?page_size=2").json()["total"] == 5
    assert client.get(HISTORY + "?page_size=51").status_code == 422


def test_hidden_content_stays_in_the_history_without_its_title(
    client: TestClient, session: Session, headers: dict[str, str]
) -> None:
    content = add(session, "Secret new title")
    rate(client, headers, content)
    content.status = Status.HIDDEN
    session.commit()
    assert titles(client) == [None]
    assert client.delete(f"{HISTORY}/{content.id}", headers=headers).status_code == 204
    assert titles(client) == []


def test_deleting_one_item_or_everything(
    client: TestClient, session: Session, user: User, headers: dict[str, str]
) -> None:
    contents = [add(session, f"Item {number}") for number in range(3)]
    other = make_user(session, Role.LEARNER)
    other_headers = log_in(client, session, other)
    for content in contents:
        watch(client, other_headers, content)
        rate(client, other_headers, content)
    headers = log_in(client, session, user)
    for content in contents:
        watch(client, headers, content)
        rate(client, headers, content)
    for minutes, content in enumerate(reversed(contents)):
        make_older(session, content, minutes)

    assert client.delete(f"{HISTORY}/{contents[1].id}", headers=headers).status_code == 204
    assert titles(client) == ["Item 2", "Item 0"]
    detail = client.get(f"/api/v1/contents/{contents[1].id}").json()
    assert (detail["progress"], detail["feedback"]) == (None, None)
    assert client.delete(f"{HISTORY}/{uuid.uuid4()}", headers=headers).status_code == 204

    assert client.delete(HISTORY, headers=headers).status_code == 204
    assert titles(client) == []
    for table in (Progress, Feedback):
        owners = session.scalars(select(table.user_id)).all()
        assert owners == [other.id] * 3  # nothing of the other learner is touched


def test_history_access(client: TestClient, session: Session, headers: dict[str, str]) -> None:
    rate(client, headers, add(session, "Video"))
    # No CSRF token
    assert client.delete(HISTORY).status_code == 403
    assert client.put(f"{ME}/consent", json={"allow": True}).status_code == 403
    assert client.request("DELETE", ME, json={"password": PASSWORD}).status_code == 403
    assert titles(client) == ["Video"]
    client.cookies.clear()
    for method, path in (("GET", HISTORY), ("DELETE", HISTORY), ("DELETE", ME)):
        response = client.request(method, path, json={"password": PASSWORD}, headers=headers)
        assert response.status_code == 401


def tables_about_users() -> set[str]:
    inspector = inspect(get_engine())
    return {
        table
        for table in inspector.get_table_names()
        for key in inspector.get_foreign_keys(table)
        if key["referred_table"] == "users"
    }


def test_every_table_about_activity_is_in_the_history() -> None:
    """A new table must be added to the history, so that learners can see and delete it."""
    accounts = {"sessions", "password_reset_tokens"}
    # Work of the team, which only loses its author.
    team = {"algorithm_configs", "evaluation_runs"}
    # Lists of many contents: deleted with the history (tested in test_recommendations.py).
    lists = {"recommendation_logs"}
    assert tables_about_users() - accounts - team - lists == {
        table.__tablename__ for table in history.TABLES
    }


# Account deletion


@pytest.fixture
def with_password(session: Session, user: User) -> User:
    user.password_hash = hash_password(PASSWORD)
    session.commit()
    return user


def delete_me(client: TestClient, headers: dict[str, str], password: str = PASSWORD) -> int:
    response = client.request("DELETE", ME, json={"password": password}, headers=headers)
    return response.status_code


def test_deleting_the_account_leaves_nothing(
    client: TestClient, session: Session, with_password: User
) -> None:
    user_id, email = with_password.id, with_password.email
    content = add(session, "Video")
    second_device = dict(log_in(client, session, with_password))
    second_cookies = dict(client.cookies)
    headers = log_in(client, session, with_password)
    watch(client, headers, content)
    rate(client, headers, content)
    client.put(f"{ME}/consent", json={"allow": True}, headers=headers)
    assert send(client, headers, event("open", content)).json()["stored"] == 1

    response = client.request("DELETE", ME, json={"password": PASSWORD}, headers=headers)
    assert response.status_code == 204
    assert "max-age=0" in response.headers["set-cookie"].lower()
    for name, value in second_cookies.items():
        client.cookies.set(name, value)
    assert client.get(ME, headers=second_device).status_code == 401

    # Every column of every table, so that a table added later is covered too.
    for table in inspect(get_engine()).get_table_names():
        found = session.scalar(
            text(f'SELECT count(*) FROM "{table}" t WHERE t::text LIKE :id OR t::text LIKE :email'),  # noqa: S608
            {"id": f"%{user_id}%", "email": f"%{email}%"},
        )
        assert found == 0, table


def test_deleting_the_account_needs_the_password(
    client: TestClient, session: Session, with_password: User
) -> None:
    headers = log_in(client, session, with_password)
    assert delete_me(client, headers, "wrong") == 403
    assert client.request("DELETE", ME, json={}, headers=headers).status_code == 422
    for _ in range(3):
        delete_me(client, headers, "wrong")
    assert delete_me(client, headers, "wrong") == 403
    assert delete_me(client, headers) == 429  # even with the right one
    assert client.get(ME).status_code == 200


def test_the_last_admin_cannot_leave(
    client: TestClient, session: Session, with_password: User
) -> None:
    with_password.role = Role.ADMIN
    session.commit()
    headers = log_in(client, session, with_password)
    assert delete_me(client, headers) == 409
    assert client.get(ME).status_code == 200

    make_user(session, Role.ADMIN)
    user_id = with_password.id
    assert delete_me(client, headers) == 204
    entry = session.scalars(select(AuditEntry)).one()
    assert (entry.action, entry.target_id) == ("user.deleted", str(user_id))
    assert session.scalar(select(func.count()).select_from(User)) == 1
