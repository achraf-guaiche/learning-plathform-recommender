import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import simulate
from app.config import get_settings
from app.models import (
    Content,
    ContentType,
    Event,
    Feedback,
    Level,
    PasswordResetToken,
    Progress,
    Role,
    Status,
    User,
)
from app.schemas.events import event_adapter
from app.services import auth, simulator, users, watched
from tests.test_catalog import add
from tests.test_events import consenting

END = datetime(2026, 12, 1, tzinfo=UTC)
TOPICS = ("programming", "mathematics", "design", "health", "history", "languages")


@pytest.fixture
def catalog(session: Session) -> None:
    for number, topic in enumerate(TOPICS * 3):
        content = add(
            session,
            f"Item {number:02}",
            type_=ContentType.PDF if number % 3 == 2 else ContentType.VIDEO,
            level=list(Level)[number % 3],
            tags=(topic,),
        )
        content.duration_s = None if content.type == ContentType.PDF else 20 + 5 * number
    add(session, "Hidden", tags=TOPICS, status=Status.HIDDEN).duration_s = 30
    add(session, "Unknown length", tags=TOPICS)
    session.commit()


def run(session: Session, learners: int = 40, days: int = 60, seed: int = 1) -> simulator.Summary:
    return simulator.generate(session, learners=learners, days=days, seed=seed, end=END)


def rows(session: Session) -> dict[str, list[Any]]:
    """Every value of every table that the simulator fills."""
    session.expire_all()
    return {
        table.__tablename__: sorted(
            str([getattr(row, column.key) for column in table.__table__.columns])
            for row in session.scalars(select(table))
        )
        for table in (User, Event, Progress, Feedback)
    }


def test_the_same_seed_gives_the_same_data_once(session: Session, catalog: None) -> None:
    summary = run(session)
    first = rows(session)
    assert summary.learners == len(first["users"]) == 40
    assert summary.events == len(first["events"]) > 200
    run(session)
    assert rows(session) == first
    run(session, seed=2)
    assert rows(session)["events"] != first["events"]


def test_more_learners_do_not_change_the_first_ones(session: Session, catalog: None) -> None:
    run(session, learners=5)
    few = rows(session)
    run(session, learners=10)
    many = rows(session)
    assert all(set(few[name]) <= set(many[name]) for name in few)


def test_learners_prefer_their_topics(session: Session, catalog: None) -> None:
    run(session, learners=150)
    contents = {
        c.id: {tag.id for tag in c.tags}
        for c in session.scalars(select(Content).options(selectinload(Content.tags)))
    }
    interests = {u.id: set(u.interests) for u in session.scalars(select(User))}
    opened = session.execute(
        select(Event.user_id, Event.content_id).where(Event.type == "open")
    ).all()
    chosen = [bool(interests[user] & contents[content]) for user, content in opened if content]
    # What choosing at random would give.
    by_chance = [len(interests[user]) / len(TOPICS) for user, _ in opened]
    assert sum(chosen) / len(chosen) > 1.5 * sum(by_chance) / len(by_chance)

    shares: dict[bool, list[float]] = {True: [], False: []}
    for row in session.scalars(select(Progress)):
        shares[bool(interests[row.user_id] & contents[row.content_id])].append(row.completion or 0)
    liked, others = (sum(shares[key]) / len(shares[key]) for key in (True, False))
    assert liked > others + 0.15
    # Not a caricature: other topics are opened too, and some favorites are dropped.
    assert 1 - sum(chosen) / len(chosen) > 0.1
    assert min(shares[True]) < 0.5


def test_most_items_are_left_to_recommend(session: Session, catalog: None) -> None:
    run(session, learners=100)
    opened = session.scalars(
        select(func.count(Event.content_id.distinct()))
        .where(Event.type == "open")
        .group_by(Event.user_id)
    ).all()
    assert len(opened) == 100
    assert 2 <= median(opened) <= len(TOPICS) * 3 / 2


def test_the_data_respects_the_rules_of_the_platform(session: Session, catalog: None) -> None:
    run(session)
    people = {u.id: u for u in session.scalars(select(User))}
    published = set(session.scalars(select(Content.id).where(Content.title.like("Item %"))))
    lengths = session.execute(select(Content.id, Content.duration_s))
    durations = {content_id: seconds for content_id, seconds in lengths}
    completes: Counter[Any] = Counter()
    for event in session.scalars(select(Event)):
        user = people[event.user_id]
        assert user.consent_at is not None
        assert user.consent_at < event.occurred_at < END
        assert event.occurred_at >= END - timedelta(days=60)
        assert event.content_id is None or event.content_id in published
        if event.type == "complete":
            completes[event.user_id, event.content_id] += 1
            continue
        extra = {}
        if event.type == "heartbeat" and event.content_id:
            extra["duration_s"] = durations[event.content_id]
        names = ("id", "session_id", "occurred_at", "type", "content_id", "value")
        event_adapter.validate_python({n: getattr(event, n) for n in names} | extra)
    assert set(completes.values()) == {1}
    assert all(u.interests and u.onboarded_at and u.role == Role.LEARNER for u in people.values())


