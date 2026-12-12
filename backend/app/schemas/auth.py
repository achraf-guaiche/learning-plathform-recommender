import uuid
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.models import Role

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
    # May what this person does be recorded? Null until they have answered.
    consent: bool | None
    # To send back in the X-CSRF-Token header of every POST, PUT, PATCH and DELETE.
    csrf_token: str


def _unique(ids: list[str]) -> list[str]:
    return list(dict.fromkeys(ids))  # without duplicates, in the same order


class InterestsRequest(_Request):
    # Tag ids, checked against the database by the route.
    interests: Annotated[
        list[Annotated[str, Field(max_length=100)]], Field(max_length=100), AfterValidator(_unique)
    ]


class ConsentRequest(_Request):
    allow: Annotated[bool, Field(strict=True)]


class DeleteAccountRequest(_Request):
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Message(BaseModel):
    message: str
