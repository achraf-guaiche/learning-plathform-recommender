import re
import smtplib
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import jobs
from app.config import get_settings
from app.dependencies import cookie_name
from app.models import PasswordResetToken, Role, User, UserSession
from app.queueing import get_queue, get_redis
from app.seed import SeedSettings, seed
from app.services import auth, passwords, rate_limit

EMAIL = "ada@example.com"
PASSWORD = "correct horse battery"
NEW_PASSWORD = "another long password"


def register(client: TestClient, email: str = EMAIL) -> Response:
    return client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})


def login(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def logout(client: TestClient, csrf: str) -> Response:
    return client.post("/api/v1/auth/logout", headers={"x-csrf-token": csrf})


def me(client: TestClient) -> Response:
    return client.get("/api/v1/auth/me")


def ask_reset(client: TestClient, email: str = EMAIL) -> Response:
    return client.post("/api/v1/auth/password-reset/request", json={"email": email})


def confirm_reset(client: TestClient, token: str) -> Response:
    return client.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "password": NEW_PASSWORD}
    )


# Accounts and sessions


def test_register_creates_a_logged_in_learner(client: TestClient, session: Session) -> None:
    response = register(client, "Ada@Example.com")
    assert response.status_code == 201
    assert response.json()["email"] == EMAIL
    assert response.json()["role"] == "learner"
    assert "password" not in response.text
    assert me(client).json() == response.json()
    assert session.scalars(select(User.password_hash)).one().startswith("$argon2id$")


