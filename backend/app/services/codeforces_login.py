"""Asking Codeforces which handle somebody owns, with OpenID Connect.

The steps are the same as in oauth.py. The difference is the last one: Codeforces does not give us a
token to ask "who is this?". It answers directly with an ID token, a small signed text that contains
the handle.

Codeforces lists no support for PKCE, so we do not rely on it. The `state` and our client secret
protect this flow.
"""

from urllib.parse import urlencode

import httpx2
import jwt

from app.services.oauth import SignInFailed, read_json

# From https://codeforces.com/.well-known/openid-configuration
ISSUER = "https://codeforces.com"
AUTHORIZE_URL = "https://codeforces.com/oauth/authorize"
TOKEN_URL = "https://codeforces.com/oauth/token"

CLOCK_TOLERANCE = 60  # seconds, because the clock of this computer may be slightly wrong


def codeforces_url(client_id: str, redirect_uri: str, state: str) -> str:
    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid",
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


def fetch_handle(
    http: httpx2.Client, client_id: str, client_secret: str, redirect_uri: str, code: str
) -> str:
    """Exchange the one-time code for the handle of the person who approved."""
    try:
        answer = read_json(
            http.post(
                TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "code": code,
                },
                headers={"Accept": "application/json"},
            )
        )
    except httpx2.HTTPError as error:
        raise SignInFailed(type(error).__name__) from error
    id_token = answer.get("id_token")
    if not isinstance(id_token, str):  # errors arrive with status 200
        raise SignInFailed(f"no ID token: {answer.get('error')}")
    return read_handle(id_token, client_id, client_secret)


def read_handle(id_token: str, client_id: str, client_secret: str) -> str:
    """Check the ID token and return its handle. PyJWT does the checks."""
    try:
        claims = jwt.decode(
            id_token,
            # Codeforces signs with our client secret, which only we and Codeforces know.
            key=client_secret,
            # Fixed by us. A token must never choose how it is checked: it could say "none".
            algorithms=["HS256"],
            issuer=ISSUER,  # made by Codeforces
            audience=client_id,  # made for this app, not for another one
            leeway=CLOCK_TOLERANCE,
            options={"require": ["iss", "aud", "exp", "iat"]},  # "exp": not expired
        )
    except jwt.InvalidTokenError as error:
        raise SignInFailed(f"bad ID token: {type(error).__name__}") from error
    handle = claims.get("handle")
    if not isinstance(handle, str) or not handle:
        raise SignInFailed("the ID token has no handle")
    return handle
