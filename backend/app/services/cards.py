"""What every learner sees of a content: the same for everyone, so it is kept in memory.

Each request still asks the database which contents are published, and when each was last changed.
A content is read again when that moment is not the one kept, so a change shows at once. Whatever
changes a content, its tags included, must change `updated_at`.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ARRAY, Uuid, any_, cast, select
from sqlalchemy.orm import Session, defer, selectinload

from app.models import Content, Status
from app.recommenders.listing import LEVELS, Info
from app.schemas.catalog import ContentSummary


@dataclass(frozen=True)
class Card:
    changed_at: datetime
    info: Info  # what the rules of a list need
    summary: ContentSummary  # shared between requests: copy it before adding anything


class Cards:
    """At most one card for each content of the catalog."""

    def __init__(self) -> None:
        self._kept: dict[uuid.UUID, Card] = {}

    def clear(self) -> None:
        self._kept = {}

    def published(self, db: Session, ids: Sequence[str]) -> dict[str, Card]:
        """Those that learners may see now. The others are left out."""
        asked = [uuid.UUID(id_) for id_ in ids]
        rows = db.execute(
            select(Content.id, Content.updated_at).where(
                # One array: thousands of separate values are slow to send.
                Content.id == any_(cast(asked, ARRAY(Uuid))),
                Content.status == Status.PUBLISHED,
            )
        ).all()
        kept = self._kept
        found = {
            id_: card
            for id_, changed_at in rows
            if (card := kept.get(id_)) is not None and card.changed_at == changed_at
        }
        if missing := [id_ for id_, _ in rows if id_ not in found]:
            found |= (read := _read(db, missing))
            kept.update(read)
        return {str(id_): found[id_] for id_ in asked if id_ in found}


def _read(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, Card]:
    # The content comes first, its tags after: a change in between leaves the older moment on the
    # card, which is then read again by the next request.
    contents = db.scalars(
        select(Content)
        .where(Content.id == any_(cast(ids, ARRAY(Uuid))), Content.status == Status.PUBLISHED)
        .options(
            selectinload(Content.category),
            selectinload(Content.tags),
            defer(Content.transcript, raiseload=True),  # long, and not in a card
        )
    )
    return {
        content.id: Card(
            changed_at=content.updated_at,
            info=Info(
                content.category_id,
                LEVELS.index(content.level),
                frozenset(tag.id for tag in content.tags),
            ),
            summary=ContentSummary.model_validate(content),
        )
        for content in contents
    }


cards = Cards()
