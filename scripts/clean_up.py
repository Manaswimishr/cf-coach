"""Delete users who were looked up but not seen again for 30 days. The server runs this every night.

    python scripts/clean_up.py
"""

import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.services.cleanup import delete_old_lookups  # noqa: E402

if __name__ == "__main__":
    with Session(get_engine()) as session, session.begin():
        print(f"Deleted {delete_old_lookups(session, datetime.now(UTC))} old lookups.")
