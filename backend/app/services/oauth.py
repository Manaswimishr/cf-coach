"""Signing in with Google or GitHub: the OAuth 2.0 "authorization code" flow, step by step.

1. We send the browser to the provider, with a random `state` and a hashed random `verifier`.
2. The person signs in there. We never see their password.
3. The provider sends the browser back to us with a one-time `code` and the same `state`.
4. Our backend exchanges the code, our client secret and the verifier for an access token.
5. With the token we ask who this is. Then the token is thrown away.

`state` proves that the answer belongs to a sign-in started in this browser. The verifier (PKCE)
makes a stolen code useless, because only we know the text behind the hash.
"""

import base64
import hashlib
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx2


@dataclass(frozen=True)
class Provider:
    title: str
    authorize_url: str
    token_url: str
    user_url: str
    scope: str
    id_field: str
    name_field: str


# The scopes ask for as little as possible. Neither includes the email address.
PROVIDERS = {
    "google": Provider(
        title="Google",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        user_url="https://openidconnect.googleapis.com/v1/userinfo",
        scope="openid profile",
        id_field="sub",
        name_field="name",
    ),
    "github": Provider(
        title="GitHub",
        authorize_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",
        user_url="https://api.github.com/user",
        scope="",  # an empty scope can read public information only
        id_field="id",
        name_field="login",
    ),
}


class SignInFailed(Exception):
    """The provider did not confirm who this is."""


def authorization_url(
    provider: Provider, client_id: str, redirect_uri: str, state: str, verifier: str
) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    query = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": provider.scope,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",  # never sign in silently, for shared computers
    }
    return f"{provider.authorize_url}?{urlencode(query)}"


def fetch_identity(
    http: httpx2.Client,
    provider: Provider,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    code: str,
    verifier: str,
) -> tuple[str, str]:
    """Exchange the code. Returns the provider's id for this person, and a name to show."""
    try:
        token = read_json(
            http.post(
                provider.token_url,
                data={
                    "grant_type": "authorization_code",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                    "code": code,
                    "code_verifier": verifier,
                },
                headers={"Accept": "application/json"},
            )
        )
        if "access_token" not in token:  # GitHub reports errors with status 200
            raise SignInFailed(f"no access token: {token.get('error')}")
        person = read_json(
            http.get(
                provider.user_url,
                headers={
                    "Authorization": f"Bearer {token['access_token']}",
                    "Accept": "application/json",
                },
            )
        )
    except httpx2.HTTPError as error:
        raise SignInFailed(type(error).__name__) from error
    if not person.get(provider.id_field):
        raise SignInFailed("the answer has no user id")
    provider_user_id = str(person[provider.id_field])
    return provider_user_id, str(person.get(provider.name_field) or provider.title)


def read_json(response: httpx2.Response) -> dict:
    """Error messages contain no tokens, because they end up in our log."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise SignInFailed(f"HTTP {response.status_code} without JSON")
    if response.status_code >= 400:
        raise SignInFailed(f"HTTP {response.status_code}: {body.get('error')}")
    return body
