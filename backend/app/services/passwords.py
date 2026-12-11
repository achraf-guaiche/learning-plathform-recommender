from argon2 import PasswordHasher

# The library's defaults are Argon2id with the RFC 9106 low-memory settings.
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)
