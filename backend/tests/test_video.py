import io
import re
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from botocore.exceptions import EndpointConnectionError
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, get_engine
from app.main import create_app
from app.models import Content, ContentType, Progress, Role, Status
from app.services import files, streaming
from app.storage import ensure_bucket, get_s3
from tests.test_catalog import add
from tests.test_roles import log_in, make_user

DATA = bytes(range(256)) * 40  # 10,240 bytes, each position recognisable
SIZE = len(DATA)


def store(session: Session, title: str, type_: ContentType = ContentType.VIDEO) -> Content:
    ensure_bucket()
    content = add(session, title, type_=type_)
    content.file_key = files.upload(content.id, type_, io.BytesIO(DATA))
    content.file_size_bytes = SIZE
    session.commit()
    return content


@pytest.fixture
def video(session: Session) -> Iterator[Content]:
    content = store(session, "Video")
    key = content.file_key
    yield content
    files.remove(key)


@pytest.fixture
def headers(client: TestClient, session: Session) -> dict[str, str]:
    return log_in(client, session, make_user(session, Role.LEARNER))


def link(client: TestClient, content: Content) -> str:
    response = client.get(f"/api/v1/contents/{content.id}/stream")
    assert response.status_code == 200, response.text
    return str(response.json()["url"])


# Links


@pytest.mark.usefixtures("headers")
def test_a_link_gives_the_whole_file(client: TestClient, video: Content) -> None:
    response = client.get(link(client, video))
    assert response.status_code == 200
    assert response.content == DATA
    assert response.headers["content-type"] == "video/mp4"
    assert response.headers["content-length"] == str(SIZE)
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.usefixtures("headers")
@pytest.mark.parametrize(
    ("range_", "start", "end"),
    [
        ("bytes=0-", 0, SIZE - 1),
        ("bytes=0-0", 0, 0),
        ("bytes=5000-5999", 5000, 5999),
        ("bytes=10000-999999", 10000, SIZE - 1),
        ("bytes=-100", SIZE - 100, SIZE - 1),
        ("bytes=-999999", 0, SIZE - 1),
    ],
)
def test_ranges(client: TestClient, video: Content, range_: str, start: int, end: int) -> None:
    response = client.get(link(client, video), headers={"range": range_})
    assert response.status_code == 206
    assert response.content == DATA[start : end + 1]
    assert response.headers["content-range"] == f"bytes {start}-{end}/{SIZE}"
    assert response.headers["content-length"] == str(end - start + 1)


@pytest.mark.usefixtures("headers")
@pytest.mark.parametrize("range_", [f"bytes={SIZE}-", "bytes=-0"])
def test_ranges_outside_the_file(client: TestClient, video: Content, range_: str) -> None:
    response = client.get(link(client, video), headers={"range": range_})
    assert response.status_code == 416
    assert response.headers["content-range"] == f"bytes */{SIZE}"


@pytest.mark.parametrize(
    "header", [None, "", "bytes=-", "bytes=9-3", "bytes=a-b", "items=0-5", "bytes=0-1,5-6"]
)
def test_ranges_to_ignore(header: str | None) -> None:
    assert streaming.parse_range(header, SIZE) is None


@pytest.mark.usefixtures("headers")
def test_tampered_links_are_refused(client: TestClient, session: Session, video: Content) -> None:
    url = link(client, video)
    other = add(session, "Other video")
    expires = int(re.search(r"expires=(\d+)", url).group(1))  # type: ignore[union-attr]
    for forged in (
        url.replace(f"expires={expires}", f"expires={expires + 3600}"),
        url[:-1] + ("0" if url[-1] != "0" else "1"),
        url.replace(str(video.id), str(other.id)),
        re.sub(r"signature=\w+", "signature=%C3%A9", url),
    ):
        assert client.get(forged).status_code == 403, forged
    assert client.get(url.split("?")[0]).status_code == 422
    assert client.get(url).status_code == 200


@pytest.mark.usefixtures("headers")
def test_links_expire(client: TestClient, video: Content, monkeypatch: pytest.MonkeyPatch) -> None:
    url = link(client, video)
    now = time.time()
    monkeypatch.setattr(
        "app.services.streaming.time.time", lambda: now + get_settings().file_link_seconds + 1
    )
    assert client.get(url).status_code == 403


@pytest.mark.usefixtures("headers")
def test_replacing_the_file_ends_its_links(
    client: TestClient, session: Session, video: Content
) -> None:
    url = link(client, video)
    video.file_key = f"contents/{video.id}/new.mp4"
    session.commit()
    assert client.get(url).status_code == 403


def test_a_link_needs_a_session(
    client: TestClient, video: Content, headers: dict[str, str]
) -> None:
    url = link(client, video)
    client.cookies.clear()
    assert client.get(url).status_code == 401
    assert client.get(f"/api/v1/contents/{video.id}/stream").status_code == 401


@pytest.mark.usefixtures("headers")
@pytest.mark.parametrize("status", [Status.HIDDEN, Status.DRAFT])
def test_unpublished_content_cannot_be_streamed(
    client: TestClient, session: Session, video: Content, status: Status
) -> None:
    url = link(client, video)
    video.status = status
    session.commit()
    assert client.get(url).status_code == 404  # even with a link made before
    assert client.get(f"/api/v1/contents/{video.id}/stream").status_code == 404


