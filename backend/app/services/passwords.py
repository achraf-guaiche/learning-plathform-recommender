from functools import lru_cache
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# The library's defaults are Argon2id with the RFC 9106 low-memory settings.
_hasher = PasswordHasher()

# Each hash takes 64 MB: a burst of logins must not exhaust the memory.
_slots = BoundedSemaphore(4)


def hash_password(password: str) -> str:
    with _slots:
        return _hasher.hash(password)


@lru_cache
def _dummy_hash() -> str:
    return hash_password("no account has this password")


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Without a stored hash, spend the same time so that the answer reveals nothing."""
    reference = stored_hash or _dummy_hash()
    with _slots:
        try:
            _hasher.verify(reference, password)
        except (VerificationError, InvalidHashError):
            return False
    return stored_hash is not None


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)
