from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.sparse import csr_array

from app.recommenders import artifact, registry
from app.recommenders.algorithms import neighbors
from app.recommenders.dataset import Dataset
from tests.test_recommenders import small_dataset

Table = dict[str, dict[str, float]]

# Section 3 of chapter 4: six people, eight movies, 24 ratings.
STREAM: Table = {
    "Yasmine": {"Inception": 5, "Interstellar": 4, "Le Roi Lion": 3},
    "Omar": {"Inception": 4, "Casablanca": 3, "Parasite": 5, "Pulp Fiction": 4},
    "Salma": {"Casablanca": 5, "Parasite": 4, "Le Roi Lion": 5, "Harry Potter": 3, "Amélie": 5},
    "Karim": {"Inception": 5, "Interstellar": 5, "Pulp Fiction": 5},
    "Nadia": {"Casablanca": 4, "Interstellar": 3, "Parasite": 5, "Le Roi Lion": 4, "Amélie": 4},
    "Youssef": {"Inception": 2, "Parasite": 1, "Pulp Fiction": 3, "Harry Potter": 5},
}
# Section 7.
SMALL: Table = {
    "u": {"A": 5, "B": 3, "C": 1},
    "v": {"A": 4, "B": 3, "C": 2, "D": 5},
    "w": {"A": 5, "B": 3, "C": 1, "D": 2},
}


def world(table: Table) -> Dataset:
    users = sorted(table)
    items = sorted({item for rated in table.values() for item in rated})
    values = np.zeros((len(users), len(items)), dtype=np.float32)
    for user, rated in table.items():
        for item, rating in rated.items():
            values[users.index(user), items.index(item)] = rating
    data = small_dataset(len(users), len(items))
    return replace(
        data,
        user_ids=users,
        items=[replace(i, id=id_, title=id_) for i, id_ in zip(data.items, items, strict=True)],
        ratings=csr_array(values),
    )


def fitted(name: str, table: Table | Dataset, **params: Any) -> Any:
    algorithm = registry.get(name)
    model = algorithm()
    data = table if isinstance(table, Dataset) else world(table)
    model.fit(data, algorithm.params_model.model_validate(params))
    return model


def scores(model: Any, user: str) -> dict[str, float]:
    return {s.content_id: s.score for s in model.recommend(user, 100)}


# Values of the course


def test_user_knn_gives_the_values_of_the_course() -> None:
    """Section 7 and TP 1."""
    two = fitted("user_knn", SMALL, k=2)
    assert two._similar(0).tolist() == pytest.approx([0, 0.6, 0.6])
    assert scores(two, "u") == {"D": 3.375}
    # Equal weights: the first id is the neighbor.
    assert scores(fitted("user_knn", SMALL, k=1), "u") == {"D": 4.5}
    # Someone who gives the same rating to everything has no Pearson similarity.
    flat = SMALL | {"v": {"A": 3, "B": 3, "C": 3, "D": 5}}
    assert scores(fitted("user_knn", flat, k=2), "u") == {"D": 2.25}


def test_pearson_compares_what_is_preferred() -> None:
    """Sections 4 and 7: opposite variations, although both rated everything well."""
    pair = {name: STREAM[name] for name in ("Nadia", "Salma")}
    pearson = fitted("user_knn", pair)
    assert pearson._similar(0).tolist() == [0, 0]
    cosine = fitted("user_knn", pair, similarity="cosine", shrinkage=0)
    # [5, 4, 5, 5] and [4, 5, 4, 4]
    assert cosine._similar(0)[1] == pytest.approx(80 / np.sqrt(91 * 73), abs=1e-6)


def test_yasmine_and_parasite() -> None:
    """Section 7: no neighbor with Pearson, Nadia with the cosine. Section 8: one with Item-KNN."""
    pearson = fitted("user_knn", STREAM)
    assert pearson.predict_rating("Yasmine", "Parasite") is None
    assert "Parasite" not in scores(pearson, "Yasmine")
    cosine = fitted("user_knn", STREAM, similarity="cosine")
    assert cosine.predict_rating("Yasmine", "Parasite") == 5  # 4 + (5 - 4)
    item = fitted("item_knn", STREAM)
    assert item.predict_rating("Yasmine", "Parasite") == 5
    assert item.explain("Yasmine", "Parasite") == "Rated like “Inception”, which you liked"


def test_item_knn_gives_the_values_of_the_course() -> None:
    """Section 8."""
    names = ("Inception", "Parasite")
    for shrinkage, expected in ((0, 0.868243), (2, 0.434122)):
        model = fitted("item_knn", STREAM, shrinkage=shrinkage)
        inception, parasite = (model.content_ids.index(name) for name in names)
        assert model.similar[inception, parasite] == pytest.approx(expected, abs=1e-6)
        assert model.similar[parasite, inception] == model.similar[inception, parasite]
        assert model.similar[parasite, parasite] == 0
    # Interstellar was rated by one person who also rated Parasite, and Le Roi Lion is opposite.
    for name in ("Interstellar", "Le Roi Lion"):
        assert model.similar[parasite, model.content_ids.index(name)] == 0


# Against the program of the course


