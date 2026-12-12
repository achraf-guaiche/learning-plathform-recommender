import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.dependencies import Auth, Db, no_store
from app.schemas.catalog import FileLink
from app.services import catalog, streaming
from app.services.files import KINDS

router = APIRouter(tags=["files"])


@router.get("/contents/{content_id}/stream", dependencies=[Depends(no_store)])
def get_file_link(content_id: uuid.UUID, _: Auth, db: Db) -> FileLink:
    """A link to the file, for this content only and for a few minutes."""
    content = catalog.get_published(db, content_id)
    if content is None or not content.has_file:
        raise HTTPException(404, "This content does not exist")
    query, expires = streaming.sign(content)
    return FileLink(
        url=f"/api/v1/files/{content.id}?{query}", expires_at=datetime.fromtimestamp(expires, UTC)
    )


@router.get(
    "/files/{content_id}",
    response_class=StreamingResponse,
    responses={206: {"description": "Part of the file"}, 416: {"description": "Outside the file"}},
)
def read_file(
    content_id: uuid.UUID,
    request: Request,
    _: Auth,
    db: Db,
    expires: Annotated[int, Query(ge=0, le=2**40)],
    signature: Annotated[str, Query(max_length=64)],
) -> StreamingResponse:
    """The file behind a signed link. The session is needed too: a leaked link is not enough."""
    content = catalog.get_published(db, content_id)
    if content is None or content.file_key is None or content.file_size_bytes is None:
        raise HTTPException(404, "This content does not exist")
    if not streaming.is_valid(content, expires, signature):
        raise HTTPException(403, "This link has expired or is not valid")

    size = content.file_size_bytes
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        # The browser must not guess another type, nor run anything the file contains.
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'self'",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Content-Disposition": "inline",
    }
    try:
        part = streaming.parse_range(request.headers.get("range"), size)
    except streaming.RangeNotSatisfiable:
        raise HTTPException(
            416, "This part is outside the file", {"Content-Range": f"bytes */{size}"}
        ) from None
    status = 200
    if part is None:
        part = streaming.Part(0, size - 1)
    else:
        status = 206
        headers["Content-Range"] = f"bytes {part.start}-{part.end}/{size}"
    headers["Content-Length"] = str(part.length)

    # Streaming can last as long as the video: give the database connection back first.
    key, mime = content.file_key, KINDS[content.type].mime
    db.commit()
    try:
        chunks = streaming.open_part(key, part)
    except streaming.FileMissing:
        raise HTTPException(404, "This file is missing") from None
    except streaming.StorageDown:
        raise HTTPException(503, "Temporarily unavailable. Try again later.") from None
    return StreamingResponse(chunks, status, headers, mime)
