from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Problem(Base):
    __tablename__ = "problems"

    id: Mapped[int] = mapped_column(primary_key=True)
    contest_id: Mapped[int]
    index: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(Text)
    rating: Mapped[int | None]  # NULL when Codeforces has not rated the problem
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text))  # empty list when there are none
    solved_count: Mapped[int | None]  # only known for listed problems

    # False for problems seen only in submissions (gym, Div1/Div2 twins, some special contests).
    in_problemset: Mapped[bool]
    # Set when this is the unlisted twin of a listed problem. NULL means "not a known twin".
    # To count each problem once, group by COALESCE(canonical_problem_id, id).
    canonical_problem_id: Mapped[int | None] = mapped_column(ForeignKey("problems.id"))

    # When the official problem list last contained this problem. NULL for unlisted problems.
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("contest_id", "index", name="uq_problems_contest_id_index"),
        Index("ix_problems_name", "name"),
    )
