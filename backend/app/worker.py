"""Run with: python -m app.worker"""

from typing import Any

from rq import Worker
from rq.worker_registration import register

from app.config import get_settings
from app.logs import configure_logging
from app.queueing import get_queue, get_redis

# An idle worker reports to Redis shortly before this delay ends.
WORKER_TTL_S = 60


class ResilientWorker(Worker):
    """Restores its Redis record when it expired, for example while the computer slept.

    RQ's own heartbeat only refreshes the time, so the record would come back without its
    host name and state, and the health check would fail forever (BUG-001).
    """

    def heartbeat(self, timeout: int | None = None, pipeline: Any = None) -> None:
        if not self.connection.hexists(self.key, "hostname"):
            self.log.warning("Worker %s: record had expired; restoring it", self.name)
            # RQ stores the state apart from the rest of the record.
            record = {**self.serialize(), "state": self.get_state()}
            self.connection.hset(self.key, mapping=record)
            register(self)
        super().heartbeat(timeout, pipeline)


def create_worker() -> ResilientWorker:
    return ResilientWorker([get_queue()], connection=get_redis(), worker_ttl=WORKER_TTL_S)


if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    create_worker().work(with_scheduler=True)
