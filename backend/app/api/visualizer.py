"""Records a C++ program. Everybody may do this, also without signing in.

The code comes from strangers, so the backend does not run it: it asks the separate code runner.
The code is not stored and never written to a log.
"""

import logging
from functools import lru_cache

import httpx2
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.access import Refused, find_account, get_settings
from app.api.limits import RUNS, visitor_address
from app.config import Settings
from app.db import get_session
from app.services import visualizer
from app.services.recording import Recording

logger = logging.getLogger(__name__)
router = APIRouter()  # public


class RunRequest(BaseModel):
    code: str
    input: str = ""


@lru_cache
def get_runner() -> httpx2.Client:
    # The runner stops every run after 25 seconds. trust_env: never send the code through a proxy.
    return httpx2.Client(timeout=35, trust_env=False)


@router.post("/visualizer")
def visualize(
    run: RunRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    runner: httpx2.Client = Depends(get_runner),
    account_id: int | None = Depends(find_account),
    session: Session = Depends(get_session),
) -> Recording:
    if not settings.visualizer_enabled:
        raise Refused(503, "visualizer_off", "The visualizer is switched off at the moment.")
    response.headers["Cache-Control"] = "no-store"
    # A run takes up to 25 seconds. Give the database connection back before it, not after it.
    session.close()

    keys = [f"address {visitor_address(request)}"]
    if account_id is not None:
        keys.append(f"account {account_id}")
    for key in keys:
        RUNS.take(key)
    try:
        return visualizer.record(runner, settings.runner_url, run.code, run.input)
    except visualizer.TooLarge as error:
        raise Refused(413, "too_large", str(error)) from error
    except visualizer.RunnerBusy as error:
        for key in keys:
            RUNS.give_back(key)  # nothing has run
        raise Refused(429, "visualizer_busy", str(error)) from error
    except visualizer.RunnerFailed as error:
        logger.error("The visualizer failed: %s", error)
        raise Refused(
            503,
            "visualizer_unavailable",
            "The code could not be run. The log of the backend shows the reason.",
        ) from error
