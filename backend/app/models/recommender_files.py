from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, LargeBinary, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RecommenderFiles(Base):
    """One row with the two files of ml/build_recommender.py, for a site without a data folder."""

    __tablename__ = "recommender_files"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    saved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    data: Mapped[bytes] = mapped_column(LargeBinary)
    model: Mapped[bytes] = mapped_column(LargeBinary)

    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)