def by_the_course(table: Table, user: str, item: str, method: str, **settings: Any) -> float | None:
    """`KNN.predict` of TP_Chapitre_4.py, without its fallback and its limits."""
    means = {u: sum(r.values()) / len(r) for u, r in table.items()}
    columns: Table = {}
    for u, rated in table.items():
        for i, rating in rated.items():
            columns.setdefault(i, {})[u] = rating - means[u]
    found = []
    for other in sorted(columns[item] if method == "user" else table[user]):
        if other in (user, item):
            continue
        if method == "user":
            a, b, residual = table[user], table[other], table[other][item] - means[other]
        else:
            a, b, residual = columns[item], columns[other], table[user][other] - means[user]
        common = sorted(a.keys() & b.keys())
        n = len(common)
        if n < settings["min_support"]:
            continue
        x, y = np.array([a[i] for i in common]), np.array([b[i] for i in common])
        if method == "user" and settings["similarity"] == "pearson":
            x, y = x - x.mean(), y - y.mean()
        length = np.sqrt((x * x).sum() * (y * y).sum())
        if length <= 1e-12:
            continue
        weight = round(float((x * y).sum() / length * n / (n + settings["shrinkage"])), 6)
        if weight > 0:
            found.append((-weight, other, residual))
    nearest = sorted(found)[: settings["k"]]
    if not nearest:
        return None
    total = sum(weight for weight, _, _ in nearest)
    return means[user] + sum(weight * residual for weight, _, residual in nearest) / total


@pytest.mark.parametrize("k", [1, 3, 20])
@pytest.mark.parametrize("min_support", [1, 3])
@pytest.mark.parametrize("method", ["pearson", "cosine", "item"])
def test_same_predictions_as_the_program_of_the_course(
    method: str, min_support: int, k: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(neighbors, "BLOCK", 7)  # several blocks, the last one incomplete
    rng = np.random.default_rng(3)
    table = {
        f"u{u:02}": {f"c{i:02}": float(rng.integers(1, 6)) for i in range(18) if rng.random() < 0.4}
        for u in range(25)
    }
    settings: dict[str, Any] = {"k": k, "min_support": min_support, "shrinkage": 2}
    if method != "item":
        settings["similarity"] = method
    name = "item" if method == "item" else "user"
    model = fitted(f"{name}_knn", table, **settings)
    compared = 0
    for user, rated in table.items():
        found = scores(model, user)
        assert not found.keys() & rated.keys()
        for item in model.content_ids:
            expected = by_the_course(table, user, item, name, **settings)
            predicted = model.predict_rating(user, item)
            assert (predicted is None) == (expected is None)
            if expected is not None:
                assert predicted == pytest.approx(min(max(expected, 1), 5), abs=1e-5)
                if item not in rated:
                    assert found[item] == pytest.approx(expected, abs=1e-5)
                    compared += 1
            else:
                assert item not in found
    assert compared > 50


# Ours


def test_contents_are_ranked_before_the_limit_of_five() -> None:
    table: Table = {
        "a": {"one": 5, "two": 3, "good": 5, "better": 5, "bad": 1, "worse": 1},
        "b": {"one": 5, "two": 4, "better": 5, "good": 4},
        "me": {"one": 5, "two": 4},
    }
    model = fitted("user_knn", table, k=1)
    found = model.recommend("me", 10)
    assert found[0].score > 5
    assert model.predict_rating("me", found[0].content_id) == 5


@pytest.mark.parametrize("name", ["user_knn", "item_knn"])
def test_without_neighbors_there_is_no_list(name: str) -> None:
    table = STREAM | {"Alone": {"Only me": 4.0}}
    data = world(table)
    data = replace(data, user_ids=[*data.user_ids, "Zoe"], interests=[()] * 8)
    ratings = data.ratings
    grown = csr_array(
        (ratings.data, ratings.indices, [*ratings.indptr, ratings.indptr[-1]]),
        shape=(8, ratings.shape[1]),
    )
    model = fitted(name, replace(data, ratings=grown))
    for user in ("Alone", "Zoe", "unknown"):  # alone, without ratings, never seen
        assert model.recommend(user, 10) == []
        assert model.predict_rating(user, "Parasite") is None
    assert model.predict_rating("Yasmine", "unknown") is None
    assert model.predict_rating("Yasmine", "zzz") is None


def test_nobody_is_named_and_nothing_is_embellished() -> None:
    model = fitted("user_knn", SMALL, k=2)
    assert model.explain("u", "D") == "Well rated by learners with tastes like yours"
    disliked = SMALL | {"v": SMALL["v"] | {"D": 1}}
    assert fitted("user_knn", disliked, k=2).explain("u", "D") == (
        "Rated by learners with tastes like yours"
    )
    item = fitted("item_knn", STREAM)
    reasons = {item.explain(user, s.content_id) for user in STREAM for s in item.recommend(user, 9)}
    assert any(reason.endswith("which you rated") for reason in reasons)
    for user, rated in STREAM.items():
        for found in item.recommend(user, 9):
            reason = item.explain(user, found.content_id)
            title = reason.split("“")[1].split("”")[0]
            assert title in rated
            assert rated[title] >= 4 or not reason.endswith("liked")


@pytest.mark.parametrize("name", ["user_knn", "item_knn"])
def test_a_saved_model_keeps_its_settings(name: str) -> None:
    settings: dict[str, Any] = {"k": 1, "shrinkage": 0.5, "min_support": 1}
    if name == "user_knn":
        settings["similarity"] = "cosine"
    model = fitted(name, STREAM, **settings)
    restored = artifact.load(artifact.dump(model))
    for user in STREAM:
        assert restored.recommend(user, 9) == model.recommend(user, 9)
        assert restored.predict_rating(user, "Parasite") == model.predict_rating(user, "Parasite")
    default = fitted(name, STREAM)
    assert any(scores(model, user) != scores(default, user) for user in STREAM)


@pytest.mark.parametrize(
    "wrong", [{"k": 0}, {"min_support": 0}, {"shrinkage": -1}, {"similarity": "euclid"}]
)
def test_invalid_settings(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        registry.get("user_knn").params_model.model_validate(wrong)
