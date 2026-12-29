"""Tables for people who sign in. The `users` table means Codeforces users, which is something else."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Account(Base):
    """One person using this app. Deleting the row deletes everything below as well."""

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Identity(Base):
    """A Google or GitHub login of an account. We never ask for or store an email address."""

    __tablename__ = "identities"

    # The provider's own id never changes, unlike a name. As the primary key, it can belong to
    # only one account.
    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    provider_user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)  # only to show "Signed in as ..."

    __table_args__ = (
        CheckConstraint("provider IN ('google', 'github')", name="provider"),
        UniqueConstraint("account_id", "provider"),  # at most one of each
    )


class LoginSession(Base):
    """A signed-in browser. The browser has a random token, we keep only its hash."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HandleProof(Base):
    """A running ownership test: "submit code that does not compile to this problem"."""

    __tablename__ = "handle_proofs"

    account_id: Mapped[int] = mapped_column(  # one test at a time per account
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    problem_id: Mapped[int] = mapped_column(ForeignKey("problems.id"))
    # The newest submission when the test began. Only later ones count.
    after_submission_id: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HandleClaim(Base):
    """This account has proved that it owns this Codeforces user.

    Only an active claim gives access. When a newer proof wins, the old claim stays inactive, so
    its saved history is hidden but not lost if that account proves ownership again.
    """

    __tablename__ = "handle_claims"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool]

    __table_args__ = (
        UniqueConstraint("account_id", "user_id"),
        # The database itself guarantees one owner per handle and one handle per account.
        Index("uq_handle_claims_active_user", "user_id", unique=True, postgresql_where=text("active")),
        Index(
            "uq_handle_claims_active_account",
            "account_id",
            unique=True,
            postgresql_where=text("active"),
        ),
    )


class RevisitClick(Base):
    """One click on "Done" in the revisit list."""

    __tablename__ = "revisit_clicks"

    claim_id: Mapped[int] = mapped_column(
        ForeignKey("handle_claims.id", ondelete="CASCADE"), primary_key=True
    )
    problem_id: Mapped[int] = mapped_column(ForeignKey("problems.id"), primary_key=True)
    clicked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)


class RevisitSkip(Base):
    """A problem that the owner does not want to see in the revisit list."""

    __tablename__ = "revisit_skips"

    claim_id: Mapped[int] = mapped_column(
        ForeignKey("handle_claims.id", ondelete="CASCADE"), primary_key=True
    )
    problem_id: Mapped[int] = mapped_column(ForeignKey("problems.id"), primary_key=True)


class SavedRecommendation(Base):
    """One recommended problem, as it was shown first on that day."""

    __tablename__ = "saved_recommendations"

    claim_id: Mapped[int] = mapped_column(
        ForeignKey("handle_claims.id", ondelete="CASCADE"), primary_key=True
    )
    shown_on: Mapped[date] = mapped_column(Date, primary_key=True)  # in the owner's time zone
    tab: Mapped[str] = mapped_column(String(16), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)  # 1 is the first
    problem_id: Mapped[int] = mapped_column(ForeignKey("problems.id"))
    reason: Mapped[str] = mapped_column(Text)
    solve_chance: Mapped[str | None] = mapped_column(String(16))
