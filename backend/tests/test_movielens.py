"""With made-up files in the format of MovieLens: the real ones are not in the repository."""

import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from app import movielens as command
from app.recommenders import movielens, registry
from app.recommenders.options import ListOptions
from app.services import evaluation
from app.services.evaluation import SPLITS

START = datetime(2010, 6, 1, tzinfo=UTC)
MOVIES = [
    "1,Heat (1995),Action|Crime",
    '2,"Godfather, The (1972)",Crime|Drama',
    "10,Été à Paris (2001),Romance",
    "11,Made later (2010),Sci-Fi|Action",
    "12,Never rated (1999),(no genres listed)",
    "13,No year,Film-Noir",
]
HEADERS = {"movies": "movieId,title,genres", "ratings": "userId,movieId,rating,timestamp"}


def line(user: int, movie: int, value: float, day: float) -> str:
    return f"{user},{movie},{value},{int((START + timedelta(days=day)).timestamp())}"


def archive(
    folder: Path, ratings: Sequence[str], movies: Sequence[str] = MOVIES, header: str = ""
) -> Path:
    path = folder / "ml.zip"
    with zipfile.ZipFile(path, "w") as file:
        for name, rows in (("movies", movies), ("ratings", ratings)):
            text = "\n".join([header or HEADERS[name], *rows, ""])
            file.writestr(f"ml/{name}.csv", text)
    return path


SMALL = [line(2, 1, 4.5, 2), line(1, 2, 2.0, 1), line(1, 1, 4.0, 1), line(1, 11, 5.0, 3)]


def test_files_are_read(tmp_path: Path) -> None:
    ratings = movielens.read(archive(tmp_path, SMALL))
    assert ratings.user_ids == ["00000001", "00000002"]
    titles = [m.item.title for m in ratings.movies]
    assert titles[1:3] == ["Godfather, The (1972)", "Été à Paris (2001)"]
    assert [m.year for m in ratings.movies] == [1995, 1972, 2001, 2010, 1999, None]
    items = [m.item for m in ratings.movies]
    assert (items[3].category, items[3].tags) == ("sci-fi", ("action", "sci-fi"))
    assert (items[4].category, items[4].tags) == ("none", ())
    # Oldest first, whatever the order of the file.
    assert ratings.value.tolist() == [4.0, 2.0, 4.5, 5.0]


def test_nothing_from_the_future(tmp_path: Path) -> None:
    ratings = movielens.read(archive(tmp_path, SMALL))
    cutoff = START + timedelta(days=2)
    data = movielens.load(ratings, cutoff)
    evaluation.check_no_future(data, cutoff)
    assert data.user_ids == ["00000001"]  # the other one rated at the cutoff: too late
    # Movie 11 came out that year and was not rated yet. Movie 13 has no year.
    assert [item.title[:4] for item in data.items] == ["Heat", "Godf", "Été ", "Neve"]
    assert data.ratings.toarray().tolist() == [[4, 2, 0, 0]]
    assert len(data.events) == 2

    later = movielens.load(ratings, START + timedelta(days=4))
    assert "Made later (2010)" in [item.title for item in later.items]


def test_what_there_is_to_find(tmp_path: Path) -> None:
    ratings = movielens.read(archive(tmp_path, [*SMALL, line(1, 10, 3.5, 4), line(1, 12, 4, 5)]))
    start, end = START + timedelta(days=2), START + timedelta(days=5)
    period = movielens.load_period(ratings, start, end)
    problem = evaluation.pose(movielens.load(ratings, start), period)
    one, two = (problem.learners.get(id_) for id_ in ratings.user_ids)
    # Movie 11 did not exist at the start, 10 was not liked, and 12 was rated after the end.
    assert one is None
    assert two is not None
    assert two.relevant == {"00000001"}
    assert problem.cold_learners == {"00000002"}
    # What was rated before is seen, even when it was disliked.
    answers = evaluation._answers(period)["00000001"]
    assert answers.finished == {"00000001", "00000002"}


def test_the_split_is_the_one_of_the_platform(tmp_path: Path) -> None:
    ratings = movielens.read(archive(tmp_path, [line(user, 1, 4, user) for user in range(1, 101)]))
    days = [(moment - START).days for moment in movielens.boundaries(ratings, (0.7, 0.85))]
    assert days == [70, 85]  # like percentile_disc, the first moment with at least this share


