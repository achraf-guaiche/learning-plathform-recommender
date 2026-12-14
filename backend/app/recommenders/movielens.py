"""MovieLens, as if its movies were contents and its people were learners.

F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context.
https://doi.org/10.1145/2827872

Only for the offline evaluation: nothing is written to the database. What its files say, and what
is assumed:
- A rating means that the movie was opened at that moment. Nothing tells when it was watched.
- Genres are tags, and the first one is the category.
- A movie exists from the year after its release, or from its first rating. Suggesting a movie that
  is not out yet would be knowing the future.
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import csr_array

from app.models import EventType, Level
from app.recommenders.dataset import EVENT_TYPES, Dataset, Events, Item, Outcome, Period

YEAR = re.compile(r"\((\d{4})\)\s*$")
NO_GENRE = "(no genres listed)"
RATINGS = {n / 2 for n in range(1, 11)}


class Unreadable(Exception):
    """The message is written for the person who runs the command."""


@dataclass(frozen=True)
class Movie:
    item: Item
    year: int | None


@dataclass(frozen=True)
class Ratings:
    """One row per rating, oldest first. Users and movies are positions in the lists."""

    user_ids: list[str]
    movies: list[Movie]
    user: NDArray[np.int32]
    movie: NDArray[np.int32]
    value: NDArray[np.float32]
    at: NDArray[np.int64]  # seconds since 1970

    @property
    def end(self) -> datetime:
        return _moment(int(self.at[-1]) + 1)


def _moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def _id(text: str) -> str:
    """As long as each other, so that they sort like numbers."""
    number = int(text)
    if not 0 < number < 10**8:
        raise ValueError
    return f"{number:08d}"


def _rows(archive: zipfile.ZipFile, name: str, columns: Sequence[str]) -> Iterator[list[str]]:
    paths = [path for path in archive.namelist() if path.rsplit("/", 1)[-1] == name]
    if len(paths) != 1:
        raise Unreadable(f"{name} is missing from the archive.")
    with archive.open(paths[0]) as file:
        reader = csv.reader(io.TextIOWrapper(file, "utf-8", newline=""), strict=True)
        if next(reader, None) != list(columns):
            raise Unreadable(f"{name} must start with the columns {', '.join(columns)}.")
        for row in reader:
            if len(row) != len(columns):
                raise Unreadable(f"{name}, line {reader.line_num}: {len(columns)} values expected.")
            yield row


def _movie(movie_id: str, title: str, genres: str) -> Movie:
    names = [] if genres == NO_GENRE else genres.split("|")
    tags = tuple(sorted(name.lower().replace(" ", "-") for name in names))
    year = YEAR.search(title)
    return Movie(
        Item(
            id=_id(movie_id),
            type="video",
            title=title,
            description="",
            transcript="",
            level=Level.BEGINNER,
            language="en",
            category=names[0].lower() if names else "none",
            tags=tags,
            duration_s=None,
            published_at=None,
        ),
        int(year[1]) if year else None,
    )


def read(path: Path) -> Ratings:
    """The archive as GroupLens publishes it. A damaged one is refused, never half read."""
    try:
        with zipfile.ZipFile(path) as archive:
            return _read(archive)
    except FileNotFoundError:
        raise Unreadable(f"{path} does not exist.") from None
    except (zipfile.BadZipFile, EOFError, UnicodeDecodeError, csv.Error, OSError) as exc:
        raise Unreadable(f"{path} is damaged ({type(exc).__name__}). Download it again.") from None


def _read(archive: zipfile.ZipFile) -> Ratings:
    movies: dict[str, Movie] = {}
    for line, row in enumerate(_rows(archive, "movies.csv", ("movieId", "title", "genres")), 2):
        try:
            movie = _movie(*row)
        except ValueError:
            raise Unreadable(f"movies.csv, row {line}: the number is invalid.") from None
        if movie.item.id in movies:
            raise Unreadable(f"movies.csv, row {line}: this movie appears twice.")
        movies[movie.item.id] = movie

    found: dict[tuple[str, str], tuple[int, float]] = {}
    columns = ("userId", "movieId", "rating", "timestamp")
    for line, row in enumerate(_rows(archive, "ratings.csv", columns), 2):
        try:
            key, value, at = (_id(row[0]), _id(row[1])), float(row[2]), int(row[3])
            if value not in RATINGS or not 0 < at < 2**32:
                raise ValueError
        except ValueError:
            raise Unreadable(f"ratings.csv, row {line}: a value is invalid.") from None
        if key[1] not in movies:
            raise Unreadable(f"ratings.csv, row {line}: this movie is not in movies.csv.")
        if key in found:
            raise Unreadable(f"ratings.csv, row {line}: this person rated this movie twice.")
        found[key] = at, value
    if not found:
        raise Unreadable("ratings.csv has no rating.")

    user_ids, movie_ids = sorted({user for user, _ in found}), sorted(movies)
    users = {id_: i for i, id_ in enumerate(user_ids)}
    positions = {id_: i for i, id_ in enumerate(movie_ids)}
    # Many ratings have the same second: the order must not depend on the file.
    rows = sorted((at, users[u], positions[m], value) for (u, m), (at, value) in found.items())
    return Ratings(
        user_ids=user_ids,
        movies=[movies[id_] for id_ in movie_ids],
        user=np.array([row[1] for row in rows], dtype=np.int32),
        movie=np.array([row[2] for row in rows], dtype=np.int32),
        value=np.array([row[3] for row in rows], dtype=np.float32),
        at=np.array([row[0] for row in rows], dtype=np.int64),
    )


def boundaries(ratings: Ratings, shares: Sequence[float]) -> list[datetime]:
    """The moments when these shares of the ratings existed, as `dataset.boundaries` does."""
    at = ratings.at
    return [_moment(int(at[max(int(np.ceil(share * len(at))) - 1, 0)])) for share in shares]


def _catalog(ratings: Ratings, moment: datetime) -> list[int]:
    """Positions of the movies that existed."""
    rated = set(ratings.movie[ratings.at < moment.timestamp()].tolist())
    return [
        i
        for i, movie in enumerate(ratings.movies)
        if i in rated or (movie.year is not None and movie.year < moment.year)
    ]


def load(ratings: Ratings, cutoff: datetime) -> Dataset:
    """What an algorithm may learn from: nothing from the cutoff onwards."""
    return _dataset(ratings, ratings.at < cutoff.timestamp(), cutoff)


def _dataset(ratings: Ratings, before: NDArray[np.bool_], cutoff: datetime) -> Dataset:
    kept = _catalog(ratings, cutoff)
    column = np.full(len(ratings.movies), -1, dtype=np.int32)
    column[kept] = np.arange(len(kept), dtype=np.int32)
    people = np.unique(ratings.user[before])
    user = np.searchsorted(people, ratings.user[before]).astype(np.int32)
    item = column[ratings.movie[before]]
    shape = (len(people), len(kept))
    nothing = csr_array(shape, dtype=np.float32)
    return Dataset(
        cutoff=cutoff,
        user_ids=[ratings.user_ids[i] for i in people],
        interests=[()] * len(people),
        simulated=np.zeros(len(people), dtype=np.bool_),
        items=[ratings.movies[i].item for i in kept],
        events=Events(
            user=user,
            item=item,
            type=np.full(len(user), EVENT_TYPES.index(EventType.OPEN), dtype=np.int8),
            value=np.full(len(user), np.nan, dtype=np.float32),
            at=ratings.at[before] * 1_000_000,
        ),
        completion=nothing,
        ratings=csr_array((ratings.value[before], (user, item)), shape=shape),
        likes=nothing,
        favorites=nothing,
        not_interested=nothing,
    )


def load_period(ratings: Ratings, start: datetime, end: datetime) -> Period:
    """Who rated what until the end, and the movies that existed at the start."""
    outcomes = []
    for user, movie, value, at in zip(
        ratings.user.tolist(),
        ratings.movie.tolist(),
        ratings.value.tolist(),
        ratings.at.tolist(),
        strict=True,
    ):
        moment = _moment(at)
        if moment >= end:
            break
        # Rated before: already seen, so never suggested nor expected, whatever the rating.
        kind = "complete" if moment < start else "rating"
        outcomes.append(
            Outcome(ratings.user_ids[user], ratings.movies[movie].item.id, kind, value, moment)
        )
    return Period(
        start=start,
        end=end,
        items=[ratings.movies[i].item for i in _catalog(ratings, start)],
        simulated={outcome.user_id: False for outcome in outcomes},
        outcomes=outcomes,
    )


def parts(ratings: Ratings, shares: Sequence[float]) -> dict[str, tuple[datetime, datetime]]:
    """Start and end of validation and test. Algorithms learn until the first start."""
    first, second = boundaries(ratings, shares)
    if not first < second < ratings.end - timedelta(seconds=1):
        raise Unreadable("Not enough ratings to cut them in three parts.")
    return {"validation": (first, second), "test": (second, ratings.end)}


# Split by person: everyone is known, but the order between people is lost.


def shares_by_person(ratings: Ratings, shares: Sequence[float]) -> NDArray[np.int8]:
    """0 for the first ratings of each person, then 1 and 2, in the order of time.

    In the same second, by movie: the files do not tell which one came first.
    """
    # Stable, so each person keeps the order of `ratings`.
    order = np.argsort(ratings.user, kind="stable")
    counts = np.bincount(ratings.user, minlength=len(ratings.user_ids))
    starts = np.cumsum(counts) - counts
    people = ratings.user[order]
    rank = np.arange(len(order)) - starts[people]
    part = np.zeros(len(order), dtype=np.int8)
    for share in shares:
        part[order] += (rank >= np.ceil(share * counts[people])).astype(np.int8)
    return part


def load_by_person(ratings: Ratings, part: NDArray[np.int8]) -> Dataset:
    """The first ratings of everyone. Those of others can be later than what must be found."""
    return _dataset(ratings, part == 0, ratings.end)


def period_by_person(ratings: Ratings, part: NDArray[np.int8], which: int) -> Period:
    """The same question for everyone: what comes next, after what they rated until then?"""
    moment = ratings.end
    earlier = moment - timedelta(seconds=1)
    outcomes = [
        # Only before or after matters here, not the date.
        Outcome(
            ratings.user_ids[user],
            ratings.movies[movie].item.id,
            "complete" if own < which else "rating",
            value,
            earlier if own < which else moment,
        )
        for user, movie, value, own in zip(
            ratings.user.tolist(),
            ratings.movie.tolist(),
            ratings.value.tolist(),
            part.tolist(),
            strict=True,
        )
        if own <= which
    ]
    return Period(
        start=moment,
        end=moment,
        items=[ratings.movies[i].item for i in _catalog(ratings, moment)],
        simulated={outcome.user_id: False for outcome in outcomes},
        outcomes=outcomes,
    )
