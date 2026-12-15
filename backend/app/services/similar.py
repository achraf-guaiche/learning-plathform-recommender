"""Which contents resemble each other. The same for everyone, so it needs no training.

The index is made in the background, in the memory of the API, whenever the published catalog
changes. Until it is ready, "Similar content" compares tags only.
"""

import logging
import threading
import time
from collections.abc import Collection, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import Content, Status
from app.recommenders.base import Scored, best
from app.recommenders.dataset import Item, published_items
from app.recommenders.features import BlockParams, blocks

logger = logging.getLogger(__name__)

# Below, two contents only share common words.
MIN_SCORE = 0.15
# Someone who edits ten contents in a row does not start ten calculations.
REBUILD_AFTER_S = 30

# How many contents are published, and the last change.
Signature = tuple[int, datetime | None]


class Index:
    def __init__(self, items: Sequence[Item]) -> None:
        self._ids = [item.id for item in items]
        self._position = {id_: i for i, id_ in enumerate(self._ids)}
        self._rows, _ = blocks(items, BlockParams())

    def closest(self, content_id: str, n: int, hidden: Collection[str]) -> list[Scored] | None:
        """Best first. None when this content is not in the index."""
        position = self._position.get(content_id)
        if position is None:
            return None
        # As a dense vector: ten times faster than the product of two sparse matrices.
        scores = np.asarray(self._rows @ self._rows[[position]].toarray().ravel())
        scores[scores < MIN_SCORE] = np.nan
        scores[position] = np.nan
        scores[[self._position[id_] for id_ in hidden if id_ in self._position]] = np.nan
        return best(self._ids, scores, n)


class IndexCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._builder = ThreadPoolExecutor(1, "similar-index")
        self._building: Future[None] | None = None
        self._index: Index | None = None
        self._signature: Signature | None = None
        self._tried_at = -float(REBUILD_AFTER_S)

    def build(self, db: Session) -> None:
        # Before reading: a change during the reading is noticed at the next request.
        signature = _signature(db)
        index = Index(published_items(db))
        self._index, self._signature = index, signature

    def _build_alone(self) -> None:
        started = time.monotonic()
        try:
            with Session(get_engine()) as db:
                self.build(db)
        except Exception as exc:
            logger.warning("similar contents not ready", extra={"error": type(exc).__name__})
        else:
            seconds = round(time.monotonic() - started, 2)
            logger.info("similar contents ready", extra={"duration_s": seconds})

    def get(self, db: Session) -> Index | None:
        """The index, or the previous one while the next is made. None before the first."""
        if self._signature is None or self._signature != _signature(db):
            with self._lock:
                idle = self._building is None or self._building.done()
                if idle and time.monotonic() - self._tried_at >= REBUILD_AFTER_S:
                    self._tried_at = time.monotonic()
                    self._building = self._builder.submit(self._build_alone)
        return self._index


def _signature(db: Session) -> Signature:
    count, last = db.execute(
        select(func.count(), func.max(Content.updated_at)).where(Content.status == Status.PUBLISHED)
    ).one()
    return count, last


index = IndexCache()
