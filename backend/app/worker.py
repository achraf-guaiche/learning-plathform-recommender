"""Run with: python -m app.worker"""

from rq import Worker

from app.config import get_settings
from app.logs import configure_logging
from app.queueing import get_queue, get_redis

# An idle worker reports to Redis shortly before this delay ends.
WORKER_TTL_S = 60

if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    Worker([get_queue()], connection=get_redis(), worker_ttl=WORKER_TTL_S).work(with_scheduler=True)
