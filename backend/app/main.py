import logging

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import auth, codeforces_login, health, me, profile, recommendations, visualizer
from app.api.access import Refused, check_origin
from app.codeforces.client import CodeforcesError, HandleNotFound
from app.services.ownership import ProofFailed
from app.services.recommendations import RecommendationsNotBuilt

logger = logging.getLogger(__name__)

# A request body is read before we know who sent it, so nobody may send a very large one.
MAX_BODY_BYTES = 1_000_000

app = FastAPI(
    title="CF Coach",
    dependencies=[Depends(check_origin)],
    max_body_size=MAX_BODY_BYTES,
    openapi_url=None,  # no public list of all addresses, and so no /docs page either
)
app.include_router(health.router)
app.include_router(profile.router)
app.include_router(profile.private)
app.include_router(recommendations.private)
app.include_router(visualizer.router)
# Before auth, whose addresses /auth/{provider}/... would match "codeforces" as well.
app.include_router(codeforces_login.router)
app.include_router(auth.router)
app.include_router(me.router)


@app.exception_handler(Refused)
def refused(request: Request, error: Refused) -> JSONResponse:
    return error_response(error.status, error.code, str(error))


@app.exception_handler(ProofFailed)
def proof_failed(request: Request, error: ProofFailed) -> JSONResponse:
    return error_response(409, error.code, str(error))


# FastAPI picks the handler of the most specific class, so HandleNotFound does not reach the
# handler of its parent class CodeforcesError.
@app.exception_handler(HandleNotFound)
def handle_not_found(request: Request, error: HandleNotFound) -> JSONResponse:
    return error_response(404, "handle_not_found", "No Codeforces user has this handle.")


@app.exception_handler(profile.NoSubmissions)
def no_submissions(request: Request, error: profile.NoSubmissions) -> JSONResponse:
    return error_response(404, "no_submissions", str(error))


@app.exception_handler(RecommendationsNotBuilt)
def recommendations_not_built(request: Request, error: RecommendationsNotBuilt) -> JSONResponse:
    logger.error("Recommendations are not available: %s", error)
    return error_response(
        503,
        "recommendations_not_built",
        "Recommendations are not prepared on this computer yet. The README explains how, in "
        "the part about collected data.",
    )


@app.exception_handler(CodeforcesError)
def codeforces_unavailable(request: Request, error: CodeforcesError) -> JSONResponse:
    logger.error("Codeforces request failed: %s", error)
    return error_response(
        503, "codeforces_unavailable", "Codeforces is not answering. Try again in a few minutes."
    )


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status)
