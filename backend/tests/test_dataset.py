import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    Content,
    ContentType,
    Event,
    EventType,
    Feedback,
    Progress,
    Role,
    Status,
    User,
)
from app.recommenders import dataset
from app.recommenders.dataset import Dataset, load
from app.services import simulator
from tests.test_catalog import add
from tests.test_events import consenting
from tests.test_roles import make_user

CUTOFF = datetime(2026, 12, 1, tzinfo=UTC)
BEFORE = CUTOFF - timedelta(days=1)


def learner(session: Session, created_at: datetime = BEFORE - timedelta(days=30)) -> User:
    user = consenting(session)
    user.created_at = created_at
    session.commit()
    return user


def content(session: Session, title: str, **options: Any) -> Content:
    item = add(session, title, **options)
    item.created_at = BEFORE - timedelta(days=30)
    session.commit()
    return item


def did(
    session: Session,
    user: User,
    item: Content | None,
    type_: str,
    value: Any = None,
    at: datetime = BEFORE,
) -> None:
    session.add(
        Event(
            id=uuid.uuid4(),
            user_id=user.id,
            content_id=item.id if item else None,
            type=type_,
            value=value,
            session_id=uuid.uuid4(),
            occurred_at=at,
        )
    )
    session.commit()


def cell(data: Dataset, matrix: Any, user: User, item: Content) -> float:
    row, column = data.user_ids.index(str(user.id)), data.item_ids.index(str(item.id))
    return round(float(matrix.toarray()[row, column]), 4)


def test_events_and_feedback_become_matrices(session: Session) -> None:
    user, other = learner(session), learner(session)
    user.interests = ["design"]
    video = content(session, "Video", tags=("programming", "design"))
    document = content(session, "Document", type_=ContentType.PDF)
    did(session, user, video, "open")
    did(session, user, video, "open")
    did(session, user, video, "like", True)
    did(session, user, video, "like", False)
    did(session, user, document, "pdf_view", 3)
    did(session, user, None, "search", "private words")
    session.add(Feedback(user_id=user.id, content_id=video.id, rating=4, updated_at=BEFORE))
    session.add(
        Feedback(
            user_id=other.id,
            content_id=video.id,
            like=False,
            favorite=True,
            not_interested=True,
            updated_at=BEFORE,
        )
    )
    session.commit()

    data = load(session, CUTOFF)
    assert data.shape == (2, 2)
    assert data.user_ids == sorted(data.user_ids)
    assert data.item_ids == sorted(data.item_ids)
    assert data.interests[data.user_ids.index(str(user.id))] == ("design",)
    item = data.items[data.item_ids.index(str(video.id))]
    assert (item.title, item.type, item.tags) == ("Video", "video", ("design", "programming"))

    assert cell(data, data.counts(EventType.OPEN), user, video) == 2
    assert cell(data, data.counts(EventType.LIKE), user, video) == 1  # turning it off is not one
    assert cell(data, data.counts(EventType.OPEN, EventType.PDF_VIEW), user, document) == 1
    assert cell(data, data.ratings, user, video) == 4
    assert data.ratings.nnz == 1
    assert cell(data, data.likes, other, video) == -1
    assert cell(data, data.favorites, other, video) == 1
    assert cell(data, data.not_interested, other, video) == 1
    # No search, and the values in order.
    assert len(data.events) == 5
    assert sorted(data.events.value[~np.isnan(data.events.value)]) == [0, 1, 3]
    assert data.events.at[0] == int(BEFORE.timestamp() * 1_000_000)
    assert data.summary() == {
        "cutoff": "2026-12-01T00:00:00+00:00",
        "learners": 2,
        "simulated_learners": 0,
        "items": 2,
        "events": 5,
        "ratings": 1,
    }


