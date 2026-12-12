"""Signed links to content files, and reading them from private storage in parts."""

import hashlib
import hmac
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from app.config import get_settings
from app.models import Content
from app.storage import get_s3

logger = logging.getLogger(__name__)

CHUNK = 256 * 1024
_RANGE = re.compile(r"bytes=(\d{0,15})-(\d{0,15})")


def _signature(content: Content, expires: int) -> str:
    # A key of its own, derived from the storage secret: nothing else is signed with it.
    secret = get_settings().s3_secret_key.get_secret_value().encode()
    key = hmac.new(secret, b"content-file-links", hashlib.sha256).digest()
    # The file key is included, so replacing the file ends the links to the old one.
    message = f"{content.id}\n{content.file_key}\n{expires}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def sign(content: Content) -> tuple[str, int]:
    """The query string of a link to this file, and when it expires (Unix time)."""
    expires = int(time.time()) + get_settings().file_link_seconds
    return f"expires={expires}&signature={_signature(content, expires)}", expires


def is_valid(content: Content, expires: int, signature: str) -> bool:
    expected = _signature(content, expires)
    return hmac.compare_digest(signature.encode(), expected.encode()) and expires > time.time()


@dataclass(frozen=True)
class Part:
    """First and last byte, both included."""

    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start + 1


class RangeNotSatisfiable(Exception):
    pass


def parse_range(header: str | None, size: int) -> Part | None:
    """None means the whole file: no range, or one to ignore (RFC 9110, section 14.2)."""
    match = _RANGE.fullmatch(header.strip()) if header else None
    if match is None or match.group(0) == "bytes=-":
        return None
    first, last = match.groups()
    if not first:  # the last N bytes
        if int(last) == 0:
            raise RangeNotSatisfiable
        return Part(max(0, size - int(last)), size - 1)
    start = int(first)
    if last and int(last) < start:
        return None
    if start >= size:
        raise RangeNotSatisfiable
    return Part(start, min(int(last), size - 1) if last else size - 1)


class FileMissing(Exception):
    pass


class StorageDown(Exception):
    pass


def open_part(key: str, part: Part) -> Iterator[bytes]:
    """Opened before the response starts, so that a failure still gets a proper error."""
    try:
        answer = get_s3().get_object(
            Bucket=get_settings().s3_bucket, Key=key, Range=f"bytes={part.start}-{part.end}"
        )
    except ClientError as exc:
        logger.error("file not readable", extra={"file_key": key})
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            raise FileMissing from None
        raise StorageDown from None
    except BotoCoreError as exc:
        logger.error("storage unavailable", extra={"error": type(exc).__name__})
        raise StorageDown from None
    return _chunks(answer["Body"])


def _chunks(body: Any) -> Iterator[bytes]:
    try:
        yield from body.iter_chunks(CHUNK)
    finally:
        body.close()  # also when the viewer leaves before the end
