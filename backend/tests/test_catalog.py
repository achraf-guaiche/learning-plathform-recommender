import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Content, ContentType, Level, Role, Status, Tag
from app.seed import SAMPLES, seed_catalog
from tests.test_roles import log_in, make_user

CONTENTS = "/api/v1/contents"
NOW = datetime.now(UTC)


def add(
    session: Session,
    title: str,
    *,
    type_: ContentType = ContentType.VIDEO,
    level: Level = Level.BEGINNER,
    language: str = "en",
    category: str = "computer-science",
    tags: tuple[str, ...] = (),
    status: Status = Status.PUBLISHED,
    age_days: int = 0,
) -> Content:
    content = Content(
        title=title,
        type=type_,
        level=level,
        language=language,
        category_id=category,
        tags=list(session.scalars(select(Tag).where(Tag.id.in_(tags)))),
        status=status,
        published_at=None if status == Status.DRAFT else NOW - timedelta(days=age_days),
        file_key="contents/secret-key.mp4",
        file_size_bytes=10,
        transcript="Hello",
    )
    session.add(content)
    session.commit()
    return content


@pytest.fixture
def learner(client: TestClient, session: Session) -> None:
    log_in(client, session, make_user(session, Role.LEARNER))


@pytest.fixture
def catalog(session: Session) -> dict[str, Content]:
    return {
        "python": add(session, "Introduction to Python", tags=("programming",), age_days=1),
        "stats": add(
            session,
            "Introduction aux statistiques",
            language="fr",
            category="mathematics",
            tags=("mathematics", "data-science"),
            age_days=2,
        ),
        "ecoute": add(
            session,
            "Écoute active",
            type_=ContentType.PDF,
            language="fr",
            category="business",
            tags=("business",),
            age_days=3,
        ),
        "ml": add(
            session,
            "Machine learning, 100% practical",
            level=Level.ADVANCED,
            tags=("data-science", "artificial-intelligence"),
            age_days=4,
        ),
        "draft": add(session, "Introduction draft", status=Status.DRAFT),
        "hidden": add(session, "Introduction hidden", status=Status.HIDDEN, age_days=5),
    }


def titles(client: TestClient, query: str = "") -> list[str]:
    response = client.get(f"{CONTENTS}{query}")
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


def test_catalog_needs_a_session(client: TestClient, catalog: dict[str, Content]) -> None:
    content_id = catalog["python"].id
    for path in (CONTENTS, f"{CONTENTS}/{content_id}", "/api/v1/categories", "/api/v1/topics"):
        assert client.get(path).status_code == 401, path


@pytest.mark.parametrize("role", list(Role))
def test_every_role_can_browse(
    client: TestClient, session: Session, catalog: dict[str, Content], role: Role
) -> None:
    log_in(client, session, make_user(session, role))
    assert len(titles(client)) == 4


@pytest.mark.usefixtures("learner")
def test_newest_published_first(client: TestClient, catalog: dict[str, Content]) -> None:
    body = client.get(CONTENTS).json()
    assert [item["title"] for item in body["items"]] == [
        "Introduction to Python",
        "Introduction aux statistiques",
        "Écoute active",
        "Machine learning, 100% practical",
    ]
    assert body["total"] == 4
    item = body["items"][1]
    assert item["category"] == {"id": "mathematics", "label": "Mathematics"}
    assert item["tags"] == [
        {"id": "data-science", "label": "Data science"},
        {"id": "mathematics", "label": "Mathematics"},
    ]
    assert "file_key" not in item
    assert "transcript" not in item


@pytest.mark.usefixtures("learner", "catalog")
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("?tag=programming", {"Introduction to Python"}),
        (
            "?tag=data-science",
            {"Introduction aux statistiques", "Machine learning, 100% practical"},
        ),
        ("?tag=business&tag=programming", {"Écoute active", "Introduction to Python"}),
        ("?category=mathematics", {"Introduction aux statistiques"}),
        ("?level=advanced", {"Machine learning, 100% practical"}),
        ("?language=fr", {"Introduction aux statistiques", "Écoute active"}),
        ("?type=pdf", {"Écoute active"}),
        ("?language=fr&type=video", {"Introduction aux statistiques"}),
        ("?tag=data-science&level=beginner", {"Introduction aux statistiques"}),
        ("?language=fr&tag=programming", set()),
        ("?tag=invented", set()),
    ],
)
def test_filters_narrow_and_combine(client: TestClient, query: str, expected: set[str]) -> None:
    assert set(titles(client, query)) == expected


