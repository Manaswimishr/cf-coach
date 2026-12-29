"""Accounts, their Google and GitHub logins, and signed-in browsers."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Account, Identity, LoginSession

SESSION_LENGTH = timedelta(days=30)


class LinkRefused(Exception):
    """This login cannot be added to this account. `code` says why."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def find_or_create_account(
    session: Session, provider: str, provider_user_id: str, name: str
) -> int:
    """The account of this login. A login we have never seen always gets a new, empty account."""
    identity = session.get(Identity, (provider, provider_user_id))
    if identity is not None:
        identity.name = name
        return identity.account_id
    account = Account()
    session.add(account)
    session.flush()  # gives the account its id
    session.add(
        Identity(
            provider=provider,
            provider_user_id=provider_user_id,
            account_id=account.id,
            name=name,
        )
    )
    return account.id


def link_identity(
    session: Session, account_id: int, provider: str, provider_user_id: str, name: str
) -> None:
    """Add a second login to an account. Two existing accounts are never merged."""
    identity = session.get(Identity, (provider, provider_user_id))
    if identity is not None:
        if identity.account_id != account_id:
            raise LinkRefused("belongs_to_other_account")
        return  # already linked
    linked = select(Identity).where(
        Identity.account_id == account_id, Identity.provider == provider
    )
    if session.scalar(linked) is not None:
        raise LinkRefused("provider_already_linked")
    session.add(
        Identity(
            provider=provider,
            provider_user_id=provider_user_id,
            account_id=account_id,
            name=name,
        )
    )


def hash_token(token: str) -> str:
    """Someone who can read our database cannot sign in with the hash.

    Plain SHA-256 is enough, because the token is long and random. Slow hashes are for passwords,
    which can be guessed.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(session: Session, account_id: int) -> str:
    """Returns the token for the browser."""
    now = datetime.now(UTC)
    session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    session.add(
        LoginSession(
            token_hash=hash_token(token), account_id=account_id, expires_at=now + SESSION_LENGTH
        )
    )
    return token


def find_account_id(session: Session, token: str) -> int | None:
    return session.scalar(
        select(LoginSession.account_id).where(
            LoginSession.token_hash == hash_token(token),
            LoginSession.expires_at > datetime.now(UTC),
        )
    )


def end_session(session: Session, token: str) -> None:
    session.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
