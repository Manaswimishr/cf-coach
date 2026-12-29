"""Records a C++ program. Only the verified owner of the handle may do this.

The handle is in the address because of that rule: it is the same check as for all private data.
The code is not stored and never written to a log.
"""

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.access import Refused, require_owner
from app.db import get_session
from app.services.recording import Recording
from app.services.sandbox import SandboxBusy, SandboxError, TooLarge, run_code

logger = logging.getLogger(__name__)
private = APIRouter(prefix="/users/{handle}", dependencies=[Depends(require_owner)])


class RunRequest(BaseModel):
    code: str
    input: str = ""


@private.post("/visualizer")
def visualize(run: RunRequest, session: Session = Depends(get_session)) -> Recording:
    # A run takes up to 25 seconds. Give the database connection back before it, not after it.
    session.close()
    try:
        return run_code(run.code, run.input)
    except TooLarge as error:
        raise Refused(413, "too_large", str(error)) from error
    except SandboxBusy as error:
        raise Refused(429, "visualizer_busy", str(error)) from error
    except SandboxError as error:
        logger.error("The visualizer failed: %s", error)
        raise Refused(
            503,
            "visualizer_unavailable",
            "The code could not be run. The backend terminal shows the reason, in the line that "
            "starts with: The visualizer failed",
        ) from error
