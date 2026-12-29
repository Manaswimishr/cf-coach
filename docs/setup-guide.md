# Setup guide for development: from an empty Windows computer to a full data collection

**Only want to run the app?** The [README](../README.md) is shorter: it needs only Git and Docker. This guide is for
changing the code. The backend and the frontend then run directly on your computer and reload by themselves, and
only the database and the runner of the visualizer are in Docker.

Written for Windows 10/11. Do the steps in order. Each has a **Check**: do not go on until it passes.
On macOS or Linux, install the same programs. Three commands differ: `cp` instead of `Copy-Item`,
`python3 -m venv .venv` instead of `py -m venv .venv`, and `source .venv/bin/activate` instead of
`.venv\Scripts\Activate.ps1`.

You need about 10 GB of free disk space and 8 GB of memory.

This guide *collects* the data. After Part D, `python ml/build_recommender.py` prepares the
recommendations from it (one to three minutes). To see them, sign in: [oauth-setup.md](oauth-setup.md).

---

## Part A: Install the programs (once)

Open **PowerShell as administrator**: Start menu, type `PowerShell`, right-click, "Run as
administrator".

### A1. WSL (Docker needs it)

```powershell
wsl --install
```

Restart the computer. If a Linux window opens and asks for a user name, choose any name and password.

**Check:** this prints a version and no error.

```powershell
wsl --version
```

### A2. The five programs

Run these one at a time in PowerShell. Accept any question it asks. If a program is already
installed, winget says so, and that is fine.

```powershell
winget install -e --id Git.Git
```

```powershell
winget install -e --id Python.Python.3.13
```

```powershell
winget install -e --id OpenJS.NodeJS.LTS
```

```powershell
winget install -e --id Microsoft.VisualStudioCode
```

```powershell
winget install -e --id Docker.DockerDesktop
```

If `winget` is not found, install "App Installer" from the Microsoft Store, or download the programs
from git-scm.com, python.org, nodejs.org, code.visualstudio.com and docker.com.

### A3. Allow local scripts

Windows blocks scripts such as `npm` and `Activate.ps1` by default. This allows them for your user:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### A4. Start Docker

**Close all PowerShell windows**, so that new ones can find the new programs. Open **Docker
Desktop** from the Start menu, accept the terms (you can skip signing in), and wait until it says
the engine is running.

**Check:** open a new, normal PowerShell and run each line.

| Command | Must show |
|---|---|
| `git --version` | any version |
| `py --version` | 3.11 or higher |
| `node --version` | v22.12 or higher |
| `npm --version` | any version |
| `docker compose version` | any version |
| `docker run --rm hello-world` | "Hello from Docker!" |

If Docker complains about virtualization, open Task Manager, Performance, CPU. "Virtualization" must
say Enabled. If not, turn it on in your computer's BIOS/UEFI settings.

---

## Part B: Get the project running

### B1. Download the code

```powershell
cd $HOME
```

```powershell
git clone https://github.com/Manaswimishr/cf-coach.git
```

```powershell
cd cf-coach
```

```powershell
code .
```

VS Code opens. Use its terminal from now on: menu Terminal, New Terminal. It starts in the
`cf-coach` folder, called the **repo root** below.

**Check:** `dir` lists `backend`, `frontend` and `docker-compose.yml`.

### B2. Settings and database (from the repo root)

```powershell
Copy-Item .env.example .env
```

Open `.env` in VS Code, replace `change-me` with your own password, and save. Do this **before** the
next command, because the password is fixed when the database is created.

```powershell
docker compose up -d --build --wait db runner
```

The names at the end matter: without them, the whole app starts in Docker, and the port of the page is taken.

**Check:** `docker compose ps` shows `db` and `runner` as `healthy`.

### B3. Backend

```powershell
cd backend
```

```powershell
py -m venv .venv
```

```powershell
.venv\Scripts\Activate.ps1
```

```powershell
python -m pip install -r requirements-dev.txt
```

```powershell
alembic upgrade head
```

**Check 1:** the prompt starts with `(.venv)`. You need this in every new terminal that runs Python;
if it is missing, run the `Activate.ps1` line again from `backend`.

**Check 2:** the tests end with `309 passed`:

```powershell
pytest
```

### B4. Start the website

In the same terminal:

```powershell
uvicorn app.main:app --reload
```

Leave it running. Open a **second** terminal (the + button). From the repo root:

```powershell
cd frontend
```

```powershell
npm install
```

```powershell
npm run dev
```

**Check:** http://localhost:5173 shows "Backend: running · Database: connected" at the bottom. Enter
your Codeforces handle. After about 10 seconds you see your profile.

To stop, press Ctrl+C in both terminals.

---

## Part C: Test the collector (about 5 minutes)

Open a terminal in the repo root and activate Python:

```powershell
backend\.venv\Scripts\Activate.ps1
```

### C1. Collect 5 users

```powershell
python scripts/collect_data.py --limit 5
```

**Check:** five lines from `[1/5]` to `[5/5]`, then `5 done, 0 failed`.

### C2. Run it again

Same command as C1. **Check:** `0 users to collect`. Nothing is fetched twice.

### C3. Stop it in the middle

```powershell
python scripts/collect_data.py --limit 8
```

Press **Ctrl+C** after the first line that starts with `[1/3]`, then run the same command again.
**Check:** it continues with the remaining users only.

### C4. Look at the data

```powershell
docker compose exec db psql -U cfcoach -d cfcoach -c "SELECT fetch_status, count(*) FROM users GROUP BY fetch_status"
```

