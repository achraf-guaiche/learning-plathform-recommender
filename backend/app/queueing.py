from functools import lru_cache

from redis import Redis
from rq import Queue

from app.config import get_settings

QUEUE_NAME = "default"
# Trainings have their own worker, so that they never delay an email.
TRAINING_QUEUE_NAME = "training"


@lru_cache
def get_redis() -> Redis:
    # No read timeout: the worker waits on this connection for its next job.
    return Redis.from_url(get_settings().redis_url, socket_connect_timeout=2)


def get_queue() -> Queue:
    return Queue(QUEUE_NAME, connection=get_redis())


def get_training_queue() -> Queue:
    return Queue(TRAINING_QUEUE_NAME, connection=get_redis())
