import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Role
from tests.test_roles import log_in, make_user

INTERESTS = "/api/v1/auth/me/interests"


@pytest.fixture
def headers(client: TestClient, session: Session) -> dict[str, str]:
    return log_in(client, session, make_user(session, Role.LEARNER))


def test_topics_need_a_session(client: TestClient) -> None:
    assert client.get("/api/v1/topics").status_code == 401
    assert client.put(INTERESTS, json={"interests": []}).status_code == 401


def test_topics_are_listed(client: TestClient, headers: dict[str, str]) -> None:
    assert {"id": "data-science", "label": "Data science"} in client.get("/api/v1/topics").json()


def test_choosing_topics(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/v1/auth/me").json()["onboarded"] is False
    body = {"interests": ["languages", "design", "languages"]}
    response = client.put(INTERESTS, json=body, headers=headers)
    assert response.status_code == 200
    account = client.get("/api/v1/auth/me").json()
    assert account == response.json()
    assert account["interests"] == ["languages", "design"]
    assert account["onboarded"] is True


def test_skipping_is_remembered(client: TestClient, headers: dict[str, str]) -> None:
    client.put(INTERESTS, json={"interests": []}, headers=headers)
    assert client.get("/api/v1/auth/me").json()["onboarded"] is True


def test_unknown_topic_is_refused(client: TestClient, headers: dict[str, str]) -> None:
    response = client.put(INTERESTS, json={"interests": ["invented"]}, headers=headers)
    assert response.status_code == 422
    assert client.get("/api/v1/auth/me").json()["onboarded"] is False


def test_choosing_topics_needs_the_csrf_token(client: TestClient, headers: dict[str, str]) -> None:
    assert client.put(INTERESTS, json={"interests": []}).status_code == 403
