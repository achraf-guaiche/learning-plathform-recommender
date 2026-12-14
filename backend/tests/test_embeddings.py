import hashlib
import json
import os
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime
import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.models import TextVector
from app.recommenders import artifact, encoder
from app.recommenders.algorithms.embeddings import sentence
from app.recommenders.base import CannotLearn
from app.services import runs
from app.storage import ensure_bucket, get_s3
from tests.test_content_based import CATALOG, IDS, fitted, ranked, world

# The encoder. The real one is never downloaded by a test: see the last test of this file.

WORDS = {"<unk>": 0, "<s>": 1, "</s>": 2, "cats": 3, "chats": 4, "budget": 5}


def tokenizer() -> bytes:
    """In the format of the real one: words between two marks."""
    marks = [{"id": name, "type_id": 0} for name in ("<s>", "</s>")]
    return json.dumps(
        {
            "version": "1.0",
            "truncation": None,
            "padding": {
                "strategy": {"Fixed": 50},
                "direction": "Right",
                "pad_to_multiple_of": None,
                "pad_id": 0,
                "pad_type_id": 0,
                "pad_token": "<unk>",
            },
            "added_tokens": [],
            "normalizer": None,
            "pre_tokenizer": {"type": "Whitespace"},
            "post_processor": {
                "type": "TemplateProcessing",
                "single": [
                    {"SpecialToken": marks[0]},
                    {"Sequence": {"id": "A", "type_id": 0}},
                    {"SpecialToken": marks[1]},
                ],
                "pair": [
                    {"Sequence": {"id": "A", "type_id": 0}},
                    {"Sequence": {"id": "B", "type_id": 0}},
                ],
                "special_tokens": {
                    name: {"id": name, "ids": [WORDS[name]], "tokens": [name]}
                    for name in ("<s>", "</s>")
                },
            },
            "decoder": None,
            "model": {"type": "WordLevel", "vocab": WORDS, "unk_token": "<unk>"},
        }
    ).encode()


class Session2D:
    """The vector of a word is its number, on one axis for each number."""

    asked: list[Any] = []  # noqa: RUF012

    def __init__(self, model: bytes, options: Any, providers: list[str]) -> None:
        assert (model, providers) == (b"model", ["CPUExecutionProvider"])
        assert options.intra_op_num_threads == 1

    def run(self, outputs: None, inputs: dict[str, Any]) -> list[Any]:
        self.asked.append(inputs)
        (ids,) = inputs["input_ids"]
        assert inputs["attention_mask"].tolist() == [[1] * len(ids)]
        assert inputs["token_type_ids"].tolist() == [[0] * len(ids)]
        return [np.eye(encoder.SIZE, dtype=np.float32)[ids][None]]


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch) -> encoder.Encoder:
    monkeypatch.setattr(onnxruntime, "InferenceSession", Session2D)
    monkeypatch.setattr(Session2D, "asked", [])
    return encoder.Encoder(b"model", tokenizer())


def test_a_vector_is_the_average_of_the_words(small: encoder.Encoder) -> None:
    found = small.encode("cats cats budget")
    # <s>, </s> and budget once, cats twice: divided by the length, square root of 1 + 1 + 4 + 1.
    expected = np.zeros(encoder.SIZE)
    expected[[1, 2, 3, 5]] = np.array([1, 1, 2, 1]) / np.sqrt(7)
    np.testing.assert_allclose(found, expected, rtol=1e-6)
    assert found.dtype == np.float32
    assert Session2D.asked[0]["input_ids"].tolist() == [[1, 3, 3, 5, 2]]  # nothing added after


def test_a_long_text_is_cut_and_an_empty_one_is_read(small: encoder.Encoder) -> None:
    small.encode("cats " * 500)
    small.encode("")
    long, empty = (asked["input_ids"][0].tolist() for asked in Session2D.asked)
    assert len(long) == encoder.MAX_TOKENS
    assert (long[0], long[-1]) == (1, 2)
    assert empty == [1, 2]


