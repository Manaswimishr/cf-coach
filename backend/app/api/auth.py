"""Signing in with Google or GitHub, and adding the other one to the same account."""

import logging
import secrets
from typing import Literal
from urllib.parse import urlencode

import httpx2
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.access import SESSION_COOKIE, Refused, find_account, get_settings, require_account
from app.config import Settings
from app.db import get_session
from app.services import accounts
from app.services.oauth import PROVIDERS, SignInFailed, authorization_url, fetch_identity

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth")

FLOW_COOKIE = "cf_coach_flow"  # remembers a started sign-in for 10 minutes
ProviderName = Literal["google", "github"]


def get_http() -> httpx2.Client:
    return httpx2.Client(timeout=15)


def set_cookie(response: Response, settings: Settings, name: str, value: str, age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=age,
        httponly=True,  # JavaScript cannot read it
        secure=settings.app_url.startswith("https://"),  # never sent over plain HTTP
        samesite="lax",  # not sent with requests that other websites start
    )


def back_to_app(
    settings: Settings, result: str, cookie: str = FLOW_COOKIE, handle: str = ""
) -> RedirectResponse:
    """Show the page again, with the result and maybe a handle in the address."""
    query = urlencode({"sign_in": result} | ({"handle": handle} if handle else {}))
    response = RedirectResponse(f"{settings.app_url}/?{query}", status_code=303)
    response.delete_cookie(cookie)
    return response


def callback_url(settings: Settings, provider: str) -> str:
    # The browser reaches the backend through /api on the address of the app.
    return f"{settings.app_url}/api/auth/{provider}/callback"


def start(settings: Settings, provider: ProviderName, purpose: str) -> RedirectResponse:
    credentials = settings.oauth_credentials(provider)
    if credentials is None:
        title = PROVIDERS[provider].title
        raise Refused(503, "provider_not_set_up", f"Sign-in with {title} is not set up.")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    url = authorization_url(
        PROVIDERS[provider], credentials[0], callback_url(settings, provider), state, verifier
    )
    response = RedirectResponse(url, status_code=303)
    flow = ".".join([purpose, provider, state, verifier])
    set_cookie(response, settings, FLOW_COOKIE, flow, age=600)
    return response


@router.get("/{provider}/login")
def login(provider: ProviderName, settings: Settings = Depends(get_settings)) -> RedirectResponse:
    return start(settings, provider, "login")


@router.get("/{provider}/link", dependencies=[Depends(require_account)])
def link(provider: ProviderName, settings: Settings = Depends(get_settings)) -> RedirectResponse:
    """Add this provider to the account that is signed in."""
    return start(settings, provider, "link")


@router.get("/{provider}/callback")
def callback(
    provider: ProviderName,
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    settings: Settings = Depends(get_settings),
    account_id: int | None = Depends(find_account),
    session: Session = Depends(get_session),
    http: httpx2.Client = Depends(get_http),
) -> RedirectResponse:
    """The provider sends the browser here. The visitor sees a page, so errors are redirects too."""
    flow = request.cookies.get(FLOW_COOKIE, "").split(".")
    if len(flow) != 4 or flow[1] != provider or not secrets.compare_digest(
        flow[2].encode(), state.encode()
    ):
        return back_to_app(settings, "expired")
    purpose, _, _, verifier = flow
    if error or not code:
        return back_to_app(settings, "cancelled" if error == "access_denied" else "failed")

    credentials = settings.oauth_credentials(provider)
    if credentials is None:
        return back_to_app(settings, "failed")
    try:
        provider_user_id, name = fetch_identity(
            http, PROVIDERS[provider], *credentials, callback_url(settings, provider), code, verifier
        )
    except SignInFailed as problem:
        logger.error("Sign-in with %s failed: %s", provider, problem)
        return back_to_app(settings, "failed")

    if purpose == "link":
        if account_id is None:
            return back_to_app(settings, "expired")
        try:
            accounts.link_identity(session, account_id, provider, provider_user_id, name)
        except accounts.LinkRefused as refusal:
            return back_to_app(settings, refusal.code)
        session.commit()
        return back_to_app(settings, "linked")

    account_id = accounts.find_or_create_account(session, provider, provider_user_id, name)
    if old_token := request.cookies.get(SESSION_COOKIE):
        accounts.end_session(session, old_token)
    token = accounts.start_session(session, account_id)  # always a new token
    session.commit()
    response = back_to_app(settings, "ok")
    age = int(accounts.SESSION_LENGTH.total_seconds())
    set_cookie(response, settings, SESSION_COOKIE, token, age)
    return response


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, session: Session = Depends(get_session)) -> None:
    if token := request.cookies.get(SESSION_COOKIE):
        accounts.end_session(session, token)
        session.commit()
    response.delete_cookie(SESSION_COOKIE)
