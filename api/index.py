"""The entry point on Vercel. It starts this file for every address that begins with /api.

The backend is the same as everywhere else. As with Vite and Caddy, only the /api in front of the
address has to go.
"""

import os
import sys
from pathlib import Path
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

# Vercel normally sets this itself, but it can be switched off in the settings of the project.
os.environ.setdefault("VERCEL", "1")

from app.main import app as backend  # noqa: E402


async def app(scope, receive, send):
    if scope["type"] == "http":
        path = scope["path"]
        if path == "/api/index":
            # Vercel can pass on the address of this file instead of the one that was asked for.
            # vercel.json adds the original one as ?address=...
            query = parse_qs(scope["query_string"].decode())
            path = "/api/" + query.get("address", [""])[-1]
        path = path.removeprefix("/api")
        scope = {**scope, "path": path, "raw_path": path.encode()}
    await backend(scope, receive, send)
