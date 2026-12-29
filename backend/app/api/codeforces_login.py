"""Verify with Codeforces: the quick way to prove a handle.

This is not a way to sign in. Somebody who is already signed in connects their handle.
"""

import logging
import secrets
from contextlib import AbstractContextManager

import httpx2
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.api.access import Refused, find_account, get_settings, require_account
from app.api.auth import back_to_app, callback_url, get_http, set_cookie
from app.api.limits import PROOFS, lookup_guard
from app.api.profile import get_client
from app.codeforces.client import CodeforcesClient, CodeforcesError
from app.codeforces.rate_limiter import RateLimiter
from app.config import Settings
from app.db import get_engine, get_session
from app.models import User
from app.services.codeforces_login import codeforces_url, fetch_handle
from app.services.oauth import SignInFailed
from app.services.ownership import claim_handle
from app.services.profile import HANDLE_PATTERN, get_user_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/codeforces")

VERIFY_COOKIE = "cf_coach_verify"  # remembers a started verification for 10 minutes


def get_rate_limiter(engine: Engine = Depends(get_engine)) -> RateLimiter:
    return RateLimiter(engine)


@router.get("/verify")
def verify(
    handle: str,
    account_id: int = Depends(require_account),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    credentials = settings.oauth_credentials("codeforces")
    if credentials is None:
        raise Refused(503, "provider_not_set_up", "Verify with Codeforces is not set up.")
    if not HANDLE_PATTERN.fullmatch(handle):
        raise Refused(404, "handle_not_found", "No Codeforces user has this handle.")
    state = secrets.token_urlsafe(32)
    url = codeforces_url(credentials[0], callback_url(settings, "codeforces"), state)
    response = RedirectResponse(url, status_code=303)
    set_cookie(response, settings, VERIFY_COOKIE, f"{state}|{account_id}|{handle}", age=600)
    return response


@router.get("/callback")
def callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    settings: Settings = Depends(get_settings),
    account_id: int | None = Depends(find_account),
    session: Session = Depends(get_session),
    engine: Engine = Depends(get_engine),
    http: httpx2.Client = Depends(get_http),
    client: CodeforcesClient = Depends(get_client),
    rate_limiter: RateLimiter = Depends(get_rate_limiter),
    guard: AbstractContextManager = Depends(lookup_guard),
) -> RedirectResponse:
    """Codeforces sends the browser here. Every answer leads back to the page."""
    flow = request.cookies.get(VERIFY_COOKIE, "").split("|")
    # The same browser must finish it, and it must still be signed in to the same account.
    if (
        len(flow) != 3
        or not secrets.compare_digest(flow[0].encode(), state.encode())
        or flow[1] != str(account_id)
    ):
        return back_to_app(settings, "verify_expired", cookie=VERIFY_COOKIE)
    wanted = flow[2]

    def back(result: str) -> RedirectResponse:
        return back_to_app(settings, result, cookie=VERIFY_COOKIE, handle=wanted)

    if error or not code:
        return back("verify_cancelled" if error == "access_denied" else "verify_failed")
    credentials = settings.oauth_credentials("codeforces")
    if credentials is None:
        return back("verify_failed")
    PROOFS.take(account_id)
    try:
        rate_limiter.wait()  # this request counts towards the limit too
        handle = fetch_handle(http, *credentials, callback_url(settings, "codeforces"), code)
        if handle.lower() != wanted.lower():
            # Connecting the other handle would replace the current one without being asked to.
            return back("other_handle")
        user_id = get_user_id(engine, client, handle, guard)
    except (SignInFailed, CodeforcesError) as problem:
        logger.error("Verify with Codeforces failed: %s", problem)
        return back("verify_failed")
    claim_handle(session, account_id, session.get_one(User, user_id))
    session.commit()
    return back("verified")