# The model file

FILE = encoder.File("small.txt", 5, hashlib.sha256(b"right").hexdigest())
KEY = f"text-model/{FILE.sha256}"


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Answers with `right`, and notes each address."""
    asked: list[str] = []

    def answer(url: str, timeout: float) -> BytesIO:
        asked.append(url)
        return BytesIO(b"right")

    monkeypatch.setattr(urllib.request, "urlopen", answer)
    bucket = get_settings().s3_models_bucket
    ensure_bucket(bucket)
    get_s3().delete_object(Bucket=bucket, Key=KEY)
    yield asked
    get_s3().delete_object(Bucket=bucket, Key=KEY)


def test_the_model_is_downloaded_once(downloads: list[str]) -> None:
    assert encoder.read_file(FILE) == b"right"
    assert encoder.read_file(FILE) == b"right"
    (url,) = downloads
    assert url.startswith("https://huggingface.co/")
    assert url.endswith(f"/{encoder.REVISION}/small.txt")


def test_a_damaged_copy_is_replaced(downloads: list[str]) -> None:
    bucket = get_settings().s3_models_bucket
    get_s3().put_object(Bucket=bucket, Key=KEY, Body=b"wrong")
    assert encoder.read_file(FILE) == b"right"
    assert get_s3().get_object(Bucket=bucket, Key=KEY)["Body"].read() == b"right"


@pytest.mark.parametrize("received", [b"wrong", b"right and more", b""])
def test_another_file_is_never_used(
    downloads: list[str], monkeypatch: pytest.MonkeyPatch, received: bytes
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: BytesIO(received))
    with pytest.raises(CannotLearn, match="not the expected one") as caught:
        encoder.read_file(FILE)
    assert runs.describe(caught.value) == str(caught.value)
    listed = get_s3().list_objects_v2(Bucket=get_settings().s3_models_bucket, Prefix=KEY)
    assert listed["KeyCount"] == 0


def test_without_internet_the_team_knows_why(
    downloads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(url: str, timeout: float) -> BytesIO:
        raise TimeoutError

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(CannotLearn, match="Check the internet connection"):
        encoder.read_file(FILE)


# Vectors kept


class Counting:
    """Notes what it reads. A different vector for each text."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def encode(self, text: str) -> encoder.Vector:
        self.read.append(text)
        return np.full(encoder.SIZE, len(text), dtype=np.float32)


@pytest.fixture
def counting(monkeypatch: pytest.MonkeyPatch) -> Iterator[Counting]:
    found = Counting()
    monkeypatch.setattr(encoder, "open_model", lambda: found)
    monkeypatch.setattr(encoder, "store", encoder.DatabaseStore())
    yield found
    with Session(get_engine()) as db:
        db.execute(delete(TextVector))
        db.commit()


