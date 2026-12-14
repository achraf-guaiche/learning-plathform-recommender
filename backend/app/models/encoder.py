from datetime import date

from sqlalchemy import CheckConstraint, Date, Index, LargeBinary, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TextVector(Base):
    """What a text means, as numbers. The text itself is not kept (recommenders/encoder.py)."""

    __tablename__ = "text_vectors"
    __table_args__ = (
        CheckConstraint("octet_length(key) = 32", name="key"),
        CheckConstraint("octet_length(vector) = 1536", name="vector"),
        Index("ix_text_vectors_used_on", "used_on"),
    )

    key: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    used_on: Mapped[date] = mapped_column(Date, server_default=func.current_date())
