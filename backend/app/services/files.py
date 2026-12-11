"""Content files: checked while they arrive, stored under names chosen by the server."""

import logging
import uuid
from dataclasses import dataclass
from typing import IO

from app.config import get_settings
from app.models import ContentType
from app.storage import get_s3

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FileKind:
    extension: str
    mime: str
    noun: str

    def matches(self, head: bytes) -> bool:
        if self.extension == "pdf":
            return head.startswith(b"%PDF-")
        # An MP4 starts with a box: 4 bytes of size, then "ftyp".
        return len(head) >= 12 and head[4:8] == b"ftyp" and int.from_bytes(head[:4]) >= 8


KINDS = {
    ContentType.VIDEO: FileKind("mp4", "video/mp4", "an MP4 video"),
    ContentType.PDF: FileKind("pdf", "application/pdf", "a PDF document"),
}


class FileRefused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def max_bytes(content_type: ContentType) -> int:
    settings = get_settings()
    return settings.max_video_bytes if content_type == ContentType.VIDEO else settings.max_pdf_bytes


def check_head(content_type: ContentType, head: bytes) -> None:
    kind = KINDS[content_type]
    if not kind.matches(head):
        raise FileRefused(415, f"This file is not {kind.noun}.")


def too_large(content_type: ContentType) -> FileRefused:
    limit_mb = max_bytes(content_type) // (1024 * 1024)
    return FileRefused(413, f"This file is larger than the {limit_mb} MB limit.")


def upload(content_id: uuid.UUID, content_type: ContentType, file: IO[bytes]) -> str:
    """Store the file and return its key. The name never comes from the client."""
    kind = KINDS[content_type]
    key = f"contents/{content_id}/{uuid.uuid4().hex}.{kind.extension}"
    file.seek(0)
    get_s3().upload_fileobj(
        file, get_settings().s3_bucket, key, ExtraArgs={"ContentType": kind.mime}
    )
    return key


def remove(key: str | None) -> None:
    """Best effort: a file left behind costs space, not correctness."""
    if key is None:
        return
    try:
        get_s3().delete_object(Bucket=get_settings().s3_bucket, Key=key)
    except Exception:
        logger.exception("file not deleted", extra={"file_key": key})
