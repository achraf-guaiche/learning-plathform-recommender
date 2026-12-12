"""Counts attempts in Redis over fixed windows."""

import hashlib
from dataclasses import dataclass

from app.queueing import get_redis


class RateLimited(Exception):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__("too many attempts")
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class Limit:
    name: str
    attempts: int
    window_s: int

    def key(self, *parts: str) -> str:
        # Hashed: emails must not be readable in Redis.
        digest = hashlib.sha256("\0".join(parts).encode()).hexdigest()
        return f"rate:{self.name}:{digest}"

    def hit(self, *parts: str) -> None:
        pipeline = get_redis().pipeline()
        key = self.key(*parts)
        pipeline.incr(key)
        pipeline.expire(key, self.window_s, nx=True)
        pipeline.ttl(key)
        count, _, ttl = pipeline.execute()
        if count > self.attempts:
            raise RateLimited(max(ttl, 1))

    def clear(self, *parts: str) -> None:
        get_redis().delete(self.key(*parts))


MINUTE, HOUR = 60, 3600

# The strict limit is per email and address together, so that a stranger
# cannot easily lock someone else out of their account.
LOGIN_EMAIL_IP = Limit("login-email-ip", 5, 15 * MINUTE)
LOGIN_EMAIL = Limit("login-email", 50, 15 * MINUTE)
LOGIN_IP = Limit("login-ip", 50, 15 * MINUTE)
REGISTER_IP = Limit("register-ip", 10, HOUR)
# A tab sends about 7 batches a minute.
EVENTS = Limit("events", 60, MINUTE)
DELETE_ACCOUNT = Limit("delete-account", 5, 15 * MINUTE)
RESET_EMAIL = Limit("reset-email", 3, HOUR)
RESET_IP = Limit("reset-ip", 10, HOUR)
RESET_CONFIRM_IP = Limit("reset-confirm-ip", 20, 15 * MINUTE)
