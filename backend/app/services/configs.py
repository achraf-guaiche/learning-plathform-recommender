"""Versions of algorithm settings."""

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AlgorithmConfig, ConfigStatus, ModelRun
from app.recommenders import registry
from app.recommenders.options import ListOptions
from app.services import audit


class UnknownConfig(Exception):
    pass


class NotTrained(Exception):
    pass


class InvalidOptions(Exception):
    """Apart from a ValidationError, which is about the settings of the algorithm."""

    def __init__(self, details: ValidationError) -> None:
        super().__init__(str(details))
        self.details = details


def save(
    db: Session,
    algorithm: str,
    params: Mapping[str, Any],
    created_by: uuid.UUID,
    options: Mapping[str, Any] | None = None,
) -> AlgorithmConfig:
    """A new version. Raises UnknownAlgorithm, or ValidationError for settings not allowed."""
    checked = registry.get(algorithm).params_model.model_validate(params)
    try:
        shared = ListOptions.model_validate(options or {})
    except ValidationError as exc:
        raise InvalidOptions(exc) from None
    # Two versions saved together must not take the same number.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"config:{algorithm}"))))
    last = db.scalar(
        select(func.max(AlgorithmConfig.version)).where(AlgorithmConfig.algorithm == algorithm)
    )
    config = AlgorithmConfig(
        algorithm=algorithm,
        version=(last or 0) + 1,
        params=checked.model_dump(mode="json"),
        options=shared.model_dump(mode="json"),
        created_by=created_by,
    )
    db.add(config)
    db.commit()
    return config


def publish(db: Session, config_id: uuid.UUID, actor_id: uuid.UUID) -> AlgorithmConfig:
    """Learners get this version from their next request. The previous one is retired."""
    # Two publications together must not both retire the same one.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("config:publish"))))
    config = db.get(AlgorithmConfig, config_id, populate_existing=True)
    if config is None:
        raise UnknownConfig
    if config.status == ConfigStatus.LIVE:
        db.commit()
        return config
    ready = select(ModelRun.id).where(
        ModelRun.config_id == config_id, ModelRun.artifact_key.is_not(None)
    )
    if db.scalar(ready.limit(1)) is None:
        raise NotTrained
    live = select(AlgorithmConfig).where(AlgorithmConfig.status == ConfigStatus.LIVE)
    previous = db.scalars(live).one_or_none()
    if previous is not None:
        previous.status = ConfigStatus.RETIRED
        db.flush()  # before the new one: the database accepts one live version
    config.status = ConfigStatus.LIVE
    audit.record(
        db,
        actor_id=actor_id,
        action="config.published",
        target_type="algorithm_config",
        target_id=config.id,
        details={
            "from": f"{previous.algorithm} v{previous.version}" if previous else "none",
            "to": f"{config.algorithm} v{config.version}",
        },
    )
    db.commit()
    return config
