import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, inspect, select, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from app import seed as seed_module
from app.config import get_settings
from app.database import get_engine
from app.models import Base, Role, User
from app.seed import SeedSettings, seed

PASSWORDS = {
    "learner_password": "learner-secret-1",
    "admin_password": "admin-secret-12",
    "developer_password": "developer-secret",
}


def _tables() -> list[str]:
    return inspect(get_engine()).get_table_names()


def test_migrations_go_down_and_up(alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    assert _tables() == ["alembic_version"]
    command.upgrade(alembic_config, "head")
    assert "users" in _tables()


def test_models_match_the_migrations(alembic_config: Config) -> None:
    command.check(alembic_config)


def test_new_user_gets_the_defaults(session: Session) -> None:
    user = User(email="ada@example.com", password_hash="x")
    session.add(user)
    session.commit()
    assert user.role is Role.LEARNER
    assert user.interests == []
    assert user.consent_at is None
    assert user.created_at.tzinfo is not None


def test_a_printed_user_shows_no_email_or_hash() -> None:
    # This id contains "ada", as random ones sometimes do (BUG-004).
    user = User(
        id=uuid.UUID("aeff35ae-a374-4ffc-ada4-1ada034378a6"),
        email="ada@example.com",
        password_hash="secret-hash",
        role=Role.LEARNER,
    )
    assert str(user.id) in repr(user)
    assert "ada@example.com" not in repr(user)
    assert "secret-hash" not in repr(user)


def test_email_is_unique_ignoring_case(session: Session) -> None:
    session.add(User(email="ada@example.com", password_hash="x"))
    session.commit()
    session.add(User(email="ADA@example.com", password_hash="x"))
    with pytest.raises(IntegrityError, match="uq_users_email_lower"):
        session.commit()


def test_database_refuses_an_unknown_role(session: Session) -> None:
    # Raw SQL, to bypass the check made in Python.
    statement = "INSERT INTO users (email, password_hash, role) VALUES ('a@b.c', 'x', 'owner')"
    with pytest.raises((IntegrityError, DataError), match="ck_users_role"):
        session.connection().exec_driver_sql(statement)


def test_seed_creates_one_account_per_role_once(session: Session) -> None:
    settings = SeedSettings.model_validate(PASSWORDS)
    assert seed(session, settings) == 3
    assert seed(session, settings) == 0
    users = session.scalars(select(User)).all()
    assert sorted(user.role for user in users) == sorted(Role)


def test_seed_stores_only_argon2_hashes(session: Session) -> None:
    seed(session, SeedSettings.model_validate(PASSWORDS))
    hashes = session.scalars(select(User.password_hash)).all()
    assert len(set(hashes)) == 3
    for stored in hashes:
        assert stored.startswith("$argon2id$")
        assert not any(password in stored for password in PASSWORDS.values())


def test_seed_refuses_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(SystemExit, match="production"):
        seed_module.main()


def test_seed_refuses_short_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEED_LEARNER_PASSWORD", "short")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", PASSWORDS["admin_password"])
    monkeypatch.setenv("SEED_DEVELOPER_PASSWORD", PASSWORDS["developer_password"])
    with pytest.raises(SystemExit, match="SEED_LEARNER_PASSWORD") as error:
        seed_module.main()
    assert "SEED_ADMIN_PASSWORD" not in str(error.value)


def _constraint_names(connection: Connection, schema: str) -> set[tuple[str, str]]:
    rows = connection.execute(
        text(
            "SELECT c.relname, k.conname FROM pg_constraint k "
            "JOIN pg_class c ON c.oid = k.conrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = :schema AND c.relname <> 'alembic_version'"
        ),
        {"schema": schema},
    )
    return {(table, name) for table, name in rows}


def test_constraint_names_match_the_models() -> None:
    """Alembic's model check ignores check constraints, so names are compared here (BUG-003)."""
    with get_engine().connect() as connection:
        transaction = connection.begin()
        connection.execute(text("CREATE SCHEMA from_models"))
        models = connection.execution_options(schema_translate_map={None: "from_models"})
        Base.metadata.create_all(models)
        from_models = _constraint_names(connection, "from_models")
        from_migrations = _constraint_names(connection, "public")
        transaction.rollback()
    assert from_migrations == from_models
    # Doubled names look like ck_contents_ck_contents_file.
    assert not [name for _, name in from_migrations if "_ck_" in name]
