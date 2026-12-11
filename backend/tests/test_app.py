import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.jobs import ping
from app.logs import JsonFormatter
from app.main import create_app


def test_ping_job() -> None:
    assert ping() == "pong"


def test_unknown_route_uses_the_error_shape(client: TestClient) -> None:
    response = client.get("/api/v1/nothing", headers={"x-request-id": "abc-123"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"
    assert response.json()["error"]["request_id"] == "abc-123"
    assert response.headers["x-request-id"] == "abc-123"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/api/v1/health/live", headers={"x-request-id": "bad id {}"})
    assert response.headers["x-request-id"] != "bad id {}"


@pytest.fixture
def app_with_test_routes() -> FastAPI:
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret detail")

    @app.get("/number")
    def number(value: int) -> int:
        return value

    return app


def test_unexpected_error_hides_its_details(app_with_test_routes: FastAPI) -> None:
    client = TestClient(app_with_test_routes, raise_server_exceptions=False)
    response = client.get("/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.json()["error"]["request_id"]
    assert "secret detail" not in response.text


def test_validation_error_does_not_repeat_the_input(app_with_test_routes: FastAPI) -> None:
    response = TestClient(app_with_test_routes).get("/number?value=hunter2")
    assert response.status_code == 422
    assert response.json()["error"]["fields"][0]["field"] == "query.value"
    assert "hunter2" not in response.text


def test_query_string_is_not_logged(
    app_with_test_routes: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="app.request"):
        TestClient(app_with_test_routes).get("/number?value=42424242")
    records = [r for r in caplog.records if r.name == "app.request"]
    assert len(records) == 1
    assert "42424242" not in JsonFormatter().format(records[0])


def test_uvicorn_access_log_stays_off() -> None:
    create_app()
    assert not logging.getLogger("uvicorn.access").isEnabledFor(logging.INFO)


def test_log_line_is_json() -> None:
    record = logging.makeLogRecord({"name": "x", "msg": "a\nb", "levelname": "INFO", "status": 200})
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "a\nb"
    assert entry["status"] == 200


def _settings(environment: str, password: str, **changes: object) -> Settings:
    return Settings.model_validate(
        {
            "environment": environment,
            "postgres_host": "h",
            "postgres_db": "d",
            "postgres_user": "u",
            "postgres_password": password,
            "redis_url": "redis://r",
            "s3_endpoint_url": "http://s",
            "s3_access_key": "real-access",
            "s3_secret_key": "real-secret",
            "public_url": "https://learn.example.com",
            **changes,
        }
    )


def test_production_refuses_placeholder_secrets() -> None:
    with pytest.raises(ValidationError, match="postgres_password") as error:
        _settings("production", "change-me-postgres")
    assert "real-secret" not in str(error.value)
    assert "input_value" not in str(error.value)


def test_production_accepts_real_secrets() -> None:
    assert _settings("production", "p@ss/word").database_url.password == "p@ss/word"


def test_production_refuses_http_and_insecure_cookies() -> None:
    with pytest.raises(ValidationError, match="https"):
        _settings("production", "real", public_url="http://learn.example.com")
    with pytest.raises(ValidationError, match="cookie_secure"):
        _settings("production", "real", cookie_secure=False)


def test_job_arguments_are_not_logged() -> None:
    record = logging.makeLogRecord({"msg": "x", "arguments": ("a@b.c",), "kwargs": {"e": "a@b.c"}})
    assert "a@b.c" not in JsonFormatter().format(record)


def test_development_accepts_placeholder_secrets() -> None:
    _settings("development", "change-me-postgres")
