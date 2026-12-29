"""Proving that an account owns a Codeforces handle.

There are two ways. With "Verify with Codeforces", Codeforces itself tells us the handle: see
codeforces_login.py. The other way needs no keys and is in this file: the person submits code that
does not compile to a problem that we choose at random. Only the owner can submit under that handle,
and the official API shows us the submission. A compilation error changes neither the rating nor the
solved problems. Both ways end in claim_handle.
"""

import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.codeforces.client import CodeforcesClient
from app.models import HandleClaim, HandleProof, Problem, Submission, User

TIME_LIMIT = timedelta(minutes=10)
RECENT = 50  # submissions to look at


class ProofFailed(Exception):
    """`code` says why. The message is for the person."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def start_proof(
    session: Session, client: CodeforcesClient, account_id: int, user: User
) -> HandleProof:
    # Submission ids only grow. Comparing ids instead of times means that a wrong clock on this
    # computer cannot matter, and that an older compilation error can never be used.
    recent = client.get_recent_submissions(user.handle, 1)
    newest = max((submission.id for submission in recent), default=0)
    proof = HandleProof(
        account_id=account_id,
        user_id=user.id,
        problem_id=choose_problem(session),
        after_submission_id=newest,
        expires_at=datetime.now(UTC) + TIME_LIMIT,
    )
    return session.merge(proof)  # replaces a test that was already running


def choose_problem(session: Session) -> int:
    """Any normal problem. It must be impossible to guess, hence `secrets` and not `random`."""
    problem_ids = session.scalars(
        select(Problem.id).where(
            Problem.in_problemset,
            Problem.rating.is_not(None),
            ~Problem.tags.contains(["*special"]),  # some of these accept only one language
        )
    ).all()
    if not problem_ids:
        raise ProofFailed("no_problems", "The problem list is empty. Try again in a few minutes.")
    return secrets.choice(problem_ids)


def running_proof(session: Session, account_id: int) -> HandleProof | None:
    proof = session.get(HandleProof, account_id)
    return proof if proof is not None and proof.expires_at > datetime.now(UTC) else None


def check_proof(session: Session, client: CodeforcesClient, account_id: int) -> None:
    """Look for the submission. If it is there, the account becomes the owner."""
    proof = running_proof(session, account_id)
    if proof is None:
        raise ProofFailed("proof_expired", "The 10 minutes are over. Please start again.")
    user = session.get_one(User, proof.user_id)
    problem = session.get_one(Problem, proof.problem_id)
    found = any(
        submission.id > proof.after_submission_id
        and submission.problem.contest_id == problem.contest_id
        and submission.problem.index == problem.index
        and submission.verdict == "COMPILATION_ERROR"
        and not submission.author.is_team
        for submission in client.get_recent_submissions(user.handle, RECENT)
    )
    if not found:
        raise ProofFailed(
            "proof_not_found",
            f"No new compilation error by {user.handle} on this problem yet. Codeforces can need "
            "a minute. If your code compiled, submit again.",
        )
    claim_handle(session, account_id, user)
    session.delete(proof)
    # Someone whose first submission was the proof: fetch them again to get it.
    if session.scalar(select(Submission.id).where(Submission.user_id == user.id).limit(1)) is None:
        user.fetched_at = None


def claim_handle(session: Session, account_id: int, user: User) -> HandleClaim:
    """Make the account the only owner of the handle. The newest proof wins."""
    # Two accounts could finish their proofs at the same moment. This makes the second one wait.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    session.execute(
        update(HandleClaim)
        .where((HandleClaim.user_id == user.id) | (HandleClaim.account_id == account_id))
        .values(active=False)
    )
    claim = session.scalar(
        select(HandleClaim).where(
            HandleClaim.user_id == user.id, HandleClaim.account_id == account_id
        )
    )
    if claim is None:
        claim = HandleClaim(account_id=account_id, user_id=user.id)
        session.add(claim)
    claim.active = True
    claim.verified_at = datetime.now(UTC)
    return claim


def owned_handle(session: Session, account_id: int) -> str | None:
    return session.scalar(
        select(User.handle)
        .join(HandleClaim, HandleClaim.user_id == User.id)
        .where(HandleClaim.account_id == account_id, HandleClaim.active)
    )


def find_active_claim(session: Session, account_id: int, handle: str) -> HandleClaim | None:
    """The claim that lets this account see the private data of this handle.

    It reads only the claim and not the User. SQLAlchemy would remember the User, and the endpoint
    would then miss changes made by a refresh from Codeforces.
    """
    return session.scalar(
        select(HandleClaim)
        .join(User, User.id == HandleClaim.user_id)
        .where(
            HandleClaim.account_id == account_id,
            HandleClaim.active,
            func.lower(User.handle) == handle.lower(),
        )
    )


def move_claims(session: Session, from_user_ids: list[int], to_user_id: int) -> None:
    """Several rows turned out to be one Codeforces user who changed their handle.

    The claims move to the row that stays. The rules still hold: one claim per account and user,
    and only the newest active claim remains active.
    """
    claims = session.scalars(
        select(HandleClaim)
        .where(HandleClaim.user_id.in_([*from_user_ids, to_user_id]))
        .order_by(HandleClaim.active.desc(), HandleClaim.verified_at.desc())
    ).all()
    kept = {}  # account id -> its claim
    for claim in claims:
        if claim.account_id in kept:
            session.delete(claim)
        else:
            claim.active = claim.active and not kept
            kept[claim.account_id] = claim
    session.flush()  # the database checks its unique rules at every step, so make room first
    for claim in kept.values():
        claim.user_id = to_user_id
    session.flush()
