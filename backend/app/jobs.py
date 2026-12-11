import logging

logger = logging.getLogger(__name__)


def ping() -> str:
    """Test job: proves that the worker runs what the API queues."""
    logger.info("ping job")
    return "pong"
