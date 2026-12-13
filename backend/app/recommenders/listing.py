"""How scores become a list: the same code for learners and for the offline evaluation."""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.models import Level
from app.recommenders.base import Scored
from app.recommenders.options import WINDOW, Candidate, ListOptions, pick

LEVELS = list(Level)


@dataclass(frozen=True)
class Info:
    category: str
    level: int  # position in LEVELS
    tags: frozenset[str]


class Catalog(Protocol):
    def describe(self, ids: Sequence[str]) -> Mapping[str, Info]:
        """Only the contents that may be shown. The others are left out."""

    def count_categories(self) -> int: ...


def allowed_levels(options: ListOptions, highest: int | None) -> range | None:
    """From the highest level finished to the next one. None: every level."""
    if options.level_filter == "off" or highest is None:
        return None
    return range(highest, highest + 2)


@dataclass
class Listing:
    """One list being made."""

    catalog: Catalog
    n: int
    options: ListOptions
    excluded: Collection[str]
    chosen: list[Candidate] = field(default_factory=list)
    _known: dict[str, Info | None] = field(default_factory=dict)
    _bounded: bool = False

    def _describe(self, ids: Sequence[str]) -> None:
        if new := [id_ for id_ in ids if id_ not in self._known]:
            found = self.catalog.describe(new)
            self._known.update({id_: found.get(id_) for id_ in new})

    def add(self, ranked: Callable[[int], list[Scored]], levels: range | None) -> int:
        """Complete the list from a ranking, asked for its first k contents. Returns how many."""
        before = len(self.chosen)
        asked = WINDOW + len(self.excluded) + before
        while len(self.chosen) < self.n:
            ranking = ranked(asked)
            left = [s for s in ranking if s.content_id not in self.excluded]
            self._describe([s.content_id for s in left])
            pool = [
                Candidate(s.content_id, s.score, info.category, info.tags)
                for s in left
                if (info := self._known[s.content_id]) is not None
                and (levels is None or info.level in levels)
            ]
            chosen = pick(pool, self.chosen[:before], self.n, self.options)
            if len(chosen) >= self.n or len(ranking) < asked:
                self.chosen = chosen
                break
            if not self._bounded:
                # No need to read the whole catalog for more than the category limit allows.
                self._bounded = True
                most = self.catalog.count_categories() * self.options.max_per_category
                self.n = min(self.n, most)
                continue
            asked *= 4
        return len(self.chosen) - before

    def complete(self, popular: Sequence[Scored], levels: range | None) -> int:
        """The fallback. Returns how many contents it added."""
        added = self.add(lambda k: list(popular[:k]), levels)
        if levels is not None and levels.start > 0:
            # Never harder; easier is better than nothing.
            added += self.add(lambda k: list(popular[:k]), range(levels.start))
        return added
