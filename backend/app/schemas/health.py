from typing import Literal

from pydantic import BaseModel


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Checks(BaseModel):
    database: bool
    redis: bool
    storage: bool


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    checks: Checks