@pytest.mark.parametrize(
    ("ratings", "movies", "message"),
    [
        ([], MOVIES, "no rating"),
        ([line(1, 99, 4, 1)], MOVIES, r"ratings\.csv, row 2: this movie is not"),
        ([line(1, 1, 4, 1), line(1, 1, 3, 2)], MOVIES, "row 3: this person rated"),
        ([line(1, 1, 4.2, 1)], MOVIES, "row 2: a value is invalid"),
        ([line(1, 1, 0, 1)], MOVIES, "row 2: a value is invalid"),
        (["1,1,nan,5"], MOVIES, "row 2: a value is invalid"),
        (["x,1,4,5"], MOVIES, "row 2: a value is invalid"),
        (["1,1,4"], MOVIES, "line 2: 4 values expected"),
        (SMALL, [*MOVIES, MOVIES[0]], "row 8: this movie appears twice"),
        (SMALL, ["x,Heat,Action"], "row 2: the number is invalid"),
        (SMALL, ['1,"Heat,Action'], "damaged"),
    ],
)
def test_wrong_content(tmp_path: Path, ratings: list[str], movies: list[str], message: str) -> None:
    with pytest.raises(movielens.Unreadable, match=message):
        movielens.read(archive(tmp_path, ratings, movies))


def test_wrong_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = archive(tmp_path, SMALL)
    cut = tmp_path / "cut.zip"
    cut.write_bytes(good.read_bytes()[:-40])
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as file:
        file.writestr("readme.txt", "hello")
    for path, message in (
        (tmp_path / "absent.zip", "does not exist"),
        (cut, "damaged"),
        (other, "movies.csv is missing"),
        (archive(tmp_path, SMALL, header="movieId,title"), "must start with the columns"),
    ):
        with pytest.raises(SystemExit, match=message):
            command.main([str(path)])
    # Nothing is written in place of the report.
    assert capsys.readouterr().out == ""


def test_a_report_needs_three_parts(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="Not enough ratings"):
        command.main([str(archive(tmp_path, [line(1, 1, 4, 1), line(2, 1, 4, 1)]))])


@pytest.fixture
def crowd(tmp_path: Path) -> Path:
    """40 people who like one half of 60 movies, each during 3 weeks."""
    rng = np.random.default_rng(0)
    movies = [f"{i},Film {i} (1990),{'Action' if i % 2 else 'Drama'}" for i in range(1, 61)]
    ratings = []
    for user in range(1, 41):
        for movie in rng.choice(60, 25, replace=False) + 1:
            liked = movie % 2 == user % 2
            day = user + rng.uniform(0, 21)
            ratings.append(line(user, int(movie), 4.5 if liked else 2.0, round(day, 3)))
    return archive(tmp_path, ratings, movies)


