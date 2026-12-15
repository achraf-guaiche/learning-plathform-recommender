from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from scipy.sparse import csr_array
from sqlalchemy.orm import Session

from app.models import Content, EventType, Status, User
from app.recommenders import artifact, registry
from app.recommenders.algorithms import content_based
from app.recommenders.base import Recommender, Scored
from app.recommenders.dataset import EVENT_TYPES, Dataset, Events, Item
from app.recommenders.features import (
    BlockParams,
    TextParams,
    blocks,
    compact,
    item_text,
    join,
    multi_hot,
    normalize,
    tf_idf,
)
from app.services import similar
from tests.test_catalog import add
from tests.test_recommendations import (  # noqa: F401
    ask,
    finish,
    headers,
    last_log,
    refuse,
    titles,
    user,
)
from tests.test_recommenders import small_dataset

CUTOFF = datetime(2026, 12, 1, tzinfo=UTC)
DAY = 86_400 * 1_000_000
NOW = int(CUTOFF.timestamp() * 1_000_000)

CATALOG = {
    "python": ("Python basics", "Variables, loops", ("programming",), "computer-science"),
    "functions": ("Functions", "Python functions, loops", ("programming",), "computer-science"),
    "reseaux": ("Les réseaux de neurones", "Apprendre à un réseau", ("data-science",), "sciences"),
    "romans": ("The Romans", "Roads, cities", ("history",), "arts-and-humanities"),
    "greece": ("Ancient Greece", "Cities, temples", ("history",), "arts-and-humanities"),
    "web": ("Build a page", "Titles, links", ("web-development",), "computer-science"),
    "bare": ("", "", (), "health"),
}
IDS = sorted(CATALOG)


def world(**learners: dict[str, Any]) -> Dataset:
    """Learners described by what they did: topics, then contents for each sign.

    `events` are (type, content, days before the cutoff).
    """
    users = sorted(learners)

    def matrix(name: str) -> csr_array:
        values = np.zeros((len(users), len(IDS)), dtype=np.float32)
        for row, user_id in enumerate(users):
            for content, value in learners[user_id].get(name, {}).items():
                values[row, IDS.index(content)] = value
        return csr_array(values)

    rows = sorted(
        (NOW - int(days * DAY), users.index(user_id), IDS.index(content), type_)
        for user_id, did in learners.items()
        for type_, content, days in did.get("events", [])
    )
    return Dataset(
        cutoff=CUTOFF,
        user_ids=users,
        interests=[tuple(learners[user_id].get("topics", ())) for user_id in users],
        simulated=np.zeros(len(users), dtype=np.bool_),
        items=[
            replace(
                small_dataset(1, 1).items[0],
                id=id_,
                title=CATALOG[id_][0],
                description=CATALOG[id_][1],
                tags=CATALOG[id_][2],
                category=CATALOG[id_][3],
            )
            for id_ in IDS
        ],
        events=Events(
            user=np.array([r[1] for r in rows], dtype=np.int32),
            item=np.array([r[2] for r in rows], dtype=np.int32),
            type=np.array([EVENT_TYPES.index(r[3]) for r in rows], dtype=np.int8),
            value=np.full(len(rows), np.nan, dtype=np.float32),
            at=np.array([r[0] for r in rows], dtype=np.int64),
        ),
        completion=matrix("completion"),
        ratings=matrix("ratings"),
        likes=matrix("likes"),
        favorites=matrix("favorites"),
        not_interested=matrix("not_interested"),
    )


def fitted(name: str, data: Dataset, **params: Any) -> content_based.ContentBased:
    algorithm = registry.get(name)
    model = algorithm()
    model.fit(data, algorithm.params_model.model_validate(params))
    assert isinstance(model, content_based.ContentBased)
    return model


def ranked(model: Recommender, user_id: str = "u") -> list[str]:
    return [scored.content_id for scored in model.recommend(user_id, 10)]


