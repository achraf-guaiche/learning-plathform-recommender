import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuditEntry, Content, Role
from app.storage import get_s3
from tests.test_roles import log_in, make_user

ADMIN = "/api/v1/admin/contents"
CATALOG = "/api/v1/contents"

# The first bytes of real files: an MP4 starts with an "ftyp" box, a PDF with "%PDF-".
MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00\x00\x00\x08mdat" + b"v" * 4096
PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<<>>\n%%EOF\n"
EXE = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00" + b"\x00" * 64
HTML = b"<!doctype html><script>alert(1)</script>" + b" " * 64

VIDEO = {
    "type": "video",
    "title": "  Introduction to Python  ",
    "description": "First steps",
    "level": "beginner",
    "language": "en",
    "category_id": "computer-science",
    "tag_ids": ["programming", "data-science", "programming"],
    "duration_s": 754,
}
DOCUMENT = {**VIDEO, "type": "pdf", "title": "Python cheat sheet", "duration_s": None}


@pytest.fixture
def headers(client: TestClient, session: Session) -> dict[str, str]:
    return log_in(client, session, make_user(session, Role.ADMIN))


@pytest.fixture
def stored_keys(session: Session) -> Iterator[list[str]]:
    """Files created by a test, removed afterwards: the database is rolled back, storage is not."""
    yield []
    for key in session.scalars(select(Content.file_key).where(Content.file_key.is_not(None))):
        get_s3().delete_object(Bucket=get_settings().s3_bucket, Key=key)


def stored(key: str) -> bool:
    try:
        get_s3().head_object(Bucket=get_settings().s3_bucket, Key=key)
    except ClientError:
        return False
    return True


def create(client: TestClient, headers: dict[str, str], body: dict[str, Any] = VIDEO) -> Any:
    response = client.post(ADMIN, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def upload(client: TestClient, headers: dict[str, str], content_id: str, data: bytes) -> Any:
    return client.put(
        f"{ADMIN}/{content_id}/file",
        content=data,
        headers={**headers, "content-type": "application/octet-stream"},
    )


def file_key(session: Session, content_id: str) -> str | None:
    session.expire_all()
    return session.get_one(Content, uuid.UUID(content_id)).file_key


def test_create_makes_a_draft_without_file(client: TestClient, headers: dict[str, str]) -> None:
    body = create(client, headers)
    assert body["status"] == "draft"
    assert body["title"] == "Introduction to Python"
    assert [tag["id"] for tag in body["tags"]] == ["data-science", "programming"]
    assert body["has_file"] is False
    assert body["published_at"] is None
    assert "file_key" not in body
    assert client.get(f"{CATALOG}/{body['id']}").status_code == 404


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"category_id": "invented"}, "category_id"),
        ({"tag_ids": ["invented"]}, "tag_ids"),
        ({"title": "   "}, "title"),
        ({"language": "english"}, "language"),
        ({"level": "expert"}, "level"),
        ({"duration_s": -1}, "duration_s"),
        ({"status": "published"}, "status"),  # status changes only through publish and hide
        ({"file_key": "contents/other.mp4"}, "file_key"),
    ],
)
def test_invalid_values_are_refused(
    client: TestClient, headers: dict[str, str], change: dict[str, Any], field: str
) -> None:
    response = client.post(ADMIN, json={**VIDEO, **change}, headers=headers)
    assert response.status_code == 422
    assert field in {f["field"].split(".")[-1] for f in response.json()["error"]["fields"]}


