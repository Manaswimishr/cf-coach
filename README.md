# CF Coach

A practice coach for [Codeforces](https://codeforces.com). It recommends problems from the histories of
similar users, reminds you to try hard problems again, and replays C++ code line by line.

**Live app:** _coming soon_ <!-- Replace by the link of your deployment -->

| Recommendations and revisit list | Visualizer: Dijkstra, one line at a time |
|---|---|
| ![Recommended problems with the reason for each, and a revisit list](docs/images/recommendations.png) | ![C++ editor, a drawn graph with distances, and the variables](docs/images/visualizer.png) |

<details><summary>What visitors see of a profile</summary>

![Rating, rating history and solved problems by difficulty, with a note about signing in](docs/images/profile.png)

</details>

<sub>The profile in the pictures is invented example data. The problems are real.</sub>

## What it does

- **Profile** for any handle: rating history and solved problems by difficulty.
- **Recommendations:** what the 50 most similar users tried recently, in a range around your rating. The range moves
  up as you improve. Each problem shows its reason and an estimated solve chance.
- **Focus areas and strengths:** topics in which you do worse or better than your rating predicts.
- **Revisit list:** problems that were hard for you, again after 3, 7 and 21 days.
- **Visualizer:** variables, arrays, recursion, linked lists, trees and graphs. It needs Docker, so it is not part of
  the live app. [Run it on your computer](#run-it-on-your-computer).

Recommendations, focus areas, activity and the revisit list are private: only the signed-in, verified owner of a
handle sees them. The backend enforces this, not only the page.

## Run it on your computer

You need [Git](https://git-scm.com) and [Docker Desktop](https://www.docker.com/products/docker-desktop/) (on Linux:
Docker with the Compose plugin), running, and about 10 GB of free disk space. Nothing else.

**1. Get the code**

```bash
git clone https://github.com/Manaswimishr/cf-coach.git
```

```bash
cd cf-coach
```

**2. Create the settings file**

macOS / Linux:

```bash
cp .env.example .env
```

Windows (PowerShell):

```powershell
Copy-Item .env.example .env
```

Open `.env` and replace `change-me` by a password of letters and digits. Do it now: the database keeps the password
of its first start.

**3. Start it.** The first time takes some minutes.

```bash
docker compose up -d --build --wait
```

**4. Open http://localhost:5173** and enter a Codeforces handle, or open **Visualizer**. The first lookup of a handle
takes about 10 seconds.

To stop it, run `docker compose stop`. Your data is kept. `docker compose down -v` also **deletes the database**.
To update: `git pull`, then the command of step 3 again.

### What works without more setup

| Part | Needs |
|---|---|
| Public profile, visualizer | nothing |
| Focus areas, activity, revisit list | sign-in keys (next section) |
| Recommendations | sign-in keys and collected data |

### Sign-in with Google, GitHub and Codeforces

Create your own free OAuth apps and put their keys into `.env`. Google or GitHub is enough.

| Provider | Where | Redirect URI |
|---|---|---|
| GitHub | https://github.com/settings/developers | `http://localhost:5173/api/auth/github/callback` |
| Google | https://console.cloud.google.com/auth/clients | `http://localhost:5173/api/auth/google/callback` |
| Codeforces, to verify a handle | https://codeforces.com/settings/api | `http://localhost:5173/api/auth/codeforces/callback` |

Then run `docker compose up -d --wait`.

### Collect data for the recommendations

This repository contains no collected data. The collector asks the official Codeforces API, at most once
every 2 seconds. A small test, about 30 seconds:

```bash
docker compose run --rm tools python scripts/collect_data.py --limit 5
```

The full sample, about 3,800 users, takes about 5 hours. Ctrl+C stops it, and the same command continues:

```bash
docker compose run --rm tools python scripts/collect_data.py
```

Then prepare the recommendations. It takes one to three minutes:

```bash
docker compose run --rm tools python ml/build_recommender.py
```

With 5 users it works too, but the recommendations are poor. Later, `collect_data.py --refresh` collects the same users
again. Run `build_recommender.py` after it.

Do not run a second copy of the project with its own database at the same time: the request limit is shared through
the database.

### If something goes wrong

| Problem | Fix |
|---|---|
| "port is already allocated" for 5432 | set `POSTGRES_PORT=5433` in `.env`, start again |
| "port is already allocated" for 5173 or 8001 | another copy of the app is running. Stop it |
| "password authentication failed" | the password in `.env` was changed after the first start. Put the old one back |
| "Cannot connect to the Docker daemon", "docker_engine" | open Docker Desktop and wait until it runs |
| Something else | `docker compose logs backend runner web` |

## How it works

```mermaid
flowchart LR
  visitor([Browser]) -->|HTTPS| web[Caddy<br/>page and security headers]
  web -->|/api| backend[FastAPI backend<br/>no access to Docker]
  backend --> db[(PostgreSQL)]
  backend -->|1 request per 2 s| cf[Codeforces API]
  backend -->|C++ code| runner[Runner<br/>1 program at a time]
  runner --> box[Locked container<br/>g++, GDB, no network<br/>on the server: gVisor]
  collector[Collector] --> cf
  collector --> db
  db --> ml[ml/build_recommender.py] -->|two files| backend
```

The live app is smaller. The page and the same backend run on Vercel, and the database at Neon, both on free plans. The
two files are in the database, and there is no runner.

- **Stack:** React, TypeScript, Vite, Recharts, Monaco · Python, FastAPI, SQLAlchemy, Alembic · PostgreSQL ·
  NumPy, SciPy, scikit-learn, XGBoost · Docker, GDB, gVisor, Caddy · Vercel, Neon.
- **The visualizer** compiles the code, runs it under GDB in a container and records all variables at each line. The page
  replays the recording. Code is never stored or logged.

## Results

Measured on 2,003 users with a strict split by time: methods were chosen on data until 30 November 2026, and the
4 weeks after that were used **once**, at the end. Hit rate@10 is the share of users who tried at least one of 10
recommended problems in the next 4 weeks.

| Method | Hit rate@10, final test |
|---|---|
| Popular problems in the user's rating range | 13.5% ± 1.5 |
| Popular in the last 30 days | 20.9% ± 1.8 |
| **Similar users (used in the app)** | **24.2% ± 1.9** |
| Logistic regression over all signals | 24.8% ± 1.9 |

The last row is a tie, so the app uses the simpler method. The model for the solve chance (XGBoost) has an
AUC of 0.803 ± 0.029, against 0.645 ± 0.026 for the rating difference alone.

What these numbers do not say:

- A hit means that the user *tried* the problem without seeing our list. Nobody has measured yet whether the
  recommendations make people better.
- Only the "For you" list was measured, not "Focus areas" and "Stretch".
- Users were sampled by their rating and activity after the measured periods, which can make results look a bit better.
- The solve chance learns from problems that people chose to try. They solve about 96% of them, so it is probably too
  optimistic, and the page says so.

## Development

To change the code, run the backend and the frontend directly, with automatic reload. You need Python 3.11 or newer and
Node.js 22.18 or newer. From the repo root, with an activated virtual environment:

```bash
python -m pip install -r backend/requirements-dev.txt
```

```bash
npm install --prefix frontend
```

```bash
docker compose up -d --build --wait db runner
```

```bash
alembic -c backend/alembic.ini upgrade head
```

```bash
uvicorn app.main:app --reload --app-dir backend
```

In a second terminal, and then open http://localhost:5173:

```bash
npm run dev --prefix frontend
```

| Tests | Command | Need |
|---|---|---|
| Backend | `python -m pytest backend` | the database |
| Drawings | `npm test --prefix frontend` | Node.js 22.18 or newer |
| Visualizer | `python -m pytest visualizer/tests` | the visualizer image, about 3 minutes |

GitHub Actions runs all of them, and starts the whole app from a fresh copy, on every push.

How to evaluate the models: [ml/README.md](ml/README.md).

| Folder | Contents |
|---|---|
| `backend` | FastAPI app: `api`, `services`, `models`, `codeforces` (client and rate limiter), migrations, tests |
| `frontend` | React page and the web server configuration |
| `runner` | The small program that starts the containers for C++ code, and all their limits |
| `visualizer` | What runs inside such a container, and example programs |
| `ml` | Evaluation, and the script that prepares the recommendations |
| `api` | The entry point for Vercel. Its settings are in `vercel.json` |
| `scripts` | Collect data, bring the results online, clean up |
| `deploy` | Server setup, updates, backups |

## License

[MIT](LICENSE). Not connected with Codeforces.
