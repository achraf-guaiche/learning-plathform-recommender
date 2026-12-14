"""Texts as vectors that say what they mean, whatever their language (chapter 3 of the course).

The model is paraphrase-multilingual-MiniLM-L12-v2, in the compressed version published by its
authors. ONNX Runtime runs it: PyTorch would add gigabytes to the image.

Slow, so only trainings and evaluations use it, never a request. The model is downloaded the first
time, then kept with the trained models. Its vectors are kept too: a text is read once.
"""

import hashlib
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple, Protocol

import numpy as np
from botocore.exceptions import ClientError
from numpy.typing import NDArray
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.models import TextVector
from app.recommenders.base import CannotLearn
from app.storage import ensure_bucket, get_s3

Vector = NDArray[np.float32]

SIZE = 384
MAX_TOKENS = 128  # what the model was trained with: the end of a longer text is not read
UNUSED_AFTER = timedelta(days=30)
_AT_ONCE = 1000


class File(NamedTuple):
    path: str
    bytes: int
    sha256: str


# An exact version, and the fingerprint of each file: another file is never run.
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
SOURCE = (
    "https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    f"/resolve/{REVISION}/"
)
MODEL = File(
    "onnx/model_quint8_avx2.onnx",
    118_453_870,
    "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
)
TOKENIZER = File(
    "tokenizer.json",
    9_081_518,
    "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
)


def _right(file: File, content: bytes) -> bool:
    return hashlib.sha256(content).hexdigest() == file.sha256


def _download(file: File) -> bytes:
    try:
        # A fixed https address.
        with urllib.request.urlopen(SOURCE + file.path, timeout=60) as answer:  # noqa: S310
            content: bytes = answer.read(file.bytes + 1)
    except OSError as exc:
        raise CannotLearn(
            "The text model could not be downloaded. Check the internet connection, then start "
            "again."
        ) from exc
    if not _right(file, content):
        raise CannotLearn("The text model that was downloaded is not the expected one.")
    return content


def read_file(file: File) -> bytes:
    """From our storage, or downloaded the first time."""
    bucket, key = get_settings().s3_models_bucket, f"text-model/{file.sha256}"
    try:
        content: bytes = get_s3().get_object(Bucket=bucket, Key=key)["Body"].read()
        if _right(file, content):
            return content
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("404", "NoSuchKey", "NoSuchBucket"):
            raise
    content = _download(file)
    ensure_bucket(bucket)
    get_s3().put_object(Bucket=bucket, Key=key, Body=content)
    return content


class Encoder:
    def __init__(self, model: bytes, tokenizer: bytes) -> None:
        # Here, and not above: the API never needs them.
        from onnxruntime import InferenceSession, SessionOptions
        from tokenizers import Tokenizer

        options = SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._session = InferenceSession(model, options, providers=["CPUExecutionProvider"])
        self._tokenizer = Tokenizer.from_buffer(tokenizer)
        self._tokenizer.enable_truncation(MAX_TOKENS)
        self._tokenizer.no_padding()

    def encode(self, text: str) -> Vector:
        """Of length 1: the product of two is their cosine.

        One text at a time. Together, they would change each other a little in this compressed
        model, and the vector of a text would depend on its neighbors.
        """
        found = self._tokenizer.encode(text)
        ids = np.array([found.ids], dtype=np.int64)
        (words,) = self._session.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": np.ones_like(ids),
                "token_type_ids": np.zeros_like(ids),
            },
        )
        average = words[0].mean(axis=0, dtype=np.float64)
        return np.asarray(average / np.linalg.norm(average), dtype=np.float32)


class Encodes(Protocol):
    def encode(self, text: str) -> Vector: ...


def open_model() -> Encodes:
    return Encoder(read_file(MODEL), read_file(TOKENIZER))


# Vectors kept


class Store(Protocol):
    def read(self, keys: Sequence[bytes]) -> Mapping[bytes, Vector]: ...

    def write(self, vectors: Iterable[tuple[bytes, Vector]]) -> None: ...


class MemoryStore(dict[bytes, Vector]):
    """For texts that must not enter the database."""

    def read(self, keys: Sequence[bytes]) -> Mapping[bytes, Vector]:
        return self

    def write(self, vectors: Iterable[tuple[bytes, Vector]]) -> None:
        self.update(vectors)


class DatabaseStore:
    def read(self, keys: Sequence[bytes]) -> Mapping[bytes, Vector]:
        """Also forgets the vectors of texts that no training has read for a month."""
        today = datetime.now(UTC).date()
        found = {}
        with Session(get_engine()) as db:
            for start in range(0, len(keys), _AT_ONCE):
                mine = TextVector.key.in_(keys[start : start + _AT_ONCE])
                for key, vector in db.execute(
                    select(TextVector.key, TextVector.vector).where(mine)
                ):
                    found[key] = np.frombuffer(vector, dtype="<f4").astype(np.float32)
                db.execute(
                    update(TextVector).where(mine, TextVector.used_on < today).values(used_on=today)
                )
            db.execute(delete(TextVector).where(TextVector.used_on < today - UNUSED_AFTER))
            db.commit()
        return found

    def write(self, vectors: Iterable[tuple[bytes, Vector]]) -> None:
        rows: list[dict[str, Any]] = [
            {"key": key, "vector": vector.astype("<f4").tobytes()} for key, vector in vectors
        ]
        with Session(get_engine()) as db:
            for start in range(0, len(rows), _AT_ONCE):
                db.execute(
                    insert(TextVector)
                    .values(rows[start : start + _AT_ONCE])
                    .on_conflict_do_update(
                        index_elements=[TextVector.key], set_={"used_on": func.current_date()}
                    )
                )
            db.commit()


store: Store = DatabaseStore()


def _key(text: str) -> bytes:
    """The text itself is not kept. Another model would give another vector."""
    return hashlib.sha256(f"{MODEL.sha256}\n{text}".encode()).digest()


def vectors(texts: Sequence[str]) -> Vector:
    """One row per text."""
    keys = [_key(text) for text in texts]
    known = dict(store.read(keys))
    missing = {key: text for key, text in zip(keys, texts, strict=True) if key not in known}
    if missing:
        model = open_model()
        # Saved in parts: an interrupted training does not start again from nothing.
        left = list(missing.items())
        for start in range(0, len(left), _AT_ONCE):
            new = {key: model.encode(text) for key, text in left[start : start + _AT_ONCE]}
            store.write(new.items())
            known.update(new)
    return np.array([known[key] for key in keys], dtype=np.float32).reshape(len(keys), SIZE)
