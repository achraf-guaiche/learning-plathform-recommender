"""Cards are kept in memory: nobody may notice, except by the speed (FEAT-060)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models import Content, Progress, Role, Status, User
from app.services import admin_content
from app.services.cards import cards
from tests.test_admin_content import ADMIN
from tests.test_recommendations import (  # noqa: F401
    ask,
    bucket,
    headers,
    items,
    publish,
    titles,
    user,
)
from tests.test_roles import log_in, make_user


@contextmanager
def queries(session: Session) -> Iterator[list[str]]:
    """The statements sent meanwhile, without those that open and close transactions."""
    seen: list[str] = []
    connection = session.connection()

    def note(_c: object, _cur: object, statement: str, *_: object) -> None:
        if not statement.startswith(("SAVEPOINT", "RELEASE")):
            seen.append(statement)

    event.listen(connection, "before_cursor_execute", note)
    yield seen
    event.remove(connection, "before_cursor_execute", note)


def test_a_kept_card_costs_one_query(session: Session, items: list[Content]) -> None:  # noqa: F811
    ids = [str(item.id) for item in items]
    with queries(session) as first:
        before = cards.published(session, ids)
    with queries(session) as again:
        after = cards.published(session, ids)
    assert len(first) > 1
    assert len(again) == 1
    assert list(after) == ids
    assert all(after[id_] is before[id_] for id_ in ids)
    # A long text that no card shows.
    assert not any("transcript" in statement for statement in first)


@pytest.mark.usefixtures("headers")
def test_the_number_of_queries_does_not_grow(
    client: TestClient,
    session: Session,
    items: list[Content],  # noqa: F811
) -> None:
    publish(session)
    ask(client)
    with queries(session) as few:
        assert len(ask(client, "/api/v1/recommendations?limit=2")["items"]) == 2
    with queries(session) as many:
        assert len(ask(client, "/api/v1/recommendations?limit=6")["items"]) == 6
    # One more at most: how many categories there are, when the list cannot be filled.
    # 8 on the website: only the session of the tests reads the log again after saving it.
    assert len(few) <= 9, "\n".join(few)
    assert len(many) <= len(few) + 1


@pytest.mark.usefixtures("headers")
def test_an_edit_shows_at_once(
    client: TestClient,
    session: Session,
    items: list[Content],  # noqa: F811
) -> None:
    publish(session)
    similar = f"/api/v1/contents/{items[0].id}/similar"
    edited = str(items[2].id)
    assert titles(ask(client))[:2] == ["Item 0", "Item 1"]
    assert "Item 2" in titles(ask(client, similar))

    admin = TestClient(client.app, base_url="https://testserver")
    body = {
        "type": "video",
        "title": "Another title",
        "level": "advanced",
        "language": "fr",
        "category_id": "business",
        "tag_ids": ["history"],
    }
    rights = log_in(admin, session, make_user(session, Role.ADMIN))
    session.expunge_all()  # as in another request: nothing is known from before
    changed = admin.put(f"{ADMIN}/{edited}", json=body, headers=rights)
    assert changed.status_code == 200, changed.text
    item = next(item for item in ask(client)["items"] if item["content_id"] == edited)
    shown = item["content"]
    assert (shown["title"], shown["level"]) == ("Another title", "advanced")
    assert (shown["category"]["id"], [t["id"] for t in shown["tags"]]) == ("business", ["history"])
    # It no longer shares a tag with the first one.
    assert edited not in {item["content_id"] for item in ask(client, similar)["items"]}


@pytest.mark.usefixtures("headers")
def test_a_hidden_content_disappears_at_once(
    client: TestClient,
    session: Session,
    items: list[Content],  # noqa: F811
) -> None:
    publish(session)
    path = f"/api/v1/contents/{items[0].id}/similar"
    assert "Item 0" in titles(ask(client))
    assert client.get(path).status_code == 200
    # Directly, without changing the date: the status alone must be enough.
    moment = items[0].updated_at
    items[0].status = Status.HIDDEN
    items[0].updated_at = moment
    session.commit()
    assert "Item 0" not in titles(ask(client))
    assert client.get(path).status_code == 404


def test_what_one_learner_did_never_reaches_another(
    client: TestClient,
    session: Session,
    user: User,  # noqa: F811
    items: list[Content],  # noqa: F811
    headers: dict[str, str],  # noqa: F811
) -> None:
    publish(session)
    session.add(Progress(user_id=user.id, content_id=items[0].id, last_position_s=42))
    session.commit()
    assert ask(client)["items"][0]["content"]["progress"]["last_position_s"] == 42
    kept = cards.published(session, [str(items[0].id)])[str(items[0].id)].summary
    assert (kept.progress, kept.feedback) == (None, None)

    someone = TestClient(client.app, base_url="https://testserver")
    log_in(someone, session, make_user(session, Role.LEARNER))
    shown = {i["content_id"]: i["content"] for i in ask(someone)["items"]}
    assert shown[str(items[0].id)]["progress"] is None


def test_every_change_by_an_admin_changes_the_date(session: Session, items: list[Content]) -> None:  # noqa: F811
    """What tells that a card is old."""
    admin = make_user(session, Role.ADMIN)
    content = items[0]
    long_ago = datetime(2020, 1, 1, tzinfo=UTC)
    for change in (admin_content.hide, admin_content.publish):
        content.updated_at = long_ago
        session.commit()
        change(session, content, admin.id)
        assert content.updated_at > long_ago