def test_the_report(crowd: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command.main([str(crowd)])
    first = capsys.readouterr().out
    command.main([str(crowd)])
    assert capsys.readouterr().out == first  # no time nor date in it

    sections = first.split("\n## ")
    parts = [part for section in sections[1:3] for part in section.split("\n### ")[1:]]
    assert len(parts) == 4
    # Everyone is known in the split by person.
    assert ["known people" in part for part in parts] == [True, True, False, False]
    predicting = {
        registry.get(name).label
        for name in (
            "bayesian_average",
            "bias_only",
            "sgd_factorization",
            "explicit_als",
            "user_knn",
            "item_knn",
        )
    }
    for section in parts:
        section, ratings = section.split("\n#### Predicted ratings\n")
        cells = [row.split(" | ") for row in ratings.splitlines() if row.startswith("| ")][2:]
        assert {row[0][2:] for row in cells} == predicting
        maes = [float(row[1].split()[0]) for row in cells]
        assert maes == sorted(maes)
        # People of one taste all give 4.5 or 2.0 here: neighbors can be exact.
        assert all(0 <= mae < 4.5 for mae in maes)
        bayesian = maes[[row[0][2:] for row in cells].index("Bayesian average")]
        for row, mae in zip(cells, maes, strict=True):
            if abs(mae - bayesian) > 0.1:  # the difference has the sign of the gap
                assert (float(row[2].strip("*").split()[0]) > 0) == (mae > bayesian)
        rows = [row for row in section.splitlines() if row.startswith("| ")][2:]
        names = [row.split(" | ")[0][2:] for row in rows]
        assert sorted(name.removesuffix(" \\*") for name in names) == sorted(
            algorithm.label for algorithm in registry.all_algorithms()
        )
        # Only those that cannot say anything without clicks or plays.
        assert {name for name in names if name.endswith("\\*")} == {
            "Smoothed click rate \\*",
            "Video signals \\*",
        }

    compared = next(s for s in sections if s.startswith("Settings compared")).split("\n### ")[1:]
    for (name, choices), section in zip(command.SETTINGS.items(), compared, strict=True):
        assert section.startswith(registry.get(name).label)
        validation, test = section.split("| Best of them")
        lines = [line.split(" | ") for line in validation.splitlines() if line.startswith("| ")]
        found = {cells[0]: float(cells[1].split()[0]) for cells in lines[2:]}
        assert len(found) == len(choices)
        # Chosen on validation, and only this one is measured on the test part.
        (tested,) = [line for line in test.splitlines() if line.startswith("| ")][1:]
        assert found[tested.split(" | ")[0]] == max(found.values())
    assert "Harper" in first
    assert "SHA-256" in first


def test_tastes_are_found(crowd: Path) -> None:
    """Genres tell everything here: an algorithm that reads them must beat Popularity."""
    ratings = movielens.read(crowd)
    start, end = movielens.parts(ratings, SPLITS["70/15/15"])["validation"]
    problem = evaluation.pose(
        movielens.load(ratings, start), movielens.load_period(ratings, start, end)
    )

    def ndcg(name: str) -> float:
        algorithm = registry.get(name)
        options = ListOptions(diversity_lambda=1, max_per_category=50)
        found = evaluation.measure(problem, algorithm, algorithm.params_model(), options, [10])
        return float(np.nanmean(found.columns["ndcg", 10]))

    assert ndcg("tag_multi_hot") > ndcg("unique_learners") * 1.3


# Split by person


def test_each_person_is_cut_in_the_order_of_time(tmp_path: Path) -> None:
    movies = [f"{i},Film {i} (1990),Drama" for i in range(1, 11)]
    rows = [
        # Ten ratings, the last movies first. Another person, who came much later, has three.
        *(line(1, movie, 4, 20 - movie) for movie in range(1, 11)),
        *(line(2, movie, 4, 500) for movie in (3, 1, 2)),  # in the same second
        line(3, 1, 4, 900),
    ]
    ratings = movielens.read(archive(tmp_path, rows, movies))
    part = movielens.shares_by_person(ratings, (0.7, 0.85))
    found: dict[int, list[list[int]]] = {}
    for user in range(3):
        mine = ratings.user == user
        found[user] = [(ratings.movie[mine & (part == p)] + 1).tolist() for p in range(3)]
    assert found == {
        0: [[10, 9, 8, 7, 6, 5, 4], [3, 2], [1]],
        1: [[1, 2, 3], [], []],
        2: [[1], [], []],  # too few to be measured, enough to learn from
    }


def test_by_person_only_their_own_future_is_hidden(tmp_path: Path) -> None:
    movies = [f"{i},Film {i} (1990),Drama" for i in range(1, 11)]
    rows = [line(user, movie, 4, user * 100 + movie) for user in (1, 2) for movie in range(1, 11)]
    ratings = movielens.read(archive(tmp_path, rows, movies))
    part = movielens.shares_by_person(ratings, (0.7, 0.85))
    train = movielens.load_by_person(ratings, part)
    assert train.ratings.toarray().tolist() == [[4] * 7 + [0] * 3] * 2

    for which, expected, seen in ((1, {8, 9}, 7), (2, {10}, 9)):
        problem = evaluation.pose(train, movielens.period_by_person(ratings, part, which))
        assert problem.cold_learners == set()
        for learner in problem.learners.values():
            assert {int(id_) for id_ in learner.relevant} == expected
            # On the test part, what came in validation is already seen.
            assert {int(id_) for id_ in learner.finished} == set(range(1, seen + 1))