def test_only_learners_who_agree_are_included(session: Session) -> None:
    video = content(session, "Video")
    agreed, withdrew, refused = learner(session), learner(session), learner(session)
    withdrew.consent_at = None
    refused.consent_at = refused.consent_answered_at = None
    staff = make_user(session, Role.DEVELOPER)
    staff.consent_at = staff.consent_answered_at = BEFORE
    staff.created_at = BEFORE
    for user in (agreed, withdrew, refused, staff):
        did(session, user, video, "open")
        did(session, user, video, "heartbeat", [0, 10])
        session.add(
            Progress(user_id=user.id, content_id=video.id, last_position_s=1, duration_s=20)
        )
        session.add(Feedback(user_id=user.id, content_id=video.id, rating=5, updated_at=BEFORE))
    session.commit()
    data = load(session, CUTOFF)
    assert data.user_ids == [str(agreed.id)]
    assert (len(data.events), data.ratings.nnz, data.completion.nnz) == (1, 1, 1)


def test_nothing_from_the_cutoff_onwards(session: Session) -> None:
    user = learner(session)
    video = content(session, "Video")
    moment = timedelta(microseconds=1)
    did(session, user, video, "open", at=CUTOFF - moment)
    did(session, user, video, "open", at=CUTOFF)
    did(session, user, video, "heartbeat", [0, 10], at=CUTOFF - moment)
    did(session, user, video, "heartbeat", [10, 100], at=CUTOFF)
    # As the platform keeps it today: everything watched.
    session.add(
        Progress(
            user_id=user.id, content_id=video.id, last_position_s=100, duration_s=100, completion=1
        )
    )
    session.add(Feedback(user_id=user.id, content_id=video.id, rating=5, updated_at=CUTOFF))
    learner(session, created_at=CUTOFF)
    content(session, "New").created_at = CUTOFF
    session.commit()

    data = load(session, CUTOFF)
    assert data.shape == (1, 1)
    assert len(data.events) == 1
    assert cell(data, data.completion, user, video) == 0.1
    assert data.ratings.nnz == 0
    later = load(session, CUTOFF + timedelta(days=1))
    assert later.shape == (2, 2)
    assert (len(later.events), later.ratings.nnz) == (2, 1)
    assert cell(later, later.completion, user, video) == 1


def test_only_published_items(session: Session) -> None:
    user = learner(session)
    for status in Status:
        did(session, user, content(session, status.value, status=status), "open")
    data = load(session, CUTOFF)
    assert [item.title for item in data.items] == ["published"]
    assert len(data.events) == 1


def test_an_empty_platform(session: Session) -> None:
    data = load(session, CUTOFF)
    assert (data.shape, len(data.events), data.completion.shape) == ((0, 0), 0, (0, 0))


@pytest.fixture
def simulated(session: Session) -> None:
    for number in range(6):
        add(session, f"Item {number}", tags=("design",)).duration_s = 33 + number
    session.commit()
    simulator.generate(session, learners=25, days=60, seed=1, end=CUTOFF)


def test_completion_is_the_one_of_the_platform(session: Session, simulated: None) -> None:
    data = load(session, CUTOFF)
    rows = session.scalars(select(Progress)).all()
    assert len(rows) == data.completion.nnz > 20
    expected = np.zeros(data.shape)
    for row in rows:
        position = data.user_ids.index(str(row.user_id)), data.item_ids.index(str(row.content_id))
        expected[position] = row.completion
    assert np.allclose(data.completion.toarray(), expected, atol=1e-5)


def test_simulated_learners_are_counted_and_can_be_left_out(
    session: Session, simulated: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = learner(session)
    data = load(session, CUTOFF)
    assert (data.summary()["learners"], data.summary()["simulated_learners"]) == (26, 25)
    assert not data.simulated[data.user_ids.index(str(real.id))]
    assert load(session, CUTOFF, include_simulated=False).user_ids == [str(real.id)]
    settings = get_settings().model_copy(update={"environment": "production"})
    monkeypatch.setattr(dataset, "get_settings", lambda: settings)
    assert load(session, CUTOFF).user_ids == [str(real.id)]


def test_reading_in_parts_changes_nothing(
    session: Session, simulated: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = load(session, CUTOFF)
    monkeypatch.setattr(dataset, "_ROWS_AT_ONCE", 7)
    parts = load(session, CUTOFF)
    assert len(whole.events) > 50
    for name in ("user", "item", "type", "value", "at"):
        assert np.array_equal(
            getattr(whole.events, name), getattr(parts.events, name), equal_nan=name == "value"
        )
    assert (np.diff(whole.events.at) >= 0).all()
