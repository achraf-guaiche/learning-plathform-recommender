"""Queue the test job and wait for its result: python -m app.enqueue_ping"""

import sys
import time

from app.jobs import ping
from app.queueing import get_queue

TIMEOUT_S = 30

if __name__ == "__main__":
    job = get_queue().enqueue(ping)
    deadline = time.monotonic() + TIMEOUT_S
    while time.monotonic() < deadline:
        status = job.get_status(refresh=True)
        if job.is_finished:
            print(f"{job.id}: {job.return_value()}")
            sys.exit(0)
        if job.is_failed:
            break
        time.sleep(0.2)
    print(f"{job.id}: {job.get_status()}")
    sys.exit(1)
