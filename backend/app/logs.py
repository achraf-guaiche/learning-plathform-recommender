"""JSON logs on stdout, one object per line."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

from rq import get_current_job

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

_STANDARD_FIELDS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "color_message"}

# RQ attaches the arguments of failed jobs, which can contain personal data.
_PRIVATE_FIELDS = {"arguments", "args", "kwargs"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        if job := get_current_job():
            entry["job_id"] = job.id
        # Anything passed through `extra=` becomes a field of its own.
        entry.update(
            {k: v for k, v in vars(record).items() if k not in _STANDARD_FIELDS | _PRIVATE_FIELDS}
        )
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # It prints query strings, so search text; RequestLogMiddleware replaces it.
    logging.getLogger("uvicorn.access").disabled = True
