import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import Role


class UserSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # No zero byte, which PostgreSQL refuses.
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=320, pattern=r"^[^\x00]*$")
    ] = ""
    role: Role | None = None
    page: int = Field(1, ge=1, le=10_000)
    page_size: int = Field(20, ge=1, le=50)


class UserOut(BaseModel):
    """What is needed to manage an account. Not its topics, its consent nor its activity."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: Role
    created_at: datetime


class UserPage(BaseModel):
    items: list[UserOut]
    total: int
    page: int
    page_size: int


class RoleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role
