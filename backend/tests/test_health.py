"""These tests use the real PostgreSQL, Redis and storage of the Compose stack."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import health
from app.storage import ensure_bucket, get_s3


def test_live(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_all_services_respond(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": True, "redis": True, "storage": True},
    }


@pytest.mark.parametrize("name", ["database", "redis", "storage"])
def test_not_ready_when_one_service_fails(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    def fail() -> None:
        raise ConnectionError("secret-host refused")

    monkeypatch.setattr(health, f"check_{name}", fail)
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    checks = response.json()["checks"]
    assert [key for key, ok in checks.items() if not ok] == [name]
    assert "secret-host" not in response.text


def test_live_does_not_depend_on_services(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise ConnectionError

    monkeypatch.setattr(health, "check_database", fail)
    assert client.get("/api/v1/health/live").status_code == 200


def test_bucket_is_created_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    bucket = f"test-{uuid.uuid4().hex}"
    monkeypatch.setattr(get_settings(), "s3_bucket", bucket)
    try:
        ensure_bucket()
        ensure_bucket()  # a second call is harmless
        get_s3().head_bucket(Bucket=bucket)
    finally:
        get_s3().delete_bucket(Bucket=bucket)