@pytest.mark.usefixtures("headers")
def test_storage_problems_get_a_proper_error(
    client: TestClient, video: Content, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = link(client, video)
    get_s3().delete_object(Bucket=get_settings().s3_bucket, Key=video.file_key)
    assert client.get(url).status_code == 404

    class Down:
        def get_object(self, **_: Any) -> None:
            raise EndpointConnectionError(endpoint_url="http://storage")

    monkeypatch.setattr(streaming, "get_s3", Down)
    response = client.get(url)
    assert response.status_code == 503
    assert "storage" not in response.text


def test_streaming_does_not_hold_a_database_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise about 15 people watching would block the whole application."""
    ensure_bucket()
    in_use: list[int] = []

    def chunks(*_: Any) -> Iterator[bytes]:
        in_use.append(get_engine().pool.checkedout())  # type: ignore[attr-defined]
        yield DATA

    monkeypatch.setattr(streaming, "open_part", lambda *_: chunks())
    # Real sessions from the pool, as in production, so this test cleans up after itself.
    with Session(get_engine(), expire_on_commit=False) as db:
        user = make_user(db, Role.LEARNER)
        content = add(db, "Pool")
        content.file_size_bytes = SIZE
        db.commit()
        with TestClient(create_app(), base_url="https://testserver") as local:
            assert get_db not in local.app.dependency_overrides  # type: ignore[attr-defined]
            log_in(local, db, user)
            url = link(local, content)
            db.commit()
            assert local.get(url).content == DATA
        db.delete(content)
        db.delete(user)
        db.commit()
    assert in_use == [0]


# Progress


def save(
    client: TestClient, headers: dict[str, str], content: Content, position: float, duration: float
) -> Any:
    return client.put(
        f"/api/v1/contents/{content.id}/progress",
        json={"position_s": position, "duration_s": duration},
        headers=headers,
    )


def test_progress_is_saved_and_returned(
    client: TestClient, session: Session, headers: dict[str, str]
) -> None:
    content = add(session, "Video")
    detail = f"/api/v1/contents/{content.id}"
    assert client.get(detail).json()["progress"] is None

    response = save(client, headers, content, 14.7, 36)
    assert response.status_code == 200
    assert response.json()["last_position_s"] == 14
    assert response.json()["finished"] is False
    assert client.get(detail).json()["progress"] == response.json()
    listed = client.get("/api/v1/contents").json()["items"]
    assert listed[0]["progress"] == response.json()
    assert client.get(detail).headers["cache-control"] == "no-store"


def test_finished_past_95_percent_and_stays_so(
    client: TestClient, session: Session, headers: dict[str, str]
) -> None:
    content = add(session, "Video")
    assert save(client, headers, content, 94.9, 100).json()["finished"] is False
    assert save(client, headers, content, 95, 100).json()["finished"] is True
    again = save(client, headers, content, 10, 100).json()
    assert (again["last_position_s"], again["finished"]) == (10, True)
    assert session.scalar(select(func.count()).select_from(Progress)) == 1


def test_progress_is_private(client: TestClient, session: Session) -> None:
    content = add(session, "Video")
    first = log_in(client, session, make_user(session, Role.LEARNER))
    save(client, first, content, 14, 36)
    for role in Role:
        other = log_in(client, session, make_user(session, role))
        assert client.get(f"/api/v1/contents/{content.id}").json()["progress"] is None
        assert client.get("/api/v1/contents").json()["items"][0]["progress"] is None
        save(client, other, content, 3, 36)
    positions = session.scalars(select(Progress.last_position_s).order_by(Progress.last_position_s))
    assert positions.all() == [3, 3, 3, 14]


@pytest.mark.parametrize(
    "body",
    [
        {"position_s": -1, "duration_s": 36},
        {"position_s": 40, "duration_s": 36},
        {"position_s": 1, "duration_s": 0},
        {"position_s": 1},
        {"position_s": 1, "duration_s": 36, "user_id": str(uuid.uuid4())},
    ],
)
def test_invalid_progress_is_refused(
    client: TestClient, session: Session, headers: dict[str, str], body: dict[str, Any]
) -> None:
    content = add(session, "Video")
    path = f"/api/v1/contents/{content.id}/progress"
    assert client.put(path, json=body, headers=headers).status_code == 422


def test_progress_access(client: TestClient, session: Session, headers: dict[str, str]) -> None:
    content = add(session, "Video")
    assert save(client, {}, content, 1, 36).status_code == 403  # no CSRF token
    hidden = add(session, "Hidden", status=Status.HIDDEN)
    assert save(client, headers, hidden, 1, 36).status_code == 404
    document = add(session, "Document", type_=ContentType.PDF)
    assert save(client, headers, document, 1, 36).status_code == 409
    client.cookies.clear()
    assert save(client, headers, content, 1, 36).status_code == 401


def test_deleting_an_account_or_a_content_deletes_its_progress(
    client: TestClient, session: Session
) -> None:
    count = select(func.count()).select_from(Progress)
    for target in ("user", "content"):
        user, content = make_user(session, Role.LEARNER), add(session, "Video")
        save(client, log_in(client, session, user), content, 1, 36)
        assert session.scalar(count) == 1
        session.delete(user if target == "user" else content)
        session.commit()
        assert session.scalar(count) == 0
