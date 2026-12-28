from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    handle: Mapped[str] = mapped_column(String(64))
    rating: Mapped[int | None]
    max_rating: Mapped[int | None]

    # "sampled" users form the training set. "on_demand" users were looked up in the app
    # and must never be used for training.
    source: Mapped[str] = mapped_column(String(16))
    # Both are only set for sampled users: the rating band they were drawn from, and their
    # position in the collection order.
    band: Mapped[str | None] = mapped_column(String(16))
    sample_order: Mapped[int | None] = mapped_column(unique=True)

    fetch_status: Mapped[str] = mapped_column(String(16), default="pending")
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("source IN ('sampled', 'on_demand')", name="source"),
        CheckConstraint(
            "fetch_status IN ('pending', 'done', 'failed', 'not_found')", name="fetch_status"
        ),
        # Codeforces handles are case-insensitive: "Tourist" and "tourist" are one user.
        Index("uq_users_handle_lower", func.lower(handle), unique=True),
    )
