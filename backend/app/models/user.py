import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Enum, Index, String, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Role(StrEnum):
    LEARNER = "learner"
    ADMIN = "admin"
    DEVELOPER = "developer"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('learner', 'admin', 'developer')", name="role"),
        CheckConstraint("consent_at IS NULL OR consent_answered_at IS NOT NULL", name="consent"),
        # Nobody can log in to a simulated account: "!" is not the hash of any password.
        CheckConstraint(
            "NOT is_simulated OR (role = 'learner' AND password_hash = '!')", name="simulated"
        ),
        # Ada@example.com and ada@example.com are the same account.
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Text with a check rather than a PostgreSQL enum, which is hard to change later.
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            native_enum=False,
            length=20,
            values_callable=lambda roles: [role.value for role in roles],
        ),
        server_default=Role.LEARNER.value,
    )
    interests: Mapped[list[str]] = mapped_column(ARRAY(String(100)), server_default="{}")
    # When the learner chose topics or skipped them.
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the person allowed tracking. Null: not allowed, whatever the reason.
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When they last answered, yes or no. Null: never asked.
    consent_answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Made by services/simulator.py. Results that include these learners must say so.
    is_simulated: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    def __repr__(self) -> str:
        # No email or hash: objects end up in logs.
        return f"<User {self.id} {self.role}>"
