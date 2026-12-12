"""The list of algorithms. Each is checked when its module is imported, on first use."""

import importlib
import pkgutil
import re
from functools import lru_cache

from app.recommenders import algorithms
from app.recommenders.base import Recommender

_registered: dict[str, type[Recommender]] = {}


class InvalidAlgorithm(Exception):
    """A mistake in the code of an algorithm."""


class UnknownAlgorithm(Exception):
    pass


def _problems(algorithm: type[Recommender]) -> list[str]:
    problems = [
        f"{attribute} is missing"
        for attribute in ("name", "family", "label", "description", "params_model")
        if not getattr(algorithm, attribute, None)
    ]
    if problems:
        return problems
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,49}", algorithm.name):
        problems.append("name must be lower case letters, digits and _, at most 50")
    if algorithm.name in _registered:
        problems.append(f"the name {algorithm.name} is already used")
    if missing := getattr(algorithm, "__abstractmethods__", None):
        problems.append(f"these methods are missing: {', '.join(sorted(missing))}")
    # The dashboard builds its form from this: each setting must explain itself.
    schema = algorithm.params_model.model_json_schema()
    for name, setting in schema.get("properties", {}).items():
        if name in schema.get("required", []):
            problems.append(f"{name} has no default")
        if not setting.get("description"):
            problems.append(f"{name} has no description")
        if setting.get("type") in ("integer", "number") and not (
            setting.keys() & {"minimum", "exclusiveMinimum"}
            and setting.keys() & {"maximum", "exclusiveMaximum"}
        ):
            problems.append(f"{name} has no range")
    if not problems:
        # Raises if a default is outside its own range.
        algorithm.params_model()
    return problems


def register[T: type[Recommender]](algorithm: T) -> T:
    if problems := _problems(algorithm):
        raise InvalidAlgorithm(f"{algorithm.__name__}: {'; '.join(problems)}")
    _registered[algorithm.name] = algorithm
    return algorithm


@lru_cache
def _load_all() -> None:
    for module in pkgutil.iter_modules(algorithms.__path__):
        importlib.import_module(f"{algorithms.__name__}.{module.name}")


def all_algorithms() -> list[type[Recommender]]:
    """By family, then by name."""
    _load_all()
    return sorted(_registered.values(), key=lambda a: (a.family, a.name))


def get(name: str) -> type[Recommender]:
    _load_all()
    try:
        return _registered[name]
    except KeyError:
        raise UnknownAlgorithm(name) from None
