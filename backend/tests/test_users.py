import logging
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import AuditEntry, Role, User
from app.services import audit, users
from tests.test_roles import log_in, make_user

SEARCH = "/api/v1/admin/users/search"


def account(
    session: Session, email: str, role: Role = Role.LEARNER, simulated: bool = False
) -> User:
    user = User(email=email, password_hash="!", role=role, is_simulated=simulated)
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def admin(client: TestClient, session: Session) -> User:
    user = account(session, "zoe.admin@example.com", Role.ADMIN)
    client.headers.update(log_in(client, session, user))
    return user


def found(client: TestClient, **body: object) -> list[str]:
    response = client.post(SEARCH, json=body)
    assert response.status_code == 200, response.text
    return [item["email"].split("@")[0] for item in response.json()["items"]]


def role_url(user_id: object) -> str:
    return f"/api/v1/admin/users/{user_id}/role"


def test_search_by_email_and_role(client: TestClient, session: Session, admin: User) -> None:
    account(session, "Bob_Martin@example.com", Role.DEVELOPER)
    account(session, "bobXmartin@example.com")
    account(session, "100%real@example.com")
    account(session, "simulated-1@example.com", simulated=True)

    assert found(client) == ["100%real", "Bob_Martin", "bobXmartin", "zoe.admin"]
    assert found(client, text="  BOB ") == ["Bob_Martin", "bobXmartin"]
    # These characters mean themselves.
    assert found(client, text="b_m") == ["Bob_Martin"]
    assert found(client, text="%") == ["100%real"]
    assert found(client, text="\\") == found(client, text="' OR 1=1") == []
    assert found(client, text="bob", role="learner") == ["bobXmartin"]
    assert found(client, text="simulated") == []


def test_only_what_is_needed_is_shown(client: TestClient, session: Session, admin: User) -> None:
    body = client.post(SEARCH, json={}).json()
    assert set(body["items"][0]) == {"id", "email", "role", "created_at"}


def test_page_by_page(client: TestClient, session: Session, admin: User) -> None:
    for i in range(4):
        account(session, f"a{i}@example.com")
    pages = [found(client, page=page, page_size=2) for page in (1, 2, 3, 4)]
    assert pages == [["a0", "a1"], ["a2", "a3"], ["zoe.admin"], []]
    assert client.post(SEARCH, json={"page": 4, "page_size": 2}).json()["total"] == 5


@pytest.mark.parametrize(
    "body",
    [
        {"page": 0},
        {"page": 10_001},
        {"page_size": 51},
        {"role": "owner"},
        {"text": "a" * 321},
        {"text": "a\0b"},
        {"query": "bob"},
    ],
)
def test_invalid_searches(client: TestClient, admin: User, body: dict[str, object]) -> None:
    assert client.post(SEARCH, json=body).status_code == 422


def test_change_a_role(
    client: TestClient, session: Session, admin: User, caplog: pytest.LogCaptureFixture
) -> None:
    user = account(session, "ada@example.com")
    with caplog.at_level(logging.DEBUG, "app"):
        response = client.put(role_url(user.id), json={"role": "developer"})
        found(client, text="ada@example.com")
    assert (response.status_code, response.json()["role"]) == (200, "developer")
    session.refresh(user)
    assert user.role == Role.DEVELOPER
    # Twice: nothing more to record.
    assert client.put(role_url(user.id), json={"role": "developer"}).status_code == 200
    entry = session.scalars(select(AuditEntry)).one()
    assert (entry.actor_id, entry.target_id) == (admin.id, str(user.id))
    assert entry.details == {"from": "learner", "to": "developer"}
    assert "ada@" not in "".join(str(vars(record)) for record in caplog.records)


def test_an_admin_keeps_their_own_role(client: TestClient, session: Session, admin: User) -> None:
    account(session, "other@example.com", Role.ADMIN)
    response = client.put(role_url(admin.id), json={"role": "learner"})
    assert response.status_code == 409
    assert "another admin" in response.json()["error"]["message"]
    session.refresh(admin)
    assert admin.role == Role.ADMIN


def test_accounts_that_cannot_change(client: TestClient, session: Session, admin: User) -> None:
    robot = account(session, "simulated-1@example.com", simulated=True)
    for user_id in (robot.id, uuid.uuid4()):
        assert client.put(role_url(user_id), json={"role": "admin"}).status_code == 404
    user = account(session, "ada@example.com")
    for body in ({}, {"role": "owner"}, {"role": "admin", "email": "x"}):
        assert client.put(role_url(user.id), json=body).status_code == 422
    assert client.put(role_url("abc"), json={"role": "admin"}).status_code == 422
    client.headers.pop("x-csrf-token")
    assert client.put(role_url(user.id), json={"role": "admin"}).status_code == 403


def test_someone_who_is_no_longer_admin(session: Session) -> None:
    """Their request was allowed just before another admin removed them."""
    admin, removed = make_user(session, Role.ADMIN), make_user(session, Role.ADMIN)
    users.change_role(session, removed, Role.LEARNER, admin.id)
    with pytest.raises(users.NotAdmin):
        users.change_role(session, admin, Role.LEARNER, removed.id)
    session.refresh(admin)
    assert admin.role == Role.ADMIN


def test_two_admins_remove_each_other(monkeypatch: pytest.MonkeyPatch) -> None:
    """With real transactions. One wins, and an admin remains."""
    # Entries cannot be deleted after the test.
    monkeypatch.setattr(audit, "record", lambda *_, **__: None)
    with Session(get_engine()) as db:
        ids = [make_user(db, Role.ADMIN).id for _ in range(3)]
    start = threading.Barrier(2)
    results: list[str] = []

    def remove(actor: uuid.UUID, target: uuid.UUID) -> None:
        with Session(get_engine()) as db:
            user = users.find_by_id(db, target)
            start.wait()
            try:
                users.change_role(db, user, Role.LEARNER, actor)
                results.append("changed")
            except Exception as exc:
                results.append(type(exc).__name__)

    try:
        threads = [
            threading.Thread(target=remove, args=pair)
            for pair in ((ids[0], ids[1]), (ids[1], ids[0]))
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert sorted(results) == ["NotAdmin", "changed"]
    finally:
        with Session(get_engine()) as db:
            db.execute(delete(User).where(User.id.in_(ids)))
            db.commit()
