import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sqlalchemy.orm import Session

from app import metrics
from app.database import get_db
from app.main import create_app
from app.queueing import get_queue, get_training_queue


def sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def scrape(client: TestClient) -> str:
    response = client.get("/metrics")
    assert response.status_code == 200
    return response.text


def test_requests_are_counted_by_route_template(session: Session) -> None:
    app: FastAPI = create_app()

    @app.get("/api/v1/things/{thing_id}")
    def thing(thing_id: str) -> str:
        return thing_id

    app.dependency_overrides[get_db] = lambda: session
    client = TestClient(app, base_url="https://testserver")
    labels = {"method": "GET", "route": "/api/v1/things/{thing_id}", "status": "2xx"}
    before = sample("http_request_duration_seconds_count", **labels)
    client.get("/api/v1/things/secret-id-123?q=private-search")
    client.get("/api/v1/things/another")

    assert sample("http_request_duration_seconds_count", **labels) == before + 2
    text = scrape(client)
    assert "secret-id-123" not in text
    assert "private-search" not in text


def test_prefixed_routes_keep_their_prefix(client: TestClient) -> None:
    labels = {"method": "GET", "route": "/api/v1/topics", "status": "4xx"}
    before = sample("http_request_duration_seconds_count", **labels)
    client.get("/api/v1/topics")
    assert sample("http_request_duration_seconds_count", **labels) == before + 1


def test_route_parameters_are_replaced_even_under_a_prefix(session: Session) -> None:
    from fastapi import APIRouter

    router = APIRouter(prefix="/items")

    @router.get("/{item_id}/parts/{part}")
    def part(item_id: int, part: str) -> str:
        return part

    app = create_app()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: session
    TestClient(app).get("/api/v1/items/42/parts/wheel")
    labels = {"method": "GET", "route": "/api/v1/items/{item_id}/parts/{part}", "status": "2xx"}
    assert sample("http_request_duration_seconds_count", **labels) == 1


def test_unknown_paths_share_one_label(client: TestClient) -> None:
    labels = {"method": "GET", "route": "unmatched", "status": "4xx"}
    before = sample("http_request_duration_seconds_count", **labels)
    client.get("/api/v1/does-not-exist-1")
    client.get("/api/v1/does-not-exist-2")
    assert sample("http_request_duration_seconds_count", **labels) == before + 2
    assert "does-not-exist" not in scrape(client)


def test_no_email_reaches_the_metrics(client: TestClient) -> None:
    client.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": "wrong"})
    assert "@" not in scrape(client)


def test_slow_requests_land_above_the_target_bucket() -> None:
    labels = {"method": "GET", "route": "/test-slow", "status": "2xx"}
    metrics.observe_request("GET", "/test-slow", 200, 0.31)
    assert sample("http_request_duration_seconds_bucket", **labels, le="0.3") == 0
    assert sample("http_request_duration_seconds_bucket", **labels, le="0.5") == 1


def test_queue_is_reported(client: TestClient) -> None:
    get_queue().enqueue("app.jobs.ping")
    get_training_queue().enqueue("app.jobs.ping")
    text = scrape(client)
    assert "rq_up 1.0" in text
    assert 'rq_jobs{state="queued"} 2.0' in text
    assert "rq_workers 0.0" in text  # no worker in the test database


def test_redis_outage_still_answers(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise ConnectionError("secret-host")

    monkeypatch.setattr(metrics, "get_queue", fail)
    text = scrape(client)
    assert "rq_up 0.0" in text
    assert "secret-host" not in text


def test_job_duration_is_recorded() -> None:
    labels = {"function": "app.jobs.ping", "status": "failed"}
    before = sample("rq_job_duration_seconds_count", **labels)
    metrics.observe_job("app.jobs.ping", succeeded=False, started=time.perf_counter() - 2)
    assert sample("rq_job_duration_seconds_count", **labels) == before + 1
    assert sample("rq_job_duration_seconds_bucket", **labels, le="1.0") == 0


def test_metrics_stay_out_of_the_api(client: TestClient) -> None:
    assert "/metrics" not in client.get("/api/openapi.json").json()["paths"]
    assert client.get("/api/v1/metrics").status_code == 404


def test_the_numbers_of_every_process_are_added(tmp_path: Path) -> None:
    """In processes of their own: the choice is made when the module is imported."""
    environment = {**os.environ, "PROMETHEUS_MULTIPROC_DIR": str(tmp_path)}

    def run(code: str) -> str:
        done = subprocess.run(  # noqa: S603 (our own code)
            [sys.executable, "-c", "from app import metrics\n" + code],
            env=environment,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout

    for times in (2, 3):
        run(f"for _ in range({times}): metrics.observe_request('GET', '/lists', 200, 0.31)")
    text = run("from app.routers.metrics import metrics as route\nprint(route().body.decode())")
    labels = 'method="GET",route="/lists",status="2xx"'
    assert f"http_request_duration_seconds_count{{{labels}}} 5.0" in text
    assert f'http_request_duration_seconds_bucket{{le="0.3",{labels}}} 0.0' in text
    assert f'http_request_duration_seconds_bucket{{le="0.5",{labels}}} 5.0' in text
    # Read from Redis, so reported once and not added.
    assert text.count("\nrq_up 1.0") == 1
