"""How much of a video was really watched: unique seconds, so skipping or repeating adds nothing.

Called only while recording events, after the consent has been checked.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import Range, insert
from sqlalchemy.dialects.postgresql.ranges import MultiRange
from sqlalchemy.orm import Session

from app.models import Event, EventType, Progress

COMPLETE_AT = 0.9  # of the unique seconds


@dataclass(frozen=True)
class Heartbeat:
    content_id: uuid.UUID
    start: float
    end: float
    # As read by the player: the duration typed by an admin can be missing or wrong.
    duration_s: float
    occurred_at: datetime
    session_id: uuid.UUID
    recommendation_id: uuid.UUID | None


def completion(intervals: Iterable[Range[Decimal]], duration_s: float) -> float:
    """Share of the video that was watched. The intervals must not overlap."""
    end = Decimal(str(duration_s))
    seconds = Decimal(0)
    for interval in intervals:
        if interval.lower is not None and interval.upper is not None:
            seconds += max(Decimal(0), min(interval.upper, end) - interval.lower)
    return min(1.0, float(seconds / end))


def add(db: Session, user_id: uuid.UUID, heartbeats: Sequence[Heartbeat]) -> None:
    """In the caller's transaction, so that events and watched time never disagree."""
    by_content: dict[uuid.UUID, list[Heartbeat]] = defaultdict(list)
    for heartbeat in heartbeats:
        by_content[heartbeat.content_id].append(heartbeat)
    # Always in the same order: two batches must not wait for each other.
    for content_id in sorted(by_content):
        _add_to_one(db, user_id, sorted(by_content[content_id], key=lambda h: h.occurred_at))


def _add_to_one(db: Session, user_id: uuid.UUID, heartbeats: list[Heartbeat]) -> None:
    last = heartbeats[-1]
    key = {"user_id": user_id, "content_id": last.content_id}
    for heartbeat in heartbeats:
        new = insert(Progress).values(
            **key,
            # Only for a new row: the player saves the position itself.
            last_position_s=int(last.end),
            duration_s=last.duration_s,
            watched_intervals=MultiRange(
                [Range(Decimal(str(heartbeat.start)), Decimal(str(heartbeat.end)))]
            ),
        )
        # PostgreSQL merges the intervals and locks the row until the end of the transaction.
        merged = db.execute(
            new.on_conflict_do_update(
                index_elements=[Progress.user_id, Progress.content_id],
                set_={
                    "watched_intervals": Progress.watched_intervals.op("+")(
                        new.excluded.watched_intervals
                    ),
                    "duration_s": new.excluded.duration_s,
                    "updated_at": func.now(),
                },
            ).returning(Progress.watched_intervals)
        ).scalar_one()
    share = completion(merged, last.duration_s)
    db.execute(
        update(Progress)
        .where(Progress.user_id == user_id, Progress.content_id == last.content_id)
        .values(completion=share)
        .execution_options(synchronize_session=False)
    )
    if share >= COMPLETE_AT:
        # A unique index allows one for each learner and video.
        complete = insert(Event).values(
            **key,
            id=uuid.uuid4(),
            type=EventType.COMPLETE,
            value=round(share, 3),
            session_id=last.session_id,
            recommendation_id=last.recommendation_id,
            occurred_at=last.occurred_at,
        )
        db.execute(complete.on_conflict_do_nothing())
