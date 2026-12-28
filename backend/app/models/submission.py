from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Submission(Base):
    __tablename__ = "submissions"

    # The Codeforces submission id, not one of ours. Being the primary key, it makes
    # duplicate submissions impossible.
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    problem_id: Mapped[int] = mapped_column(ForeignKey("problems.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verdict: Mapped[str | None] = mapped_column(String(32))  # NULL while still being judged
    language: Mapped[str] = mapped_column(String(64))
    participant_type: Mapped[str] = mapped_column(String(32))
    passed_test_count: Mapped[int]
    time_ms: Mapped[int]
    memory_bytes: Mapped[int] = mapped_column(BigInteger)
    # The user's rating when they submitted. NULL before their first rated contest.
    rating_at_submission: Mapped[int | None]

    __table_args__ = (Index("ix_submissions_user_id_created_at", "user_id", "created_at"),)
