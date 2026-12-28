from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ApiRateLimit(Base):
    """A single row holding the earliest time the next Codeforces request may start."""

    __tablename__ = "api_rate_limit"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    next_request_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)
