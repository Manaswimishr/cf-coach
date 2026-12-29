"""Who may do what. Every rule about private data is in this file.

- no dependency: public
- require_account: any signed-in account
- require_owner: only the account that has proved that it owns the handle in the address
"""

from functools import lru_cache

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session
from app.models import HandleClaim
from app.services.accounts import find_account_id
from app.services.ownership import find_active_claim

SESSION_COOKIE = "cf_coach_session"


class Refused(Exception):
    """Answered with this status and an explanation."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


@lru_cache
def get_settings() -> Settings:
    return Settings()


def check_origin(request: Request, settings: Settings = Depends(get_settings)) -> None:
    """Refuse changes that another website sends through the visitor's browser (CSRF).

    The cookie is SameSite=Lax, so browsers already leave it out of such requests. This is a second
    lock. Browsers always send Origin with POST, PUT and DELETE, and a page cannot fake it.
    """
    origin = request.headers.get("origin")
    if request.method in ("GET", "HEAD", "OPTIONS") or origin is None:
        return
    if origin != settings.app_url:
        raise Refused(403, "wrong_origin", f"Open the app at {settings.app_url} to do this.")


def find_account(request: Request, session: Session = Depends(get_session)) -> int | None:
    token = request.cookies.get(SESSION_COOKIE)
    return find_account_id(session, token) if token else None


def require_account(
    response: Response, account_id: int | None = Depends(find_account)
) -> int:
    if account_id is None:
        raise Refused(401, "not_signed_in", "Please sign in first.")
    response.headers["Cache-Control"] = "no-store"  # no copies in the browser or on the way
    return account_id


def require_owner(
    handle: str,
    account_id: int = Depends(require_account),
    session: Session = Depends(get_session),
) -> HandleClaim:
    claim = find_active_claim(session, account_id, handle)
    if claim is None:
        # The same answer for handles that do not exist: it must not reveal anything.
        raise Refused(403, "not_the_owner", "Only the verified owner of this handle can see this.")
    return claim