```powershell
docker compose exec db psql -U cfcoach -d cfcoach -c "SELECT count(*) FROM submissions"
```

**Check:** 8 users are `done`, the rest are `pending`, and there are thousands of submissions.

### C5. Spot-check the twin problems

Open `data\twin_pairs.csv` (contests next to each other) and `data\twin_pairs_wide.csv` (contests up
to 40 apart) in Excel or VS Code. Open both links for a few rows. **Check:** both pages show the same
problem.

Close the files in Excel before collecting again: Excel locks open files, and the collector then
cannot replace them.

---

## Part D: The full run (about 4.5 to 5 hours)

1. Plug in the charger and use a stable internet connection.
2. Turn off sleep: Settings, System, Power, and set sleep to **Never** when plugged in. Do not close
   the lid. If the computer sleeps anyway, nothing is lost; the run continues or can be restarted.
3. Keep Docker Desktop open.
4. In the repo root, with `(.venv)` active:

```powershell
python scripts/collect_data.py
```

You may stop with Ctrl+C and continue on another day with the same command. Try to finish within a
week or two, so that all users' data is from about the same time.

**Check when it ends:** "Whole sample" shows no `pending` users. If some are `failed`:

```powershell
python scripts/collect_data.py --retry-failed
```

A few `not_found` users are normal: they changed their handle after the sample was chosen.

### Back up the result

You do not want to repeat this. Run both from the repo root:

```powershell
docker compose exec db pg_dump -U cfcoach -Fc -f /tmp/cfcoach.dump cfcoach
```

```powershell
docker compose cp db:/tmp/cfcoach.dump cfcoach.dump
```

**Check:** `cfcoach.dump` is in the repo root. Copy it to a USB drive or cloud storage. Git ignores
it, so it cannot be committed by accident.

To restore it later into a new, empty database (**this replaces the tables in the database**):

```powershell
docker compose cp cfcoach.dump db:/tmp/cfcoach.dump
```

```powershell
docker compose exec db pg_restore -U cfcoach -d cfcoach --clean --if-exists /tmp/cfcoach.dump
```

---

## Every day after that

1. Open Docker Desktop, then VS Code in the `cf-coach` folder.
2. `docker compose up -d --build --wait db runner`
3. Activate Python: `backend\.venv\Scripts\Activate.ps1`
4. Start the backend and the frontend as in B4.

To get a new version, stop the backend and the frontend with Ctrl+C. Then, from the repo root with `(.venv)` active:

```powershell
git pull
```

```powershell
python -m pip install -r backend/requirements-dev.txt
```

```powershell
alembic -c backend/alembic.ini upgrade head
```

```powershell
npm install --prefix frontend
```

```powershell
docker compose up -d --build --wait db runner
```

After a change in `visualizer` or `runner`, run the last command again.

## The visualizer without the page

```powershell
python visualizer/try_it.py visualizer/examples/sorting.cpp --input "3  3 1 2"
```

More programs are in `visualizer/examples`. The input is in the comment at the top, if a program needs one.

**Never run `docker compose down -v`.** The `-v` deletes the database and all collected data. To
stop the database safely, use `docker compose stop`.

## If something goes wrong

| Message | Fix |
|---|---|
| "running scripts is disabled on this system" | do step A3, then open a new terminal |
| "The docker command was not found", although Docker is installed | the terminal is older than the installation. Close **all** VS Code windows and terminals, open them again, and check with `docker --version`. If that fails, sign out of Windows and back in |
| `Failed to resolve import "monaco-editor/..."` or "@monaco-editor/react" | from the repo root: `npm install --prefix frontend`, then start the frontend again |
| "The answer of the container is not a recording" after `git pull`, or "The visualizer image is missing" | from the repo root: `docker compose up -d --build --wait db runner` |
| The visualizer says that the runner does not answer | the same command |
| "port is already allocated" (5173), or Vite takes port 5174 | the whole app also runs in Docker. Stop that part: `docker compose stop web backend` |
| "cannot connect to the Docker daemon", "docker_engine" or "Is Docker running?" | open Docker Desktop and wait until it runs |
| "port is already allocated" (5432) | set `POSTGRES_PORT=5433` in `.env`, run the command of B2 again |
| "password authentication failed" | `.env` was changed after the database was created; put the old password back |
| "No module named ..." | `(.venv)` is not active; activate it |
| "relation ... does not exist" | run `alembic upgrade head` in `backend` |
| "Field required ... postgres_user" | the `.env` file is missing; do step B2 |
| "Database connection problem ... Trying again" | the collector repairs this itself; nothing to do |
| "Lost the database" | check that `docker compose ps` says `healthy`, then run the same command again |
| "XGBoost Library (xgboost.dll) could not be loaded" | install the Microsoft Visual C++ Redistributable (x64) from Microsoft's website, then open a new terminal |
| "No module named ..." although you installed it | `pip` belongs to another Python. Use `python -m pip install -r backend/requirements-dev.txt`, which always installs for the `python` you run |
| "Recommendations are not prepared yet" on the page | run `python ml/build_recommender.py` from the repo root |
| "Stopped after several failures in a row" | Codeforces or your internet is down; wait, then use `--retry-failed` |
| "PermissionError ... twin_pairs" | the file is open in Excel; close it and run `python scripts/link_twins.py` |
| "Call limit exceeded" sometimes | normal, it retries by itself; if constant, check that no second copy is running |
