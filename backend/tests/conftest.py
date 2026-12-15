import os

# Before any app import: tests use their own databases, never the development one.
TEST_DB = f"{os.environ['POSTGRES_DB'].removesuffix('_test')}_test"
os.environ["REDIS_URL"] = os.environ["REDIS_URL"].rsplit("/", 1)[0] + "/15"
os.environ["S3_BUCKET"] = "contents-test"
os.environ["S3_MODELS_BUCKET"] = "models-test"
DEV_DB, os.environ["POSTGRES_DB"] = os.environ["POSTGRES_DB"], TEST_DB

import hashlib  # noqa: E402
from collections.abc import Iterator  # noqa: E402

import numpy as np  # noqa: E402
import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import get_db, get_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.queueing import get_redis  # noqa: E402
from app.recommenders import encoder  # noqa: E402
from app.services import recommendations, serving, similar  # noqa: E402
from app.services.cards import cards  # noqa: E402


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config("alembic.ini")


@pytest.fixture(scope="session", autouse=True)
def test_database(alembic_config: Config) -> Iterator[None]:
    """Start from an empty database, so every run also tests the migrations."""
    settings = get_settings()
    assert settings.postgres_db.endswith("_test")
    name = sql.Identifier(settings.postgres_db)
    with psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=DEV_DB,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        autocommit=True,
    ) as connection:
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(name))
    command.upgrade(alembic_config, "head")
    yield
    get_engine().dispose()


@pytest.fixture
def session() -> Iterator[Session]:
    """A session whose changes are undone after the test, commits included."""
    with get_engine().connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as test_session:
            yield test_session
        transaction.rollback()


@pytest.fixture(autouse=True)
def empty_redis() -> None:
    """Forget rate limits and queued jobs between tests."""
    assert get_redis().connection_pool.connection_kwargs["db"] == 15
    get_redis().flushdb()


@pytest.fixture(autouse=True)
def empty_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the API keeps in memory between requests. No test depends on the speed of storage."""
    recommendations.popularity.clear()
    cards.clear()
    monkeypatch.setattr(serving, "models", serving.ModelCache())
    monkeypatch.setattr(serving, "WAIT_S", 10)
    # Another connection cannot see the data of a test: an index made in the background would be
    # empty, and could replace the one of the test (BUG-006).
    index = similar.IndexCache()
    monkeypatch.setattr(index, "_build_alone", lambda: None)
    monkeypatch.setattr(similar, "index", index)


class WordEncoder:
    """Instead of the real model, which is never downloaded by a test: only equal words compare."""

    def encode(self, text: str) -> encoder.Vector:
        total = np.full(encoder.SIZE, 0.01)
        for word in text.lower().split():
            total[hashlib.sha256(word.encode()).digest()[0]] += 1
        return np.asarray(total / np.linalg.norm(total), dtype=np.float32)


@pytest.fixture(autouse=True)
def no_text_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(encoder, "open_model", WordEncoder)
    monkeypatch.setattr(encoder, "store", encoder.MemoryStore())


@pytest.fixture
def client(session: Session) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: session
    # https: the session cookie is only sent over a secure connection.
    with TestClient(
        app, base_url="https://testserver", raise_server_exceptions=False
    ) as test_client:
        yield test_client