def test_changes_need_the_csrf_token(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post(ADMIN, json=VIDEO).status_code == 403


@pytest.mark.parametrize("role", [Role.LEARNER, Role.DEVELOPER])
def test_only_admins_manage_contents(client: TestClient, session: Session, role: Role) -> None:
    headers = log_in(client, session, make_user(session, role))
    assert client.get(ADMIN).status_code == 403
    assert client.post(ADMIN, json=VIDEO, headers=headers).status_code == 403
    assert upload(client, headers, str(uuid.uuid4()), PDF).status_code == 403


@pytest.mark.usefixtures("stored_keys")
def test_full_lifecycle(client: TestClient, session: Session, headers: dict[str, str]) -> None:
    content_id = create(client, headers)["id"]
    path = f"{ADMIN}/{content_id}"

    assert client.post(f"{path}/publish", headers=headers).status_code == 409  # no file yet

    response = upload(client, headers, content_id, MP4)
    assert response.status_code == 200, response.text
    assert response.json()["has_file"] is True
    assert response.json()["file_size_bytes"] == len(MP4)
    key = file_key(session, content_id)
    assert key is not None
    assert key.startswith(f"contents/{content_id}/")
    assert key.endswith(".mp4")
    assert stored(key)
    head = get_s3().head_object(Bucket=get_settings().s3_bucket, Key=key)
    assert head["ContentType"] == "video/mp4"

    published = client.post(f"{path}/publish", headers=headers).json()
    assert published["status"] == "published"
    first_date = published["published_at"]
    assert client.get(f"{CATALOG}/{content_id}").status_code == 200

    assert client.post(f"{path}/hide", headers=headers).json()["status"] == "hidden"
    assert client.get(f"{CATALOG}/{content_id}").status_code == 404
    assert client.post(f"{path}/hide", headers=headers).status_code == 409

    again = client.post(f"{path}/publish", headers=headers).json()
    assert again["published_at"] == first_date

    assert client.delete(path, headers=headers).status_code == 204
    assert client.get(path).status_code == 404
    assert not stored(key)

    actions = session.scalars(
        select(AuditEntry.action).where(AuditEntry.target_id == content_id).order_by(AuditEntry.id)
    ).all()
    assert actions == [
        "content.published",
        "content.hidden",
        "content.published",
        "content.deleted",
    ]


@pytest.mark.usefixtures("stored_keys")
def test_replacing_a_file_removes_the_old_one(
    client: TestClient, session: Session, headers: dict[str, str]
) -> None:
    content_id = create(client, headers, DOCUMENT)["id"]
    upload(client, headers, content_id, PDF)
    first = file_key(session, content_id)
    assert upload(client, headers, content_id, PDF + b"%more").status_code == 200
    second = file_key(session, content_id)
    assert first is not None
    assert second is not None
    assert first != second
    assert stored(second)
    assert not stored(first)


@pytest.mark.usefixtures("stored_keys")
@pytest.mark.parametrize(
    ("body", "data", "status"),
    [
        (VIDEO, EXE, 415),  # a program renamed .mp4
        (VIDEO, HTML, 415),
        (VIDEO, PDF, 415),  # right file, wrong content type
        (DOCUMENT, MP4, 415),
        (DOCUMENT, EXE, 415),
        (DOCUMENT, b"%PD", 415),  # too short to be a PDF
        (DOCUMENT, b"", 422),
    ],
)
def test_wrong_files_are_refused(
    client: TestClient,
    session: Session,
    headers: dict[str, str],
    body: dict[str, Any],
    data: bytes,
    status: int,
) -> None:
    content_id = create(client, headers, body)["id"]
    response = upload(client, headers, content_id, data)
    assert response.status_code == status
    assert file_key(session, content_id) is None


@pytest.mark.usefixtures("stored_keys")
def test_files_above_the_limit_are_refused(
    client: TestClient,
    session: Session,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "max_pdf_bytes", 100)
    content_id = create(client, headers, DOCUMENT)["id"]
    response = upload(client, headers, content_id, PDF + b"x" * 100)
    assert response.status_code == 413
    assert "limit" in response.json()["error"]["message"]

    def chunks() -> Iterator[bytes]:  # no Content-Length: the size is counted while reading
        yield PDF
        yield b"x" * 100

    response = client.put(
        f"{ADMIN}/{content_id}/file",
        content=chunks(),
        headers={**headers, "content-type": "application/octet-stream"},
    )
    assert response.status_code == 413
    assert file_key(session, content_id) is None


@pytest.mark.usefixtures("stored_keys")
def test_editing(client: TestClient, session: Session, headers: dict[str, str]) -> None:
    content_id = create(client, headers)["id"]
    changed = {**VIDEO, "title": "Python, part 1", "tag_ids": [], "transcript": "Hello"}
    response = client.put(f"{ADMIN}/{content_id}", json=changed, headers=headers)
    assert response.status_code == 200
    assert response.json()["title"] == "Python, part 1"
    assert response.json()["tags"] == []
    assert response.json()["transcript"] == "Hello"

    upload(client, headers, content_id, MP4)
    to_pdf = client.put(f"{ADMIN}/{content_id}", json=DOCUMENT, headers=headers)
    assert to_pdf.status_code == 409  # the stored MP4 would no longer match


@pytest.mark.usefixtures("stored_keys")
def test_admin_list_shows_every_status(client: TestClient, headers: dict[str, str]) -> None:
    draft = create(client, headers)["id"]
    shown = create(client, headers, {**DOCUMENT, "title": "Écoute active"})["id"]
    upload(client, headers, shown, PDF)
    client.post(f"{ADMIN}/{shown}/publish", headers=headers)

    body = client.get(ADMIN).json()
    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [shown, draft]  # last changed first
    assert [i["id"] for i in client.get(f"{ADMIN}?status=draft").json()["items"]] == [draft]
    assert [i["id"] for i in client.get(f"{ADMIN}?q=ecoute").json()["items"]] == [shown]
    assert client.get(f"{ADMIN}?status=archived").status_code == 422


def test_missing_content(client: TestClient, headers: dict[str, str]) -> None:
    missing = f"{ADMIN}/{uuid.uuid4()}"
    assert client.get(missing).status_code == 404
    assert client.put(missing, json=VIDEO, headers=headers).status_code == 404
    assert upload(client, headers, str(uuid.uuid4()), PDF).status_code == 404
    assert client.post(f"{missing}/publish", headers=headers).status_code == 404
    assert client.delete(missing, headers=headers).status_code == 404
