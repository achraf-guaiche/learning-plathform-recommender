from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        hide_parameters=True,  # keeps emails and hashes out of error logs
        connect_args={"connect_timeout": 2},
    )


def get_db() -> Iterator[Session]:
    """One database session per request. Services commit explicitly."""
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
