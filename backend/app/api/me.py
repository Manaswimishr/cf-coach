"""The signed-in account: who it is, proving a handle, deleting it."""

from contextlib import AbstractContextManager
from datetime import datetime

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app.api.access import SESSION_COOKIE, find_account, get_settings, require_account
from app.api.limits import PROOFS, lookup_guard
from app.api.problems import ProblemResponse, problem_response
from app.api.profile import get_client
from app.codeforces.client import CodeforcesClient
from app.config import Settings
from app.db import get_engine, get_session
from app.models import Account, HandleProof, Identity, Problem, User
from app.services.oauth import PROVIDERS
from app.services.ownership import check_proof, owned_handle, running_proof, start_proof
from app.services.profile import get_user_id

router = APIRouter(prefix="/me")


class IdentityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    name: str


class ProofResponse(BaseModel):
    handle: str
    problem: ProblemResponse
    expires_at: datetime


class AccountResponse(BaseModel):
    identities: list[IdentityResponse]
    handle: str | None  # the verified one
    proof: ProofResponse | None  # a running ownership test


class MeResponse(BaseModel):
    account: AccountResponse | None  # None: not signed in
    providers: list[str]  # that this installation can use
    verify_with_codeforces: bool  # False: only the compilation error is possible
    visualizer: bool  # False: switched off in the settings


class ProofRequest(BaseModel):
    handle: str


def proof_response(session: Session, proof: HandleProof) -> ProofResponse:
    return ProofResponse(
        handle=session.get_one(User, proof.user_id).handle,
        problem=problem_response(session.get_one(Problem, proof.problem_id)),
        expires_at=proof.expires_at,
    )


@router.get("")
def me(
    response: Response,
    account_id: int | None = Depends(find_account),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MeResponse:
    """Works without signing in: the page asks this first."""
    response.headers["Cache-Control"] = "no-store"
    providers = [name for name in PROVIDERS if settings.oauth_credentials(name) is not None]
    with_codeforces = settings.oauth_credentials("codeforces") is not None
    if account_id is None:
        return MeResponse(
            account=None,
            providers=providers,
            verify_with_codeforces=with_codeforces,
            visualizer=settings.visualizer_enabled,
        )
    identities = session.scalars(
        select(Identity).where(Identity.account_id == account_id).order_by(Identity.provider)
    )
    proof = running_proof(session, account_id)
    account = AccountResponse(
        identities=[IdentityResponse.model_validate(identity) for identity in identities],
        handle=owned_handle(session, account_id),
        proof=proof_response(session, proof) if proof else None,
    )
    return MeResponse(
        account=account,
        providers=providers,
        verify_with_codeforces=with_codeforces,
        visualizer=settings.visualizer_enabled,
    )


@router.post("/proof")
def begin_proof(
    body: ProofRequest,
    account_id: int = Depends(require_account),
    engine: Engine = Depends(get_engine),
    client: CodeforcesClient = Depends(get_client),
    session: Session = Depends(get_session),
    guard: AbstractContextManager = Depends(lookup_guard),
) -> ProofResponse:
    PROOFS.take(account_id)
    user = session.get_one(User, get_user_id(engine, client, body.handle.strip(), guard))
    proof = start_proof(session, client, account_id, user)
    session.commit()
    return proof_response(session, proof)


@router.post("/proof/check", status_code=204)
def finish_proof(
    account_id: int = Depends(require_account),
    client: CodeforcesClient = Depends(get_client),
    session: Session = Depends(get_session),
) -> None:
    PROOFS.take(account_id)
    check_proof(session, client, account_id)
    session.commit()


@router.delete("", status_code=204)
def delete_account(
    response: Response,
    account_id: int = Depends(require_account),
    session: Session = Depends(get_session),
) -> None:
    """Deletes logins, sessions, claims, clicks and saved recommendations with it.

    The Codeforces history stays, because it is a copy of public data and not part of the account.
    """
    session.execute(delete(Account).where(Account.id == account_id))
    session.commit()
    response.delete_cookie(SESSION_COOKIE)