def weights(model: content_based.ContentBased, user_id: str = "u") -> dict[str, float]:
    row = model.history.toarray()[model.user_ids.index(user_id)]
    return {id_: round(float(w), 4) for id_, w in zip(IDS, row, strict=True) if w}


# Values of the course

DOCUMENTS = ["chat aime poisson", "chien aime os", "chat aime dormir"]


def cosines(rows: csr_array) -> Any:
    return (rows @ rows.T).toarray()


def test_tf_idf_gives_the_values_of_the_course() -> None:
    """Chapter 3, sections 7 and 19 (TP 1)."""
    rows, words = tf_idf(DOCUMENTS, TextParams(ngram_max=1), ["chat", "aime", "poisson"])
    assert rows.shape == (3, 6)
    # Each word read alone has length 1: the product is its weight in D1.
    assert (rows[[0]] @ words.T).toarray().ravel() == pytest.approx(
        [0.5478, 0.4254, 0.7203], abs=1e-4
    )
    found = cosines(rows)
    assert found[0, 2] == pytest.approx(0.481120, abs=1e-6)
    # The page says 0.164030 in TP 1, but its formula gives 0.163953: only "aime" is shared, so
    # 1 / (|D1| |D2|). Its rounded value in section 7, 0.1640, is right.
    chat, other = np.log(4 / 3) + 1, np.log(2) + 1
    exact = 1 / np.sqrt((chat**2 + 1 + other**2) * (1 + 2 * other**2))
    assert found[0, 1] == pytest.approx(exact)
    assert found[1, 2] == pytest.approx(exact)
    assert round(exact, 4) == 0.1640
    assert np.diag(found) == pytest.approx([1, 1, 1])


def test_repeating_a_word() -> None:
    """Section 7, corrected exercise: only the frequency of "chat" in D1 changes."""
    repeated = ["chat chat aime poisson", *DOCUMENTS[1:]]
    chat, aime, poisson = np.log(4 / 3) + 1, 1, np.log(2) + 1
    for sublinear, times in ((False, 2), (True, 1 + np.log(2))):
        rows, words = tf_idf(
            repeated, TextParams(ngram_max=1, sublinear_tf=sublinear), ["chat", "aime", "poisson"]
        )
        expected = np.array([times * chat, aime, poisson])
        shown = (rows[[0]] @ words.T).toarray().ravel()
        assert shown == pytest.approx(expected / np.linalg.norm(expected))


def test_weighted_average_profile() -> None:
    """Section 9: weights 3 and 1 on (1, 0) and (0, 1) give (0.9487, 0.3162)."""
    space = csr_array(np.eye(2))
    profile = normalize(csr_array(np.array([[3.0, 1.0]])) @ space)
    assert profile.toarray().ravel() == pytest.approx([0.9487, 0.3162], abs=1e-4)


def test_blocks_are_a_weighted_sum_of_cosines() -> None:
    """Section 10: with the weights themselves instead of their roots, they count squared."""
    rng = np.random.default_rng(0)
    one, two = (normalize(csr_array(rng.random((4, 3)))) for _ in range(2))
    expected = 0.7 * cosines(one) + 0.3 * cosines(two)
    assert cosines(join([(0.7, one), (0.3, two)])) == pytest.approx(expected)


def test_fewer_columns_change_no_product() -> None:
    texts = [*DOCUMENTS, "", "seul au monde"]
    rows, topics = tf_idf(texts, TextParams(), ["poisson", "chat aime", "absent"])
    small, small_topics = compact(rows, topics)
    assert small.shape[1] < rows.shape[1]
    assert cosines(small) == pytest.approx(cosines(rows))
    assert cosines(small_topics) == pytest.approx(cosines(topics))
    assert (small @ small_topics.T).toarray() == pytest.approx((rows @ topics.T).toarray())


