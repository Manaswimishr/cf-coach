"""Database models. Import every model module here so Alembic can see its tables."""

from app.models.account import (
    Account,
    HandleClaim,
    HandleProof,
    Identity,
    LoginSession,
    RevisitClick,
    RevisitSkip,
    SavedRecommendation,
)
from app.models.api_rate_limit import ApiRateLimit
from app.models.base import Base
from app.models.problem import Problem
from app.models.rating_change import RatingChange
from app.models.recommender_files import RecommenderFiles
from app.models.submission import Submission
from app.models.user import User

__all__ = [
    "Account",
    "ApiRateLimit",
    "Base",
    "HandleClaim",
    "HandleProof",
    "Identity",
    "LoginSession",
    "Problem",
    "RatingChange",
    "RecommenderFiles",
    "RevisitClick",
    "RevisitSkip",
    "SavedRecommendation",
    "Submission",
    "User",
]
