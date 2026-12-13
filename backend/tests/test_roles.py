import re
import uuid
from collections.abc import Callable

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app import set_role as set_role_module
from app.database import get_db
from app.dependencies import cookie_name
from app.main import create_app
from app.models import AuditEntry, Role, User
from app.routers import admin
from app.services import audit, auth, users

AUDIT_LOG = "/api/v1/admin/audit-log"
ADMIN = {Role.ADMIN}
STAFF = {Role.ADMIN, Role.DEVELOPER}

# Who may call each admin route. A new route must be added here, or the test below fails.
CONTENTS = "/api/v1/admin/contents"
CONTENT = f"{CONTENTS}/{{content_id}}"
ALLOWED_ROLES: dict[tuple[str, str], set[Role]] = {
    ("get", AUDIT_LOG): ADMIN,
    ("post", "/api/v1/admin/users/search"): ADMIN,
    ("put", "/api/v1/admin/users/{user_id}/role"): ADMIN,
    ("get", "/api/v1/admin/algorithms"): STAFF,
    ("post", "/api/v1/admin/configs"): STAFF,
    ("post", "/api/v1/admin/configs/{config_id}/train"): STAFF,
    ("post", "/api/v1/admin/configs/{config_id}/publish"): ADMIN,
    ("get", "/api/v1/admin/model-runs"): STAFF,
    ("post", "/api/v1/admin/evaluations"): STAFF,
    ("get", "/api/v1/admin/evaluations/{evaluation_id}"): STAFF,
    ("get", CONTENTS): ADMIN,
    ("post", CONTENTS): ADMIN,
    ("get", CONTENT): ADMIN,
    ("put", CONTENT): ADMIN,
    ("delete", CONTENT): ADMIN,
    ("put", f"{CONTENT}/file"): ADMIN,
    ("post", f"{CONTENT}/publish"): ADMIN,
    ("post", f"{CONTENT}/hide"): ADMIN,
}


def make_user(session: Session, role: Role) -> User:
    user = User(email=f"{uuid.uuid4()}@example.com", password_hash="x", role=role)
    session.add(user)
    session.commit()
    return user


def log_in(client: TestClient, session: Session, user: User) -> dict[str, str]:
    """Start a session and return the headers to send with a change."""
    token = auth._start_session(session, user)
    session.commit()
    client.cookies.clear()
    client.cookies.set(cookie_name(), token)
    return {"x-csrf-token": auth.csrf_token(token)}


def admin_routes(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method, path)
        for path, methods in app.openapi()["paths"].items()
        if "/admin" in path
        for method in methods
    }


def call(client: TestClient, route: tuple[str, str], headers: dict[str, str]) -> int:
    method, path = route
    url = re.sub(r"\{\w+\}", str(uuid.uuid4()), path)
    return client.request(method, url, headers=headers).status_code


def access_errors(client: TestClient, session: Session, app: FastAPI) -> list[str]:
    errors = []
    for route in sorted(admin_routes(app)):
        if route not in ALLOWED_ROLES:
            errors.append(f"{route}: not listed in ALLOWED_ROLES")
        allowed = ALLOWED_ROLES.get(route, ADMIN)
        client.cookies.clear()
        if (status := call(client, route, {})) != 401:
            errors.append(f"{route}: {status} without a session")
        for role in Role:
            status = call(client, route, log_in(client, session, make_user(session, role)))
            if (status not in (401, 403)) != (role in allowed):
                errors.append(f"{route}: {status} for {role}")
    return errors


def test_every_admin_route_checks_the_role(client: TestClient, session: Session) -> None:
    app = create_app()
    assert admin_routes(app) == set(ALLOWED_ROLES)
    assert access_errors(client, session, app) == []


def test_the_check_above_detects_an_open_route(session: Session) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: session

    @app.get("/api/v1/admin/open")
    def open_route() -> str:
        return "oops"

    client = TestClient(app, base_url="https://testserver")
    errors = access_errors(client, session, app)
    assert any("not listed" in error for error in errors)
    assert any("200 without a session" in error for error in errors)
    assert any("200 for learner" in error for error in errors)