def test_watched_time_is_the_same_as_for_real_learners(session: Session, catalog: None) -> None:
    """The heartbeats of simulated learners, sent through the code that real ones use."""
    run(session, learners=15)
    real = consenting(session)
    checked = 0
    for learner in session.scalars(select(User).where(User.is_simulated)).all():
        beats = session.scalars(
            select(Event)
            .where(Event.user_id == learner.id, Event.type == "heartbeat")
            .order_by(Event.occurred_at)
        ).all()
        expected = {
            p.content_id: p
            for p in session.scalars(select(Progress).where(Progress.user_id == learner.id))
        }
        heartbeats = []
        for beat in beats:
            assert beat.content_id and isinstance(beat.value, list)
            heartbeats.append(
                watched.Heartbeat(
                    content_id=beat.content_id,
                    start=beat.value[0],
                    end=beat.value[1],
                    duration_s=expected[beat.content_id].duration_s or 0,
                    occurred_at=beat.occurred_at,
                    session_id=beat.session_id,
                    recommendation_id=None,
                )
            )
        watched.add(session, real.id, heartbeats)

        def completes(user_id: uuid.UUID) -> set[uuid.UUID | None]:
            mine = select(Event.content_id).where(Event.user_id == user_id)
            return set(session.scalars(mine.where(Event.type == "complete")))

        for row in session.scalars(select(Progress).where(Progress.user_id == real.id)).all():
            same = expected[row.content_id]
            assert list(row.watched_intervals) == list(same.watched_intervals)
            assert row.completion == pytest.approx(same.completion)
            checked += 1
        assert completes(real.id) == completes(learner.id)
        for table in (Progress, Event):
            session.execute(table.__table__.delete().where(table.user_id == real.id))  # type: ignore[attr-defined]
        session.expire_all()
    assert checked > 30


def test_merging_intervals() -> None:
    def part(start: int, end: int) -> Range[Decimal]:
        return Range(Decimal(start), Decimal(end))

    merged: list[Range[Decimal]] = []
    for new in (part(5, 10), part(20, 30), part(0, 5), part(8, 12), part(22, 25)):
        merged = simulator.merge(merged, new)
    assert merged == [part(0, 12), part(20, 30)]


def test_nobody_can_log_in_as_a_simulated_learner(
    client: TestClient, session: Session, catalog: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(session, learners=3)
    email = "learner-1@simulated.invalid"
    assert session.scalar(select(User.email).where(User.email == email))
    for password in ("!", "", "a long password"):
        with pytest.raises(auth.InvalidCredentials):
            auth.log_in(session, email, password)

    def no_email(*_: object) -> None:
        raise AssertionError("an email was sent")

    monkeypatch.setattr(auth, "send_email", no_email)
    auth.send_reset_link(session, email)
    assert session.scalar(select(func.count()).select_from(PasswordResetToken)) == 0
    with pytest.raises(users.UserNotFound):
        users.find_by_email(session, email)


@pytest.mark.parametrize("change", [{"password_hash": "x"}, {"role": Role.ADMIN}])
def test_the_database_refuses_a_usable_simulated_account(
    session: Session, change: dict[str, Any]
) -> None:
    values: dict[str, Any] = {"email": "a@simulated.invalid", "password_hash": "!"} | change
    session.add(User(is_simulated=True, **values))
    with pytest.raises(IntegrityError, match="ck_users_simulated"):
        session.commit()


def test_deleting_leaves_real_accounts_alone(session: Session, catalog: None) -> None:
    real = consenting(session)
    content_id = session.scalars(select(Content.id).limit(1)).one()
    session.add(Feedback(user_id=real.id, content_id=content_id, rating=4))
    session.commit()
    before = rows(session)
    run(session)
    assert simulator.remove(session) == 40
    assert rows(session) == before
    assert simulator.remove(session) == 0


def test_without_content_nothing_is_lost(session: Session, catalog: None) -> None:
    run(session, learners=3)
    for content in session.scalars(select(Content)):
        content.status = Status.HIDDEN
    session.commit()
    with pytest.raises(simulator.NoContent):
        run(session)
    assert len(rows(session)["users"]) == 3


# Command


def test_options() -> None:
    options = simulate.parse([])
    assert (options.learners, options.days, options.seed, options.delete) == (300, 60, 1, False)
    assert options.end == datetime.now(UTC).date()
    assert simulate.parse(["--end", "2026-01-31"]).end == date(2026, 1, 31)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--learners", "0"],
        ["--days", "3"],
        ["--seed", "-1"],
        ["--end", "2999-01-01"],
        ["--end", "x"],
    ],
)
def test_wrong_options_are_refused(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        simulate.parse(arguments)
    assert refused.value.code == 2


def test_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings().model_copy(update={"environment": "production"})
    monkeypatch.setattr(simulate, "get_settings", lambda: settings)
    monkeypatch.setattr(simulator, "generate", lambda *_, **__: pytest.fail("it ran"))
    with pytest.raises(SystemExit, match="production"):
        simulate.main([])


def test_the_command_creates_and_deletes(
    session: Session,
    catalog: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The session of the test instead of a new connection.
    monkeypatch.setattr(simulate, "Session", lambda _: session)
    simulate.main(["--learners", "4", "--end", "2026-12-01"])
    assert "4 simulated learners" in capsys.readouterr().out
    simulate.main(["--delete"])
    assert "4 simulated learners deleted" in capsys.readouterr().out
