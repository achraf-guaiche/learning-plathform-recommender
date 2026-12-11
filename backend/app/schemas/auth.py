import uuid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.models import Role
from app.services.topics import TOPICS

Email = Annotated[EmailStr, Field(max_length=254), AfterValidator(str.lower)]
NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=128)]


class _Request(BaseModel):
    # An unexpected field, such as "role", is refused rather than ignored.
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(_Request):
    email: Email
    password: NewPassword


class LoginRequest(_Request):
    email: Email
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class ResetRequest(_Request):
    email: Email


class ResetConfirmRequest(_Request):
    token: Annotated[SecretStr, Field(min_length=1, max_length=128)]
    password: NewPassword


class Account(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    interests: list[str]
    # False until the learner has chosen topics or skipped them.
    onboarded: bool
    # To send back in the X-CSRF-Token header of every POST, PUT, PATCH and DELETE.
    csrf_token: str


def _known_topics(ids: list[str]) -> list[str]:
    if any(id_ not in TOPICS for id_ in ids):
        raise ValueError("unknown topic")
    return list(dict.fromkeys(ids))  # without duplicates, in the same order


class InterestsRequest(_Request):
    interests: Annotated[list[str], Field(max_length=100), AfterValidator(_known_topics)]


class Message(BaseModel):
    message: str
