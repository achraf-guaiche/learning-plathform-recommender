import logging
import uuid

from sqlalchemy.orm import Session

from app.database import get_engine
from app.services import auth, training

logger = logging.getLogger(__name__)


def ping() -> str:
    """Test job: proves that the worker runs what the API queues."""
    logger.info("ping job")
    return "pong"


def send_password_reset(email: str) -> None:
    try:
        with Session(get_engine()) as db:
            auth.send_reset_link(db, email)
    except Exception as exc:
        # Mail errors contain the address: keep only their type for the logs.
        raise RuntimeError(f"password reset email failed: {type(exc).__name__}") from None


def train_model(run_id: str) -> None:
    engine = get_engine()
    # One snapshot for all the queries that load the data.
    stable = engine.execution_options(isolation_level="REPEATABLE READ")
    with training.alive(engine, uuid.UUID(run_id)), Session(stable) as db:
        training.execute(db, uuid.UUID(run_id))
