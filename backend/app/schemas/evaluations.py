import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.models import EvaluationResult, EvaluationRun, RunStatus

Part = Literal["validation", "test"]
Split = Literal["70/15/15", "60/20/20"]
Group = Literal["all", "real", "simulated"]

SIMULATED = (
    "{count} of the {total} learners measured are simulated. These results show that an algorithm "
    "works, not how good it is for real people."
)


class EvaluationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=20)]
    # Choose options on validation. Each version can use the test part once.
    part: Part = "validation"
    split: Split = "70/15/15"
    # Lengths of the lists measured.
    k: Annotated[list[Annotated[int, Field(ge=1, le=50)]], Field(min_length=1, max_length=5)] = [
        5,
        10,
    ]
    # Of the intervals. The algorithms have their own.
    seed: Annotated[int, Field(ge=0, le=2**31 - 1)] = 42
    # Nothing later is read. Now by default: give that of another evaluation to repeat it.
    data_cutoff: AwareDatetime | None = None

    @field_validator("data_cutoff")
    @classmethod
    def not_in_the_future(cls, value: datetime | None) -> datetime | None:
        if value is not None and value > datetime.now(UTC):
            raise ValueError("must not be in the future")
        return value


class EvaluatedConfig(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    algorithm: str
    version: int


class ResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    algorithm: str
    # Null for Popularity and Random with their default settings, always measured.
    config_id: uuid.UUID | None
    learner_group: Group
    metric: str
    k: int | None
    value: float
    # 95% bootstrap interval over learners.
    low: float | None
    high: float | None
    # How many learners have this number.
    learners: int | None
    # Minus Popularity, for the same learners. Above 0 with its whole interval: really better.
    gain: float | None
    gain_low: float | None
    gain_high: float | None


class EvaluationOut(BaseModel):
    id: uuid.UUID
    status: RunStatus
    part: Part
    split: Split
    k: list[int]
    seed: int
    data_cutoff: datetime
    configs: list[EvaluatedConfig]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    duration_s: float | None
    memory_mb: int | None
    data: dict[str, Any] | None
    versions: dict[str, str] | None
    # To show beside the results.
    note: str | None
    results: list[ResultOut]

    @classmethod
    def of(cls, run: EvaluationRun, results: Sequence[EvaluationResult] = ()) -> Self:
        simulated = (run.data or {}).get("simulated_learners", 0)
        total = (run.data or {}).get("learners", 0)
        return cls(
            **{
                name: getattr(run, name)
                for name in cls.model_fields
                if name not in ("configs", "note", "results")
            },
            configs=[EvaluatedConfig.model_validate(config) for config in run.configs],
            note=SIMULATED.format(count=simulated, total=total) if simulated else None,
            results=[ResultOut.model_validate(result) for result in results],
        )