def test_register_refuses_a_chosen_role(client: TestClient, session: Session) -> None:
    body = {"email": EMAIL, "password": PASSWORD, "role": "admin"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 422
    assert session.scalars(select(User)).all() == []


@pytest.mark.parametrize(
    ("email", "password"), [("not-an-email", PASSWORD), (EMAIL, "short"), (EMAIL, "x" * 129)]
)
def test_register_refuses_invalid_input(client: TestClient, email: str, password: str) -> None:
    response = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert response.status_code == 422
    assert password not in response.text


def test_register_refuses_a_used_email(client: TestClient) -> None:
    register(client)
    assert register(client, EMAIL.upper()).status_code == 409


@pytest.mark.parametrize("role", list(Role))
def test_each_seeded_role_logs_in_and_out(client: TestClient, session: Session, role: Role) -> None:
    secret = "a-seed-password"
    seed(session, SeedSettings.model_validate({f"{r.value}_password": secret for r in Role}))
    response = login(client, f"{role.value}@example.com", secret)
    assert response.status_code == 200
    assert response.json()["role"] == role.value
    assert logout(client, response.json()["csrf_token"]).status_code == 204
    assert me(client).status_code == 401


def test_logout_revokes_the_session_on_the_server(client: TestClient) -> None:
    csrf = register(client).json()["csrf_token"]
    stolen = client.cookies[cookie_name()]
    logout(client, csrf)
    client.cookies.set(cookie_name(), stolen)
    assert me(client).status_code == 401


def test_cookie_is_protected(client: TestClient) -> None:
    cookie = register(client).headers["set-cookie"].lower()
    assert cookie.startswith("__host-session=")
    for attribute in ("httponly", "secure", "samesite=lax", "path=/"):
        assert attribute in cookie
    assert "domain" not in cookie


def test_session_token_is_stored_hashed(client: TestClient, session: Session) -> None:
    register(client)
    assert session.scalars(select(UserSession.token_hash)).one() != client.cookies[cookie_name()]


def test_login_rotates_the_session(client: TestClient, session: Session) -> None:
    register(client)
    old = client.cookies[cookie_name()]
    login(client)
    assert client.cookies[cookie_name()] != old
    assert auth.find_user_by_session(session, old) is None


def test_expired_session_is_refused(client: TestClient, session: Session) -> None:
    register(client)
    session.execute(update(UserSession).values(expires_at=datetime.now(UTC)))
    assert me(client).status_code == 401


@pytest.mark.parametrize("cookie", [None, "invented"])
def test_me_needs_a_session(client: TestClient, cookie: str | None) -> None:
    if cookie:
        client.cookies.set(cookie_name(), cookie)
    assert me(client).status_code == 401


def test_auth_answers_are_not_cached(client: TestClient) -> None:
    assert register(client).headers["cache-control"] == "no-store"


def test_old_hashes_are_upgraded_at_login(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client)
    before = session.scalars(select(User.password_hash)).one()
    monkeypatch.setattr(auth, "needs_rehash", lambda _: True)
    login(client)
    assert session.scalars(select(User.password_hash)).one() != before


# No account disclosure


def test_login_failure_does_not_reveal_the_account(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client)
    verified: list[str] = []
    real = passwords._hasher.verify

    class Spy:
        def verify(self, stored: str, password: str) -> bool:
            verified.append(stored)
            return bool(real(stored, password))

    passwords._dummy_hash()
    monkeypatch.setattr(passwords, "_hasher", Spy())
    wrong = login(client, password="wrong")
    unknown = login(client, email="nobody@example.com")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert len(verified) == 2  # the same hashing cost in both cases


def test_dummy_password_never_logs_in() -> None:
    assert not passwords.verify_password(None, "no account has this password")


def test_reset_answer_does_not_reveal_the_account(client: TestClient) -> None:
    register(client)
    known, unknown = ask_reset(client), ask_reset(client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(get_queue().jobs) == 2
    assert all(EMAIL not in (job.description or "") for job in get_queue().jobs)


# CSRF


@pytest.mark.parametrize("token", [None, "wrong", "é"])
def test_csrf_token_is_required(client: TestClient, token: str | None) -> None:
    register(client)
    headers = [(b"x-csrf-token", token.encode())] if token else []
    response = client.post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 403
    assert me(client).status_code == 200


def test_csrf_token_of_another_session_is_refused(client: TestClient) -> None:
    other = register(client).json()["csrf_token"]
    login(client)
    assert logout(client, other).status_code == 403


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example"},
        {"origin": "null"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ],
)
def test_other_websites_are_refused(client: TestClient, headers: dict[str, str]) -> None:
    register(client)
    body = {"email": EMAIL, "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=body, headers=headers).status_code == 403


def test_our_website_is_accepted(client: TestClient) -> None:
    register(client)
    body = {"email": EMAIL, "password": PASSWORD}
    headers = {"origin": get_settings().public_url, "sec-fetch-site": "same-origin"}
    assert client.post("/api/v1/auth/login", json=body, headers=headers).status_code == 200


def test_form_encoded_login_is_refused(client: TestClient) -> None:
    # The only format another website can send without a preflight check.
    body = '{"email": "ada@example.com", "password": "correct horse battery"}'
    response = client.post(
        "/api/v1/auth/login", content=body, headers={"content-type": "text/plain"}
    )
    assert response.status_code == 422


# Rate limits


def test_repeated_login_is_blocked_then_allowed_again(client: TestClient) -> None:
    register(client)
    for _ in range(5):
        assert login(client, password="wrong").status_code == 401
    blocked = login(client)  # even with the right password
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 15 * 60
    assert login(client, email="other@example.com").status_code == 401

    for key in get_redis().scan_iter("rate:login-email-ip:*"):
        assert 0 < get_redis().ttl(key) <= 15 * 60
        get_redis().delete(key)  # what Redis does when the window ends
    assert login(client).status_code == 200


def test_successful_login_resets_its_counter(client: TestClient) -> None:
    register(client)
    for _ in range(3):
        for _ in range(4):
            login(client, password="wrong")
        assert login(client).status_code == 200


def test_emails_are_not_readable_in_redis(client: TestClient) -> None:
    login(client)
    assert all(b"ada" not in key for key in get_redis().scan_iter("rate:*"))


def test_repeated_registration_is_blocked(client: TestClient) -> None:
    statuses = [register(client, f"user{i}@example.com").status_code for i in range(11)]
    assert statuses == [201] * 10 + [429]


@pytest.mark.parametrize("email", [EMAIL, "nobody@example.com"])
def test_repeated_reset_is_blocked_for_any_email(client: TestClient, email: str) -> None:
    register(client)
    assert [ask_reset(client, email).status_code for _ in range(4)] == [202, 202, 202, 429]


def test_redis_outage_gives_a_clean_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise RedisConnectionError("secret-host refused")

    monkeypatch.setattr(rate_limit, "get_redis", fail)
    response = login(client)
    assert response.status_code == 503
    assert "secret-host" not in response.text


# Password reset


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    messages: list[tuple[str, str, str]] = []
    monkeypatch.setattr(auth, "send_email", lambda *message: messages.append(message))
    return messages


def reset_token(session: Session, sent: list[tuple[str, str, str]]) -> str:
    auth.send_reset_link(session, EMAIL)
    to, _, body = sent[-1]
    assert to == EMAIL
    match = re.search(rf"{re.escape(get_settings().public_url)}/reset-password#token=(\S+)", body)
    assert match
    return match[1]


def test_reset_changes_the_password_and_ends_every_session(
    client: TestClient, session: Session, sent: list[tuple[str, str, str]]
) -> None:
    register(client)
    cookie = client.cookies[cookie_name()]
    login(client)  # a first session to replace
    second = client.cookies[cookie_name()]
    token = reset_token(session, sent)

    assert confirm_reset(client, token).status_code == 204
    for old in (cookie, second):
        assert auth.find_user_by_session(session, old) is None
    assert me(client).status_code == 401
    assert login(client).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_reset_link_works_once(
    client: TestClient, session: Session, sent: list[tuple[str, str, str]]
) -> None:
    register(client)
    older, token = reset_token(session, sent), reset_token(session, sent)
    assert confirm_reset(client, token).status_code == 204
    assert confirm_reset(client, token).status_code == 400
    assert confirm_reset(client, older).status_code == 400


def test_reset_link_expires(
    client: TestClient, session: Session, sent: list[tuple[str, str, str]]
) -> None:
    register(client)
    token = reset_token(session, sent)
    stored = session.scalars(select(PasswordResetToken)).one()
    assert stored.token_hash != token
    remaining = stored.expires_at - datetime.now(UTC)
    assert timedelta(minutes=29) < remaining <= timedelta(minutes=30)

    session.execute(update(PasswordResetToken).values(expires_at=datetime.now(UTC)))
    assert confirm_reset(client, token).status_code == 400
    assert login(client).status_code == 200


def test_invented_reset_token_is_refused(client: TestClient) -> None:
    assert confirm_reset(client, "invented").status_code == 400


def test_no_email_is_sent_to_an_unknown_address(
    session: Session, sent: list[tuple[str, str, str]]
) -> None:
    auth.send_reset_link(session, "nobody@example.com")
    assert sent == []


def test_mail_failure_does_not_expose_the_address(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise smtplib.SMTPRecipientsRefused({EMAIL: (550, b"no")})

    monkeypatch.setattr(auth, "send_reset_link", fail)
    with pytest.raises(RuntimeError) as error:
        jobs.send_password_reset(EMAIL)
    assert EMAIL not in str(error.value)
    assert error.value.__suppress_context__