def test_rocchio_by_hand() -> None:
    """Section 9: p = alpha q + beta mean(liked) - gamma mean(rejected)."""
    data = world(
        u={
            "topics": ("programming",),
            "likes": {"romans": 1, "reseaux": 1, "web": -1},
            "ratings": {"greece": 1},
        }
    )
    model = fitted("rocchio", data)
    x, q = model.items.toarray(), model.topics.toarray()[0]
    row = {id_: x[i] for i, id_ in enumerate(IDS)}
    profile = (
        1 * q / np.linalg.norm(q)
        + 0.75 * (row["romans"] + row["reseaux"]) / 2
        - 0.25 * (row["web"] + row["greece"]) / 2
    )
    for scored in model.recommend("u", 10):
        expected = row[scored.content_id] @ profile / np.linalg.norm(profile)
        assert scored.score == pytest.approx(expected)
    assert ranked(model) == ["python", "functions"]
    # Liked contents exist, but the topic is what led there.
    assert model.explain("u", "python") == "Matches your topics"


# Words and tags


def test_words_in_two_languages_and_accents() -> None:
    texts = ["Les Réseaux", "reseaux LES"]
    assert cosines(tf_idf(texts, TextParams(ngram_max=1))[0])[0, 1] == pytest.approx(1)
    kept = tf_idf(texts, TextParams(ngram_max=1, strip_accents=False))[0]
    assert cosines(kept)[0, 1] < 0.9
    # Pairs of words tell the order.
    assert cosines(tf_idf(texts, TextParams())[0])[0, 1] < 0.9


def test_rare_words_can_be_ignored() -> None:
    rows, others = tf_idf(DOCUMENTS, TextParams(ngram_max=1, min_df=2), ["chat", "poisson"])
    assert rows.shape == (3, 2)  # aime and chat
    assert others.toarray().any(axis=1).tolist() == [True, False]
    for params, texts in (
        (TextParams(min_df=50), DOCUMENTS),  # more than there are texts
        (TextParams(min_df=2), ["one thing", "another story"]),  # no word twice
        (TextParams(), ["", "!"]),
        (TextParams(), []),
    ):
        rows, others = tf_idf(texts, params, ["chat"])
        assert (rows.shape, others.shape) == ((len(texts), 0), (1, 0))


def test_a_tag_is_one_word() -> None:
    web, personal = (
        replace(small_dataset(1, 1).items[0], title="", description="", tags=(tag,))
        for tag in ("web-development", "personal-development")
    )
    rows, _ = tf_idf([item_text(web), item_text(personal)], TextParams())
    assert cosines(rows)[0, 1] == 0
    assert multi_hot([("a", "b"), ("unknown",)], ["a", "b"]).toarray() == pytest.approx(
        np.array([[0.7071, 0.7071], [0, 0]]), abs=1e-4
    )


# Profiles

CONTENT_BASED = [a.name for a in registry.all_algorithms() if a.family == "content"]


# The meaning of two contents is never entirely different: tests/test_embeddings.py.
NOTHING_IN_COMMON = [name for name in CONTENT_BASED if name != "embeddings"]


def test_the_seven_algorithms() -> None:
    assert CONTENT_BASED == [
        "block_combination",
        "embeddings",
        "recency_profile",
        "rocchio",
        "tag_multi_hot",
        "tf_idf",
        "video_signals",
    ]


@pytest.mark.parametrize("name", NOTHING_IN_COMMON)
def test_what_resembles_a_liked_content_comes_first(name: str) -> None:
    events = [
        (EventType.PLAY, "python", 3),
        (EventType.COMPLETE, "python", 3),
    ]
    data = world(u={"events": events, "completion": {"python": 1}})
    model = fitted(name, data)
    assert ranked(model)[0] == "functions"
    # What was liked is not suggested again, nor what has nothing in common with it.
    assert not {"python", "romans", "bare"} & set(ranked(model))
    assert model.explain("u", "functions") == "Similar to “Python basics”"
    assert all(0 < s.score <= 1.000001 for s in model.recommend("u", 10))


