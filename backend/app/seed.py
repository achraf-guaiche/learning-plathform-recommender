"""Create one test account per role: python -m app.seed

The demo catalog is loaded separately, through the API: scripts/demo-catalog.sh
"""

import sys

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.models import Role, User
from app.services.passwords import hash_password


class SeedSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="seed_", hide_input_in_errors=True)

    learner_password: SecretStr = Field(min_length=12)
    admin_password: SecretStr = Field(min_length=12)
    developer_password: SecretStr = Field(min_length=12)


def seed(session: Session, settings: SeedSettings) -> int:
    """Add the missing accounts and return how many. Existing ones are left unchanged."""
    passwords = {
        Role.LEARNER: settings.learner_password,
        Role.ADMIN: settings.admin_password,
        Role.DEVELOPER: settings.developer_password,
    }
    created = 0
    for role, password in passwords.items():
        statement = (
            insert(User)
            .values(
                email=f"{role.value}@example.com",
                password_hash=hash_password(password.get_secret_value()),
                role=role,
            )
            .on_conflict_do_nothing(index_elements=[text("lower(email)")])
            .returning(User.id)
        )
        created += len(session.execute(statement).all())
    return created


def main() -> None:
    if get_settings().environment == "production":
        sys.exit("Refused: test accounts must not exist in production.")
    try:
        settings = SeedSettings()
    except ValidationError as exc:
        names = ", ".join(f"SEED_{str(e['loc'][-1]).upper()}" for e in exc.errors())
        sys.exit(f"Set these in .env, with at least 12 characters: {names}")
    with Session(get_engine()) as session, session.begin():
        created = seed(session, settings)
    print(f"{created} test accounts created, {len(Role) - created} already present")


if __name__ == "__main__":
    main()
