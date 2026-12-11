"""Exit 0 when this container's worker reported to Redis recently."""

import socket
import sys
from datetime import UTC, datetime, timedelta

from redis import Redis
from rq.worker import BaseWorker, Worker

from app.queueing import get_redis

MAX_SILENCE = timedelta(seconds=90)


def _is_alive(worker: BaseWorker) -> bool:
    if worker.hostname != socket.gethostname() or worker.last_heartbeat is None:
        return False
    heartbeat = worker.last_heartbeat
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=UTC)
    return bool(datetime.now(UTC) - heartbeat < MAX_SILENCE)


def is_healthy(connection: Redis) -> bool:
    return any(_is_alive(worker) for worker in Worker.all(connection=connection))


if __name__ == "__main__":
    sys.exit(0 if is_healthy(get_redis()) else 1)
