# CF Coach

A Codeforces practice coach. Enter a handle to see your strong and weak topics, and (in later
phases) get problem recommendations and a C++ code visualizer.

**Status:** Phase 0 (setup) is done. See [CLAUDE.md](CLAUDE.md) for the full plan.

## What you need

- Python 3.11 or newer
- Node.js 22.12 or newer
- Docker Desktop, running

## First-time setup

Run these from the repo root, in the VS Code terminal. On Windows, use a PowerShell terminal.

**1. Settings file.** Then open `.env` and change the password.

| macOS / Linux | Windows (PowerShell) |
|---|---|
| `cp .env.example .env` | `Copy-Item .env.example .env` |

**2. Database** (same on every system)

```bash
docker compose up -d --wait
```

**3. Backend packages**

macOS / Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
```

Windows (PowerShell):

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
```

If PowerShell refuses to run `Activate.ps1`, run this once in the same terminal and try again:
`Set-ExecutionPolicy -Scope Process RemoteSigned`

**4. Frontend packages** (new terminal, from the repo root)

```bash
cd frontend
npm install
```

## Running it

Start the database from the repo root if it is not running: `docker compose up -d --wait`

**Terminal 1, backend** (from `backend`, with the virtual environment activated)

```bash
uvicorn app.main:app --reload
```

**Terminal 2, frontend** (from `frontend`)

```bash
npm run dev
```

Open http://localhost:5173. It should say "Backend: running" and "Database: connected".
API docs are at http://127.0.0.1:8000/docs.

To stop: Ctrl+C in both terminals, then `docker compose stop` (your data is kept).
`docker compose down -v` also **deletes the database**.

## Tests

From `backend`, with the virtual environment activated:

```bash
pytest
```

From `frontend`, to type-check and build:

```bash
npm run build
```

## Common problems

- **Port 5432 is already in use:** set `POSTGRES_PORT=5433` in `.env`, then run
  `docker compose up -d --wait` again and restart the backend.
- **"password authentication failed":** PostgreSQL uses the password in `.env` only when the
  database is first created. Put the old password back, or delete the database with
  `docker compose down -v` and start again.

## Folders

| Folder | Contents |
|---|---|
| `backend/app/api` | HTTP endpoints |
| `backend/app/services` | Application logic (from Phase 1) |
| `backend/app/models` | Database tables |
| `backend/app/codeforces` | The Codeforces API client (from Phase 1) |
| `backend/alembic` | Database migrations |
| `frontend` | React app |
| `scripts` | Command-line scripts (from Phase 1) |
| `ml` | Models (from Phase 3) |
| `visualizer` | C++ visualizer (from Phase 6) |
| `docs` | Decisions and a simple explanation of each phase |
