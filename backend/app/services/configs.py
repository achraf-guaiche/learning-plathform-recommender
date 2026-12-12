"""Versions of algorithm settings."""

import uuid
from collections.abc import Mapping
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AlgorithmConfig
from app.recommenders import registry


def save(
    db: Session, algorithm: str, params: Mapping[str, Any], created_by: uuid.UUID
) -> AlgorithmConfig:
    """A new version. Raises UnknownAlgorithm, or ValidationError for settings not allowed."""
    checked = registry.get(algorithm).params_model.model_validate(params)
    # Two versions saved together must not take the same number.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"config:{algorithm}"))))
    last = db.scalar(
        select(func.max(AlgorithmConfig.version)).where(AlgorithmConfig.algorithm == algorithm)
    )
    config = AlgorithmConfig(
        algorithm=algorithm,
        version=(last or 0) + 1,
        params=checked.model_dump(mode="json"),
        created_by=created_by,
    )
    db.add(config)
    db.commit()
    return config
