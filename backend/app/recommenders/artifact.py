"""A trained model as a file, and back. Never pickle: loading one can run code."""

import io
import zipfile

import numpy as np

from app.recommenders import registry
from app.recommenders.base import Recommender

ALGORITHM = "__algorithm__"


class InvalidArtifact(Exception):
    pass


def dump(model: Recommender) -> bytes:
    state = model.get_state()
    if wrong := [name for name, array in state.items() if array.dtype.hasobject]:
        raise InvalidArtifact(f"not plain arrays: {', '.join(wrong)}")
    file = io.BytesIO()
    np.savez_compressed(file, **{ALGORITHM: np.array(model.name), **state})  # type: ignore[arg-type]
    return file.getvalue()


def load(data: bytes) -> Recommender:
    try:
        with np.load(io.BytesIO(data), allow_pickle=False) as file:
            state = {name: file[name] for name in file.files}
        model = registry.get(str(state.pop(ALGORITHM)))()
    except (ValueError, KeyError, EOFError, OSError, zipfile.BadZipFile) as exc:
        raise InvalidArtifact("this file is not a saved model") from exc
    model.set_state(state)
    return model
