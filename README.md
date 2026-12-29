# CF Coach

A Codeforces practice coach. Enter a handle to see your focus areas and strengths, and get problem
recommendations. A visualizer replays C++ code line by line.

**Status:** Phases 0 to 6 are done: setup, data collection, profile page, dashboard, models,
recommendations, user accounts and the visualizer core. See [CLAUDE.md](CLAUDE.md) for the full plan.

**New computer with nothing installed?** Follow [docs/setup-guide.md](docs/setup-guide.md) instead
of this page. It goes step by step, with a check after each step.

## What you need

- Python 3.11 or newer
- Node.js 22.12 or newer
- Docker Desktop, running
- About 10 GB of free disk space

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
python -m pip install -r requirements-dev.txt
alembic upgrade head
```

Windows (PowerShell):

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
alembic upgrade head
```

If PowerShell says that running scripts is disabled (for `Activate.ps1` or `npm`), run this once
and try again: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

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

Open http://localhost:5173 and enter a Codeforces handle. The first lookup of a user takes about 10
seconds. The line at the bottom should say "Backend: running" and "Database: connected".
API docs are at http://127.0.0.1:8000/docs.

To stop: Ctrl+C in both terminals, then `docker compose stop` (your data is kept).
`docker compose down -v` also **deletes the database**.

## Collecting data

Run from the repo root, with the virtual environment activated and the database running. After
pulling new code, first run `alembic upgrade head` in `backend`.

Test run, about 30 seconds:

```bash
python scripts/collect_data.py --limit 5
```

Full run, about 4.5 to 5 hours. Stop with Ctrl+C at any time; the same command continues:

```bash
python scripts/collect_data.py
```

Try failed users again:

```bash
python scripts/collect_data.py --retry-failed
```

Link copies of the same problem again, using only stored data (no download, safe at any time):

```bash
python scripts/link_twins.py
```

These commands are the same on Windows. The collector and the backend share one request limit
through the database, so both may run at the same time **only if they use the same database**.
Never run a second copy of the project with its own database at the same time. That also applies to
a second computer on the same internet connection.

## Sign-in with Google and GitHub, and Verify with Codeforces

Recommendations, focus areas and activity are visible only to the verified owner of a handle. To sign in,
you need your own keys in `.env`: follow [docs/oauth-setup.md](docs/oauth-setup.md). Without them, the public
part of the app still works.

## Preparing the recommendations

Needs collected data. Run it once from the repo root, with the virtual environment activated, and again
after collecting new data. The same on Windows. It takes one to three minutes and writes two files to
`data/`. A running backend uses the new files without a restart:

```bash
python ml/build_recommender.py
```

Without it, everything else works, and the recommendation card shows this command. With only a few
collected users it works too, but the recommendations are poor.

## Evaluating the recommender and the models

Needs the full data. Run from the repo root, with the virtual environment activated and the database
running. It takes a few minutes, uses no network and changes nothing. The same on Windows:

```bash
python ml/evaluate.py
python ml/train.py
```

See [ml/README.md](ml/README.md) before using any option.

## Updating to a new version

From the repo root, with the virtual environment activated. The same on Windows, and safe while the
collector is running in another terminal:

```bash
git pull
python -m pip install -r backend/requirements-dev.txt
alembic -c backend/alembic.ini upgrade head
npm install --prefix frontend
```

## Visualizer

Replays a C++ program line by line. Docker must be running. From the repo root, the same on Windows: build
the image once, and again after a change in `visualizer`:

```bash
docker build -t cf-coach-visualizer visualizer
```

Then start the backend and the frontend, sign in with a verified handle and open **Visualizer** at the top of
the page (http://localhost:5173/#visualizer).

Programs to try are in `visualizer/examples`: `sorting.cpp`, `binary_search.cpp`, `paths.cpp` (a grid), `fibonacci.cpp`
and `merge_sort.cpp` (recursion), `linked_list.cpp` and `search_tree.cpp` (pointers), `graph_dfs.cpp` and
`dijkstra.cpp` (graphs). Copy one into the editor. The input is in the comment at the top, if it needs one.

Without the page, in a terminal with the virtual environment activated:

```bash
python visualizer/try_it.py visualizer/examples/sorting.cpp --input "3  3 1 2"
```

How it works: [docs/phase-6.md](docs/phase-6.md) and [docs/phase-7.md](docs/phase-7.md).

## Tests

The database must be running. Tests use their own database, `<POSTGRES_DB>_test`, and never touch
your collected data. From `backend`, with the virtual environment activated:

```bash
pytest
```

The frontend has tests for the rules behind the drawings. They need Node.js 22.18 or newer. From the repo root:

```bash
npm test --prefix frontend
```

The visualizer has its own tests. They need its Docker image (see below), but no database. They run real
C++ programs and take about two minutes. From the repo root:

```bash
python -m pytest visualizer/tests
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
| `backend/app/services` | Application logic: collecting, profile, recommendations, revisit list |
| `backend/app/models` | Database tables |
| `backend/app/codeforces` | The Codeforces API client and rate limiter |
| `backend/alembic` | Database migrations |
| `frontend` | React app |
| `visualizer` | Container that runs and records C++ code |
| `scripts` | Command-line scripts |
| `data` | Generated files, such as the twin list (never committed) |
| `ml` | Evaluation scripts and the script that prepares the recommendations |
| `visualizer` | C++ visualizer (from Phase 6) |
| `docs` | Decisions and a simple explanation of each phase |