@pytest.mark.usefixtures("learner", "catalog")
@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("intro", {"Introduction to Python", "Introduction aux statistiques"}),
        ("INTRODUCTION TO", {"Introduction to Python"}),
        ("ecoute", {"Écoute active"}),
        ("ÉCOUTE", {"Écoute active"}),
        ("100%", {"Machine learning, 100% practical"}),
        # Literal characters, not wildcards: only the title containing "%" matches.
        ("%", {"Machine learning, 100% practical"}),
        ("_", set()),
        ("intro%python", set()),
        ("python&level=advanced", set()),
    ],
)
def test_title_search_ignores_case_and_accents(
    client: TestClient, q: str, expected: set[str]
) -> None:
    response = client.get(CONTENTS, params={"q": q})
    assert {item["title"] for item in response.json()["items"]} == expected


@pytest.mark.usefixtures("learner", "catalog")
def test_search_combines_with_filters(client: TestClient) -> None:
    assert titles(client, "?q=intro&language=fr") == ["Introduction aux statistiques"]


@pytest.mark.usefixtures("learner")
def test_pages_are_stable(client: TestClient, session: Session) -> None:
    # Same publication time for all: only the id orders them.
    for i in range(7):
        add(session, f"Same time {i}")
    pages = [client.get(CONTENTS, params={"page": p, "page_size": 3}).json() for p in (1, 2, 3, 4)]
    ids = [item["id"] for page in pages for item in page["items"]]
    assert len(ids) == 7 == len(set(ids))
    assert [len(page["items"]) for page in pages] == [3, 3, 1, 0]
    assert {page["total"] for page in pages} == {7}
    assert pages[1]["page"] == 2
    assert pages[1]["page_size"] == 3


@pytest.mark.usefixtures("learner")
@pytest.mark.parametrize(
    "query",
    [
        "?level=expert",
        "?type=audio",
        "?language=french",
        "?page=0",
        "?page_size=51",
        "?q=",
        f"?q={'a' * 101}",
        "?" + "&".join(["tag=x"] * 21),
    ],
)
def test_invalid_filters_are_refused(client: TestClient, query: str) -> None:
    response = client.get(f"{CONTENTS}{query}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.usefixtures("learner")
def test_details(client: TestClient, catalog: dict[str, Content]) -> None:
    response = client.get(f"{CONTENTS}/{catalog['stats'].id}")
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Introduction aux statistiques"
    assert body["transcript"] == "Hello"
    assert "file_key" not in body


@pytest.mark.usefixtures("learner")
def test_unpublished_items_look_missing(client: TestClient, catalog: dict[str, Content]) -> None:
    for key in ("draft", "hidden"):
        assert client.get(f"{CONTENTS}/{catalog[key].id}").status_code == 404
    assert client.get(f"{CONTENTS}/{uuid.uuid4()}").status_code == 404
    assert client.get(f"{CONTENTS}/not-a-uuid").status_code == 422
    assert "Introduction draft" not in titles(client, "?q=intro")


@pytest.mark.usefixtures("learner")
def test_categories_and_topics(client: TestClient) -> None:
    categories = client.get("/api/v1/categories").json()
    assert {"id": "mathematics", "label": "Mathematics"} in categories
    assert [c["label"] for c in categories] == sorted(c["label"] for c in categories)
    topics = client.get("/api/v1/topics").json()
    assert len(topics) == 12
    assert {"id": "data-science", "label": "Data science"} in topics


@pytest.mark.usefixtures("learner", "catalog")
def test_search_text_is_not_logged(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        client.get(CONTENTS, params={"q": "private-search-words", "tag": "programming"})
    # The test client logs its own requests: only the application's logs count.
    app_logs = [
        r.getMessage() + str(r.__dict__) for r in caplog.records if r.name.startswith("app")
    ]
    assert app_logs
    assert not any("private-search-words" in line for line in app_logs)


def test_database_refuses_inconsistent_rows(session: Session) -> None:
    with pytest.raises(IntegrityError, match='constraint "ck_contents_published_at"'):
        add(session, "No date", status=Status.PUBLISHED).published_at = None
        session.commit()
    session.rollback()
    with pytest.raises(IntegrityError, match='constraint "ck_contents_language"'):
        add(session, "Bad language", language="FR")
    session.rollback()
    with pytest.raises(IntegrityError, match='constraint "fk_contents_category_id_categories"'):
        add(session, "Bad category", category="invented")


def test_a_used_tag_cannot_be_deleted(session: Session, catalog: dict[str, Content]) -> None:
    session.delete(session.get_one(Tag, "programming"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_deleting_content_removes_its_tag_links(
    session: Session, catalog: dict[str, Content]
) -> None:
    session.delete(catalog["stats"])
    session.commit()
    assert session.get(Tag, "data-science") is not None


def test_seed_catalog_runs_once(session: Session) -> None:
    assert seed_catalog(session) == len(SAMPLES)
    assert seed_catalog(session) == 0
    published = session.scalars(select(Content).where(Content.status == Status.PUBLISHED)).all()
    assert len(published) == len(SAMPLES) - 2
