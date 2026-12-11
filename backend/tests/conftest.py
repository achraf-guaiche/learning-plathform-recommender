import os

# Before any app import: tests use their own database, never the development one.
TEST_DB = f"{os.environ['POSTGRES_DB'].removesuffix('_test')}_test"
DEV_DB, os.environ["POSTGRES_DB"] = os.environ["POSTGRES_DB"], TEST_DB

from collections.abc import Iterator  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import get_engine  # noqa: E402
from app.main import create_app  # noqa: E402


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


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client