@pytest.mark.parametrize("name", NOTHING_IN_COMMON)
def test_topics_speak_for_a_new_learner(name: str) -> None:
    data = world(new={"topics": ("history",)}, silent={}, web={"topics": ("web-development",)})
    model = fitted(name, data)
    assert set(ranked(model, "new")) == {"greece", "romans"}
    assert model.explain("new", "romans") == "Matches your topics"
    assert ranked(model, "web")[0] == "web"
    # Nothing is invented: the fallback answers.
    assert ranked(model, "silent") == ranked(model, "unknown") == []
    restored = artifact.load(artifact.dump(model))
    assert restored.explain("new", "romans") == "Matches your topics"


def test_requests_side_by_side_do_not_mix_learners() -> None:
    """The profile of a learner is kept between the list and its reasons, for one thread."""
    data = world(
        one={"ratings": {"python": 5, "web": 4}},
        two={"ratings": {"romans": 5}},
        new={"topics": ("programming",)},
    )
    model = fitted("tf_idf", data)

    def answer(learner: str) -> list[tuple[Scored, str]]:
        return [(s, model.explain(learner, s.content_id)) for s in model.recommend(learner, 5)]

    learners = ["one", "two", "new"]
    alone = {learner: answer(learner) for learner in learners}
    assert alone["one"] != alone["two"]
    # Each reason in the middle of the list of another learner.
    for scored, reason in alone["one"]:
        model.recommend("two", 5)
        assert model.explain("one", scored.content_id) == reason
    with ThreadPoolExecutor(8) as pool:
        # Another thread answers someone else: the profile kept by this one stays.
        mine = model._profile(model.user_ids.index("one"))
        pool.submit(model.recommend, "two", 5).result()
        assert model._profile(model.user_ids.index("one")) is mine
        asked = learners * 100
        for learner, found in zip(asked, pool.map(answer, asked), strict=True):
            assert found == alone[learner]


def test_nothing_is_left_from_before_a_training() -> None:
    before, after = world(one={"ratings": {"python": 5}}), world(one={"ratings": {"greece": 5}})
    model = fitted("tf_idf", before)
    assert ranked(model, "one")[0] == "functions"
    expected = fitted("tf_idf", after)
    model.fit(after, model.params_model())
    assert model.recommend("one", 5) == expected.recommend("one", 5) != []
    # The same when a saved model replaces this one.
    model.fit(before, model.params_model())
    model.recommend("one", 5)
    model.set_state(expected.get_state())
    assert model.recommend("one", 5) == expected.recommend("one", 5)


def test_similar_contents_have_the_cosine_of_their_blocks() -> None:
    items = world(one={}).items
    rows, _ = blocks(items, BlockParams())
    expected = cosines(rows)[IDS.index("python")]
    found = similar.Index(items).closest("python", 10, {"web"})
    assert found
    assert {s.content_id: s.score for s in found} == {
        id_: pytest.approx(expected[place])
        for place, id_ in enumerate(IDS)
        if id_ not in ("python", "web") and expected[place] >= similar.MIN_SCORE
    }


def test_a_word_in_common_is_not_the_topic() -> None:
    data = world(u={"topics": ("cities",)})
    model = fitted("tf_idf", data)
    assert set(ranked(model)) == {"greece", "romans"}
    assert model.explain("u", "romans") == "Close to your topics"


@pytest.mark.parametrize("name", CONTENT_BASED)
def test_only_rejections(name: str) -> None:
    did = {"likes": {"python": -1}, "not_interested": {"functions": 1}}
    data = world(u=did, topic={**did, "topics": ("history",)})
    model = fitted(name, data)
    assert ranked(model) == []  # what they dislike says nothing about what they like
    assert set(ranked(model, "topic")) >= {"greece", "romans"}


