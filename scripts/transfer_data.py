"""Bring the prepared recommendations to the server.

    python scripts/transfer_data.py export    on your computer, after ml/build_recommender.py
    python scripts/transfer_data.py import    on the server

Both use the file data/server_data.zip. Copy it to the server in between. Safe to repeat.
"""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # lets this script import the backend's code

from sqlalchemy.orm import Session  # noqa: E402

from app.db import get_engine  # noqa: E402
from app.services.recommendations import DATA_FILE, MODEL_FILE  # noqa: E402
from app.services.transfer import export_data, import_data  # noqa: E402

ZIP_FILE = REPO_ROOT / "data" / "server_data.zip"


def main() -> None:
    parser = argparse.ArgumentParser(description="Bring the recommendations to the server.")
    parser.add_argument("action", choices=["export", "import"])
    action = parser.parse_args().action

    missing = [DATA_FILE, MODEL_FILE] if action == "export" else [ZIP_FILE]
    for file in missing:
        if not file.exists():
            raise SystemExit(f"{file} does not exist.")
    with Session(get_engine()) as session, session.begin():
        if action == "export":
            count = export_data(session, DATA_FILE, MODEL_FILE, ZIP_FILE)
        else:
            count = import_data(session, ZIP_FILE, DATA_FILE, MODEL_FILE)
    print(f"Done: {action} of the recommendations with {count} sampled users.")


if __name__ == "__main__":
    main()
