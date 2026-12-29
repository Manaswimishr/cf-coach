import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import health, profile, recommendations
from app.codeforces.client import CodeforcesError, HandleNotFound
from app.services.recommendations import RecommendationsNotBuilt

logger = logging.getLogger(__name__)

app = FastAPI(title="CF Coach")
app.include_router(health.router)
app.include_router(profile.router)
app.include_router(recommendations.router)


# FastAPI picks the handler of the most specific class, so HandleNotFound does not reach the
# handler of its parent class CodeforcesError.
@app.exception_handler(HandleNotFound)
def handle_not_found(request: Request, error: HandleNotFound) -> JSONResponse:
    handle = request.path_params["handle"]
    return error_response(404, "handle_not_found", f"No Codeforces user is called '{handle}'.")


@app.exception_handler(profile.NoSubmissions)
def no_submissions(request: Request, error: profile.NoSubmissions) -> JSONResponse:
    return error_response(404, "no_submissions", str(error))


@app.exception_handler(RecommendationsNotBuilt)
def recommendations_not_built(request: Request, error: RecommendationsNotBuilt) -> JSONResponse:
    logger.error("Recommendations are not available: %s", error)
    return error_response(
        503,
        "recommendations_not_built",
        "Recommendations are not prepared yet. Run this in the project folder: "
        "python ml/build_recommender.py",
    )


@app.exception_handler(CodeforcesError)
def codeforces_unavailable(request: Request, error: CodeforcesError) -> JSONResponse:
    logger.error("Codeforces request failed: %s", error)
    return error_response(
        503, "codeforces_unavailable", "Codeforces is not answering. Try again in a few minutes."
    )


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status)