def test_signs_of_liking() -> None:
    data = world(
        u={
            "events": [(EventType.COMPLETE, "python", 1), (EventType.OPEN, "web", 1)],
            "likes": {"python": 1, "romans": 1},
            "favorites": {"python": 1},
            "ratings": {"python": 5, "functions": 4, "greece": 3},
            "not_interested": {"romans": 1},  # changed their mind
        }
    )
    assert weights(fitted("tf_idf", data)) == {"python": 4, "functions": 1}
    assert weights(fitted("tag_multi_hot", data)) == {"python": 1, "functions": 1}
    strict = fitted("tag_multi_hot", data, min_rating=5)
    assert weights(strict) == {"python": 1}


def test_recent_contents_count_more() -> None:
    data = world(
        u={
            "events": [
                (EventType.OPEN, "romans", 100),
                (EventType.OPEN, "romans", 28),
                (EventType.OPEN, "python", 0.5),
                (EventType.OPEN, "reseaux", 14.5),
                (EventType.IMPRESSION, "romans", 0.1),  # only shown: not a visit
            ],
            "likes": {"romans": 1, "python": 1, "reseaux": 1, "web": 1},
        },
        old={"events": [(EventType.OPEN, "romans", 300)], "likes": {"romans": 1}},
    )
    model = fitted("recency_profile", data)
    # 14 days is half. From the latest one: 0, 14 and 27.5 days. "web" has no date: the oldest, 300.
    found = weights(model)
    assert found.pop("web") == 0  # nearly
    assert found == {"python": 1, "reseaux": 0.5, "romans": round(2 ** (-27.5 / 14), 4)}
    web = model.history.toarray()[model.user_ids.index("u"), IDS.index("web")]
    assert web == pytest.approx(2 ** (-299.5 / 14))
    assert weights(model, "old") == {"romans": 1}
    assert ranked(model)[0] == "functions"
    slow = fitted("recency_profile", data, half_life_days=365)
    assert weights(slow)["romans"] > 0.9


def test_blocks_follow_their_weights() -> None:
    data = world(u={"likes": {"web": 1}})
    assert ranked(fitted("block_combination", data, text=0, tags=1, category=0)) == []
    by_category = fitted("block_combination", data, text=0, tags=0, category=1)
    assert set(ranked(by_category)) == {"python", "functions"}
    # Only their ratio matters.
    once, twice = (
        fitted("block_combination", data, text=0.5 * n, tags=0.3 * n, category=0.2 * n)
        for n in (1, 2)
    )
    assert [s.score for s in once.recommend("u", 9)] == pytest.approx(
        [s.score for s in twice.recommend("u", 9)]
    )
    with pytest.raises(ValidationError, match="at least one"):
        content_based.BlockCombinationParams(text=0, tags=0, category=0)


def test_how_videos_were_watched() -> None:
    data = world(
        u={
            "events": [
                (EventType.PLAY, "python", 9),
                (EventType.COMPLETE, "python", 9),
                (EventType.PLAY, "python", 5),  # again, twice: counted once
                (EventType.PLAY, "python", 4),
                (EventType.PLAY, "romans", 3),
                (EventType.PLAY, "web", 2),
                (EventType.PLAY, "greece", 1),
                (EventType.COMPLETE, "greece", 0.5),
            ],
            "completion": {"python": 1, "romans": 0.5, "web": 0.1, "greece": 0.9},
            "likes": {"functions": 1},  # opinions are not used
        }
    )
    model = fitted("video_signals", data)
    # 2 + 0.5; half of 2; left at once: -1; 0.9 of 2. Then divided by their sum.
    total = 2.5 + 1 + 1 + 1.8
    assert weights(model) == {
        "python": round(2.5 / total, 4),
        "romans": round(1 / total, 4),
        "web": round(-1 / total, 4),
        "greece": round(1.8 / total, 4),
    }
    patient = fitted("video_signals", data, skip_below=0)
    assert weights(patient)["web"] > 0