def test_a_text_is_read_once(counting: Counting, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(encoder, "_AT_ONCE", 2)
    texts = ["a", "bbb", "cc", "bbb", "dddd"]
    first = encoder.vectors(texts)
    assert first[:, 0].tolist() == [1, 3, 2, 3, 4]
    assert counting.read == ["a", "bbb", "cc", "dddd"]
    counting.read.clear()
    again = encoder.vectors(["changed", *texts[1:]])
    assert counting.read == ["changed"]
    assert np.array_equal(again[1:], first[1:])
    assert again.dtype == np.float32
    assert again.shape == (5, encoder.SIZE)

    # Nothing left to read: the model, which is slow to open, is not needed.
    monkeypatch.setattr(encoder, "open_model", lambda: 1 / 0)
    assert np.array_equal(encoder.vectors(texts), first)
    assert encoder.vectors([]).shape == (0, encoder.SIZE)


def test_another_model_gives_other_vectors(
    counting: Counting, monkeypatch: pytest.MonkeyPatch
) -> None:
    encoder.vectors(["a"])
    monkeypatch.setattr(encoder, "MODEL", encoder.MODEL._replace(sha256="another"))
    encoder.vectors(["a"])
    assert counting.read == ["a", "a"]


def test_vectors_not_used_for_a_month_are_forgotten(counting: Counting) -> None:
    today = datetime.now(UTC).date()

    def ages() -> list[int]:
        with Session(get_engine()) as db:
            return sorted((today - day).days for day in db.scalars(select(TextVector.used_on)))

    encoder.vectors(["recent", "old", "used again"])
    with Session(get_engine()) as db:
        for text, days in (("recent", 29), ("old", 31), ("used again", 31)):
            db.execute(
                update(TextVector)
                .where(TextVector.key == encoder._key(text))
                .values(used_on=today - timedelta(days=days))
            )
        db.commit()
    counting.read.clear()
    encoder.vectors(["used again"])
    assert counting.read == []
    assert ages() == [0, 29]


# The algorithm


def test_meaning_is_compared_not_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """With a model that knows what things are about, languages and words do not matter."""

    class Meaning:
        def encode(self, text: str) -> encoder.Vector:
            about = {
                ("Python", "Functions", "programming"): 0,
                ("réseaux",): 1,
                ("Romans", "Greece", "history"): 2,
            }
            vector = np.full(encoder.SIZE, 0.001, dtype=np.float32)
            for words, axis in about.items():
                if any(word in text for word in words):
                    vector[axis] = 1
            return vector / np.float32(np.linalg.norm(vector))

    monkeypatch.setattr(encoder, "open_model", Meaning)
    data = world(
        u={"ratings": {"romans": 5}},
        new={"topics": ["programming"]},
        hates={"topics": ["history"], "ratings": {"python": 5}, "likes": {"functions": -1}},
        nobody={},
    )
    model = fitted("embeddings", data)
    assert ranked(model)[0] == "greece"
    assert model.explain("u", "greece") == "Similar to “The Romans”"
    assert set(ranked(model, "new")[:2]) == {"functions", "python"}
    assert model.explain("new", "python") == "Matches your topics"
    assert "python" not in ranked(model, "hates")
    assert ranked(model, "nobody") == []
    restored = artifact.load(artifact.dump(model))
    for user in data.user_ids:
        assert restored.recommend(user, 9) == model.recommend(user, 9)


def test_what_the_model_reads() -> None:
    items = world(u={}).items
    assert sentence(items[IDS.index("romans")]) == "The Romans. Roads, cities"
    assert len(CATALOG) == len(items)


# The real model. Not in the checks, which download nothing. To run it, give a folder with its two
# files: pytest with TEXT_MODEL_DIR=/folder.


@pytest.mark.skipif("TEXT_MODEL_DIR" not in os.environ, reason="needs the real text model")
def test_a_translation_is_closer_than_another_topic() -> None:
    folder = Path(os.environ["TEXT_MODEL_DIR"])
    files = [(folder / file.path).read_bytes() for file in (encoder.MODEL, encoder.TOKENIZER)]
    assert [hashlib.sha256(file).hexdigest() for file in files] == [
        encoder.MODEL.sha256,
        encoder.TOKENIZER.sha256,
    ]
    model = encoder.Encoder(*files)
    pairs = [
        ("Loops and functions in Python", "Les boucles et les fonctions en Python"),
        ("Save money every month", "Économiser de l'argent chaque mois"),
        ("How vaccines protect the body", "Comment les vaccins protègent le corps"),
        ("The history of the Roman empire", "L'histoire de l'empire romain"),
    ]
    english, french = (
        np.array([model.encode(t) for t in side]) for side in zip(*pairs, strict=True)
    )
    cosines = english @ french.T
    others = cosines[~np.eye(len(pairs), dtype=bool)]
    assert cosines.diagonal().min() > 0.8
    assert others.max() < 0.5