def test_admin_router_refuses_learners_by_default(session: Session) -> None:
    """Even a route that forgets its own check."""
    router = APIRouter()
    router.add_api_route("/forgotten", lambda: "ok", methods=["GET"])
    app = create_app()
    app.include_router(router, prefix="/api/v1/admin", dependencies=admin.router.dependencies)
    app.dependency_overrides[get_db] = lambda: session
    local = TestClient(app, base_url="https://testserver")
    statuses = {}
    for role in Role:
        log_in(local, session, make_user(session, role))
        statuses[role] = local.get("/api/v1/admin/forgotten").status_code
    assert statuses == {Role.LEARNER: 403, Role.ADMIN: 200, Role.DEVELOPER: 200}


def test_role_change_applies_to_the_next_request(client: TestClient, session: Session) -> None:
    make_user(session, Role.ADMIN)
    user = make_user(session, Role.LEARNER)
    log_in(client, session, user)
    assert client.get(AUDIT_LOG).status_code == 403
    users.change_role(session, user, Role.ADMIN, actor_id=None)
    assert client.get(AUDIT_LOG).status_code == 200
    users.change_role(session, user, Role.DEVELOPER, actor_id=None)
    assert client.get(AUDIT_LOG).status_code == 403


def test_role_change_is_recorded_without_email(session: Session) -> None:
    actor, user = make_user(session, Role.ADMIN), make_user(session, Role.LEARNER)
    assert users.change_role(session, user, Role.DEVELOPER, actor.id)
    assert not users.change_role(session, user, Role.DEVELOPER, actor.id)  # nothing to record

    entry = session.scalars(select(AuditEntry)).one()
    assert (entry.actor_id, entry.action) == (actor.id, "user.role_changed")
    assert (entry.target_type, entry.target_id) == ("user", str(user.id))
    assert entry.details == {"from": "learner", "to": "developer"}
    assert not any("@" in str(value) for value in vars(entry).values())


def test_failed_change_leaves_no_trace(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    make_user(session, Role.ADMIN)
    user = make_user(session, Role.LEARNER)

    def fail(*_: object, **__: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(audit, "record", fail)
    with pytest.raises(RuntimeError):
        users.change_role(session, user, Role.ADMIN, actor_id=None)
    session.rollback()
    session.refresh(user)
    assert user.role == Role.LEARNER


def test_last_admin_keeps_the_role(session: Session) -> None:
    first = make_user(session, Role.ADMIN)
    with pytest.raises(users.LastAdmin):
        users.change_role(session, first, Role.LEARNER, actor_id=None)
    make_user(session, Role.ADMIN)
    assert users.change_role(session, first, Role.LEARNER, actor_id=None)


@pytest.mark.parametrize(
    "statement",
    ["UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"],
)
def test_audit_entries_cannot_be_changed(session: Session, statement: str) -> None:
    audit.record(session, actor_id=None, action="test", target_type="t", target_id=1)
    with pytest.raises(DBAPIError, match="append-only"):
        session.connection().exec_driver_sql(statement)


def test_audit_log_is_read_page_by_page(client: TestClient, session: Session) -> None:
    for i in range(5):
        audit.record(session, actor_id=None, action="test", target_type="t", target_id=i)
    log_in(client, session, make_user(session, Role.ADMIN))

    seen: list[str] = []
    cursor = ""
    for _ in range(3):
        page = client.get(f"{AUDIT_LOG}?limit=2{cursor}").json()
        seen += [item["target_id"] for item in page["items"]]
        cursor = f"&before={page['next_before']}"
    assert seen == ["4", "3", "2", "1", "0"]
    assert page["next_before"] is None


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=101", "before=abc", "before=99999999999999999999"]
)
def test_audit_log_refuses_invalid_pages(client: TestClient, session: Session, query: str) -> None:
    log_in(client, session, make_user(session, Role.ADMIN))
    assert client.get(f"{AUDIT_LOG}?{query}").status_code == 422


def test_set_role_command(session: Session) -> None:
    user = make_user(session, Role.LEARNER)
    run: Callable[[Role], str] = lambda role: set_role_module.set_role(  # noqa: E731
        session, user.email.upper(), role
    )
    assert run(Role.ADMIN) == "Role changed to admin."
    assert run(Role.ADMIN) == "This account is already admin."
    with pytest.raises(SystemExit, match="last admin"):
        run(Role.LEARNER)
    with pytest.raises(SystemExit, match="No account"):
        set_role_module.set_role(session, "nobody@example.com", Role.ADMIN)
    assert session.scalars(select(AuditEntry.actor_id)).all() == [None]
