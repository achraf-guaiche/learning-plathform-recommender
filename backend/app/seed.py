"""Create one test account per role, and sample catalog entries: python -m app.seed"""

import sys
from datetime import UTC, datetime, timedelta

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import exists, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.models import Content, ContentType, Level, Role, Status, Tag, User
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


# Entries without files, to try search and filters until uploads exist (FEAT-009).
# title, type, level, language, category, tags, duration in seconds, status
SAMPLES: list[tuple[str, ContentType, Level, str, str, list[str], int | None, Status]] = [
    (
        "Introduction to Python",
        ContentType.VIDEO,
        Level.BEGINNER,
        "en",
        "computer-science",
        ["programming"],
        754,
        Status.PUBLISHED,
    ),
    (
        "Python functions and modules",
        ContentType.VIDEO,
        Level.INTERMEDIATE,
        "en",
        "computer-science",
        ["programming"],
        1210,
        Status.PUBLISHED,
    ),
    (
        "Linear algebra for machine learning",
        ContentType.PDF,
        Level.INTERMEDIATE,
        "en",
        "mathematics",
        ["mathematics", "artificial-intelligence"],
        None,
        Status.PUBLISHED,
    ),
    (
        "Introduction aux statistiques",
        ContentType.VIDEO,
        Level.BEGINNER,
        "fr",
        "mathematics",
        ["mathematics", "data-science"],
        932,
        Status.PUBLISHED,
    ),
    (
        "Écoute active en entreprise",
        ContentType.PDF,
        Level.BEGINNER,
        "fr",
        "business",
        ["business", "personal-development"],
        None,
        Status.PUBLISHED,
    ),
    (
        "Recommender systems: an overview",
        ContentType.VIDEO,
        Level.ADVANCED,
        "en",
        "computer-science",
        ["data-science", "artificial-intelligence"],
        1805,
        Status.PUBLISHED,
    ),
    (
        "HTML and CSS basics",
        ContentType.VIDEO,
        Level.BEGINNER,
        "en",
        "computer-science",
        ["web-development", "design"],
        640,
        Status.PUBLISHED,
    ),
    (
        "Histoire de l'informatique",
        ContentType.PDF,
        Level.BEGINNER,
        "fr",
        "arts-and-humanities",
        ["history", "programming"],
        None,
        Status.PUBLISHED,
    ),
    (
        "Sleep and learning",
        ContentType.VIDEO,
        Level.BEGINNER,
        "en",
        "health",
        ["health", "personal-development"],
        488,
        Status.PUBLISHED,
    ),
    (
        "Neural networks, unfinished draft",
        ContentType.VIDEO,
        Level.ADVANCED,
        "en",
        "computer-science",
        ["artificial-intelligence"],
        2100,
        Status.DRAFT,
    ),
    (
        "Old course, withdrawn",
        ContentType.PDF,
        Level.BEGINNER,
        "en",
        "business",
        ["business"],
        None,
        Status.HIDDEN,
    ),
]


def seed_catalog(session: Session) -> int:
    """Add the sample entries if the catalog is empty, and return how many."""
    if session.scalar(select(exists().select_from(Content))):
        return 0
    tags = {tag.id: tag for tag in session.scalars(select(Tag))}
    now = datetime.now(UTC)
    for days, (title, type_, level, language, category, tag_ids, duration, status) in enumerate(
        SAMPLES
    ):
        session.add(
            Content(
                title=title,
                type=type_,
                level=level,
                language=language,
                category_id=category,
                tags=[tags[t] for t in tag_ids],
                duration_s=duration,
                description=f"Sample entry for development: {title}.",
                status=status,
                published_at=now - timedelta(days=days) if status != Status.DRAFT else None,
            )
        )
    session.flush()
    return len(SAMPLES)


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
        samples = seed_catalog(session)
    print(f"{created} test accounts created, {len(Role) - created} already present")
    print(
        f"{samples} sample catalog entries created"
        if samples
        else "Catalog not empty: no samples added"
    )


if __name__ == "__main__":
    main()
