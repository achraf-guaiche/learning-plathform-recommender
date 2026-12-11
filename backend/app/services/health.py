import asyncio
import logging
from collections.abc import Callable

from sqlalchemy import text

from app.config import get_settings
from app.database import get_engine
from app.queueing import get_redis
from app.schemas.health import Checks, Readiness
from app.storage import get_s3

logger = logging.getLogger(__name__)


def check_database() -> None:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))


def check_redis() -> None:
    get_redis().ping()


def check_storage() -> None:
    get_s3().head_bucket(Bucket=get_settings().s3_bucket)


def _passes(name: str, check: Callable[[], None]) -> bool:
    try:
        check()
    except Exception as exc:  # any failure means "not ready"
        # Only the type: connection errors can contain addresses and user names.
        logger.warning("readiness check failed", extra={"check": name, "error": type(exc).__name__})
        return False
    return True


async def readiness() -> Readiness:
    database, redis, storage = await asyncio.gather(
        asyncio.to_thread(_passes, "database", check_database),
        asyncio.to_thread(_passes, "redis", check_redis),
        asyncio.to_thread(_passes, "storage", check_storage),
    )
    ready = database and redis and storage
    return Readiness(
        status="ready" if ready else "unavailable",
        checks=Checks(database=database, redis=redis, storage=storage),
    )