# Similar contents


def test_blocks_find_what_tags_cannot() -> None:
    data = world()
    rows, _ = blocks(data.items, BlockParams())
    found = cosines(rows)
    python, functions, romans = (IDS.index(i) for i in ("python", "functions", "romans"))
    assert found[python, functions] > 0.5 > similar.MIN_SCORE > found[python, romans]


def test_similar_content_uses_words_tags_and_category(
    client: TestClient,
    session: Session,
    user: User,  # noqa: F811
    headers: None,  # noqa: F811
) -> None:
    def content(title: str, description: str, *tags: str, category: str = "sciences") -> Content:
        item = add(session, title, tags=tags, category=category)
        item.description = description
        session.commit()
        return item

    source = content("Les volcans", "La lave et les éruptions", "sciences")
    content("Unrelated", "Cooking for friends", category="health")
    content("Étudier les volcans", "Éruptions et lave", category="languages")
    content("Same shelf", "Nothing alike")
    both = content("Earth", "Mountains", "sciences", "history")
    finish(session, user, content("Finished", "La lave", "sciences"))
    refuse(session, user, content("Refused", "La lave", "sciences"))
    url = f"/api/v1/contents/{source.id}/similar"
    assert ask(client, url)["algorithm"] == "shared_tags"  # until the index is ready

    # BUG-006: an index made in the background, without the data of this test, replaced this one.
    assert similar.index._building is not None
    similar.index._building.result(timeout=10)
    assert similar.index._index is None
    similar.index.build(session)
    body = ask(client, url)
    assert (body["algorithm"], body["config_version"]) == ("block_combination", None)
    reasons = {i["content"]["title"]: i["reason"] for i in body["items"]}
    assert reasons == {
        "Étudier les volcans": "Described with similar words",
        "Earth": "Also about Sciences",
        "Same shelf": "In the same category",
    }
    scores = [i["score"] for i in body["items"]]
    assert scores == sorted(scores, reverse=True)
    assert min(scores) >= similar.MIN_SCORE
    assert len(ask(client, f"{url}?limit=1")["items"]) == 1

    # The index is older than these changes.
    both.status = Status.HIDDEN
    session.commit()
    assert "Earth" not in titles(ask(client, url))
    assert str(both.id) not in last_log(session).items
    new = content("New", "Just added", "sciences")
    assert ask(client, f"/api/v1/contents/{new.id}/similar")["algorithm"] == "shared_tags"


def test_the_index_follows_the_catalog(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    built = []
    cache = similar.IndexCache()

    def build() -> None:
        built.append(1)
        cache.build(session)

    monkeypatch.setattr(cache, "_build_alone", build)
    item = add(session, "One")

    def get() -> similar.Index | None:
        cache.get(session)
        if cache._building:
            cache._building.result(timeout=10)
        return cache._index

    first = get()
    assert first is not None
    assert get() is first
    item.updated_at = datetime.now(UTC)
    session.commit()
    assert get() is first  # several changes in a row: one calculation
    cache._tried_at -= similar.REBUILD_AFTER_S
    assert get() not in (first, None)
    assert len(built) == 2


def test_the_index_is_made_in_the_background(session: Session) -> None:
    """With its own connection, which cannot see the content of this test."""
    item = add(session, "Not committed")
    cache = similar.IndexCache()
    assert cache.get(session) is None
    assert cache._building is not None
    cache._building.result(timeout=10)
    index = cache.get(session)
    assert index is not None
    assert index.closest(str(item.id), 5, ()) is None


def test_a_failed_index_leaves_the_tags(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_: object) -> list[Item]:
        raise RuntimeError("private text")

    monkeypatch.setattr(similar, "published_items", fail)
    cache = similar.IndexCache()
    cache._build_alone()
    assert cache._index is None
