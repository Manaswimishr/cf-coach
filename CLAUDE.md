# CF Coach

A Codeforces practice coach, built by a 3rd year BTech CSE student who must be able to
explain every part in depth in an interview. **Prefer simple, readable code over clever code.**

## Current progress

- [x] Phase 0: Setup
- [x] Phase 1: Data collection (code done; the full run happens on the user's machine)
- [x] Phase 2: Profile page
- [x] Phase 2.5: Dashboard
- [x] Phase 3: Baseline recommender (code done; validation results come from the user's machine)
- [x] Phase 4: Models (final test done once: similar users 24.2% vs popular in range 13.5%)
- [x] Phase 5: Recommendations in the app
- [x] Phase 5.5: User accounts (real Google and GitHub sign-in is checked on the user's machine)
- [x] Phase 6: Visualizer core
- [x] Phase 7: Visualizer advanced (recursion, linked lists and trees, graphs)
- [x] Phase 8: Ship (code done; the server, domain and keys are the user's part: `docs/deployment.md`)

## Final product

1. User enters only a Codeforces handle.
2. App shows focus areas and strengths, rating history and progress.
3. A model predicts the probability that the user solves a given unsolved problem.
4. App recommends problems using similar users' histories plus that probability, with
   difficulty rising as the user improves.
5. App reminds the user to revisit problems that took several attempts.
6. A visualizer replays C++ code line by line (variables, arrays, vectors, then recursion,
   then trees and graphs).

## Phases

0. Setup
1. Data collection
2. Profile page
2.5. Dashboard: remembered handle, activity heatmap, difficulty and verdict breakdown, own design
3. Baseline recommender (rating + focus areas), time-based train/test split, hit rate@10
4. Models: logistic regression, then XGBoost; cosine-similarity similar users; compare AUC
   and hit rate@10
5. Recommendations in the app, adaptive difficulty, revisit reminders
5.5. User accounts: Google or GitHub sign-in, saved recommendations and revisit history, handle
   ownership verification, private data only for the verified owner. Required before deployment
6. Visualizer core: Monaco editor, GDB Python API inside Docker, variables, arrays, vectors
7. Visualizer advanced: recursion call stack, trees, graphs
8. Ship: security hardening, public visualizer, tests, deployment, README

## Stack (do not substitute without asking)

- Frontend: React + Vite + TypeScript, Recharts
- Backend: Python 3.11+, FastAPI, Pydantic
- Database: PostgreSQL, SQLAlchemy 2, Alembic migrations
- Data work (later): pandas, NumPy, scikit-learn, XGBoost
- Tests: pytest
- No Redis, microservices, Kubernetes, Celery or deep learning.

Layout: `/frontend`, `/backend` (`app/api`, `app/services`, `app/models`, `app/codeforces`),
`/scripts`, `/ml` (evaluation and `build_recommender.py`), `/visualizer` (what runs in the container for C++ code),
`/runner` (starts these containers), `/deploy` (server scripts), `/docs`.

## Data source rules

- Only the official API at https://codeforces.com/api/ (docs: https://codeforces.com/apiHelp).
  No HTML scraping.
- At most 1 request every 2 seconds, enforced in one shared client used by both the backend
  and the scripts. It must hold when requests arrive concurrently. Do not run the collector
  and the backend against the API at the same time unless they share this limit; document this.
- Handle status "FAILED", "Call limit exceeded", timeouts and server errors with retries and
  backoff. A handle that does not exist must not be retried.
- Check the current API docs for field names before writing models. The docs pages block
  automated clients (Cloudflare 403), so check real API responses instead and ask the user to
  compare with the docs page.
- Never commit collected data. Dumps and `.env` are in `.gitignore`.

## Phase 0: setup

Repo structure, docker-compose for PostgreSQL, `.env.example`, Alembic, FastAPI `/health` that
checks the database, a React page that shows the result, README with exact run commands (the
user uses VS Code; say where a command differs on Windows), this file.
Done when: frontend shows a healthy backend and database.

## Phase 1: data collection

Methods: `user.ratedList` (activeOnly=true), `user.status`, `user.rating`, `problemset.problems`.

Sampling: 500 users from each rating band: <1000, 1000-1199, 1200-1399, 1400-1599, 1600-1799,
1800-1899, 1900-2099, 2100-2299, 2300-2599, 2600+. If a band has fewer, take all. Fixed random
seed.

Tables (improve if needed and tell the user why):

- users: handle, rating, max_rating, band, fetch_status, fetched_at, last_error
- problems: contest_id, index, name, rating, tags, solved_count
- submissions: id (Codeforces id), user, problem, created_at, verdict, language,
  participant_type, passed_test_count, time_ms, memory_bytes, rating_at_submission
- rating_changes: user, contest_id, updated_at, old_rating, new_rating

Rules:

- rating_at_submission = new_rating of the latest rating change at or before the submission
  time; NULL if none. Never use the user's current rating for this. This prevents data leakage
  in training.
- Exclude team submissions (author has a teamId or more than one member).
- Handle problems with missing rating, contestId or tags, and submissions to problems not in
  problemset.problems (gym etc.): decide, and document it.
- Resumable: each user is saved in one transaction and marked done; rerunning skips done users
  and causes no duplicates.
- CLI flags: `--limit` for a small test run, `--retry-failed`. Show progress, failures and
  estimated time remaining.
- The full run happens on the USER'S machine. In a Claude session, test only with `--limit 5`.

Done when: a test run fills all four tables, rerunning changes nothing, and killing it midway
then restarting works.

Agreed with the user before Phase 1:

- The sample is about 3,800 users, not 5,000, because the higher bands are small (measured
  2026-12-28). That is about 7,650 requests, at least 4.3 hours.
- Rate limiter: one PostgreSQL row holds the next allowed request time. Lock the row, reserve a
  slot, **commit to release the lock, and only then sleep**. All processes using the same
  database share the limit.
- Save the chosen handles once, so a restart uses the same sample.
- `users.source` (`sampled` / `on_demand`) keeps looked-up users out of training.
- `problems.in_problemset` marks problems missing from problemset.problems.
- `problems.canonical_problem_id` links twins: one unlisted and one listed problem with the same
  name. Two listed problems are never twins (515B and 516E share a name but differ). Two rules:
  adjacent (contest ids 1 apart, ratings not in conflict) and, if no adjacent match, wide (up to 40
  apart, both ratings known and equal). If two originals match, link nothing.
  **Log every matched pair**: `data/twin_pairs.csv` and `data/twin_pairs_wide.csv`.
  `python scripts/link_twins.py` applies the rules to stored data without any download.
- Missing rating stays NULL, missing tags become an empty list, unlisted problems are kept but
  flagged, submissions without a contestId are skipped and counted.
- Insert many rows only with `insert_rows` (`app/services/bulk.py`), never with
  `session.execute(statement, rows)`. During the full run on Windows, that broke the connection to
  PostgreSQL in Docker Desktop. The collector also retries a save when the connection breaks.
- Known caveat: Codeforces displays artificially low ratings during a new account's first
  contests, so rating_at_submission understates skill there. Consider this in Phase 4.

## Phase 2: profile page

Backend:

- GET `/users/{handle}/summary`, `/topics`, `/rating-history`.
- If the handle is not stored or is older than 24 hours, fetch it from the API, store it, then
  answer. Flag such users so they are not mixed into the sampled training set.
- Clear errors for unknown handle, API unavailable and user with no submissions.

Topic strength, per tag: unique problems attempted, unique solved, solve rate, average solved
problem rating, average attempts before first accepted. Compilation errors do not count as
attempts. Mark a tag "not enough data" under 5 attempted problems. Count canonical problems.

Topic score:

    expected = 1 / (1 + 10^((problem_rating - user_rating) / 400))
    diff     = (1 if solved else 0) - expected
    score    = sum over tag of (diff - user's average diff) / (n + 5)

- n = rated problems attempted in the tag. user_rating = rating at the first attempt, or the
  current rating if there was none.
- "Focus areas" (never call them "weak"): the 3 lowest topics with a score below 0, fewer if fewer are
  below 0. "Strengths": up to 3 highest topics above 0. No fixed cutoff.
- **Never in Phase 4 training features.** The current-rating fallback leaks future information. Say so
  in the code too. The baseline recommender may use the score, with the rating at the cutoff.

Decided while building Phase 2:

- SKIPPED and not yet judged submissions are not attempts either. A label also needs 5 *rated*
  problems. Tags starting with `*` are not topics.
- `problems.updated_at` drives a daily refresh of the problem list during profile lookups.
- A renamed user is recognised by their submission ids.
- Looking up a sampled user keeps them `sampled` but refreshes their data. Phase 3 must use one
  fixed cutoff date for all users, so that this does not matter.
- The old cutoff of 0.10 was dropped in Phase 3: on the full sample, 57% of users had no weak topic.

Frontend: handle search, summary cards, rating history line chart, topic chart and table,
loading and error states. Clean and simple, usable on mobile.
Done when: entering the user's handle shows numbers that match their Codeforces profile.

## Phase 2.5: dashboard

- The last handle is remembered in this browser only (localStorage), with a "Forget" button. Only
  handles that loaded successfully are remembered.
- GET `/users/{handle}/activity?timezone=Asia/Kolkata`: submissions per day for the last 12 months,
  current and longest streak. Days are the VIEWER'S local dates. A streak day is a day with at least
  one stored submission of any verdict. A streak is still alive if it reached yesterday.
- GET `/users/{handle}/breakdown`: solved problems by rating (unique canonical problems; unrated
  counted separately) and all submissions by verdict.
- Time zones use Python's `zoneinfo` with the `tzdata` package, never PostgreSQL: Chrome sends old
  names such as `Asia/Calcutta`, which the database image does not know.
- Own design, not a copy of Codeforces. Must work on mobile.
- No schema change.

## Phase 3: baseline recommender

- Periods (`ml/periods.py`): history to 2 Nov 2026, validation to 30 Nov, test to 28 Dec, midnight UTC.
- **The test period is only for the final comparison at the end of Phase 4.** Only
  `ml/final_test.py --final-test` reads it. Never ask the user to run that before they approve.
- Ratings, focus areas, popularity and candidates use only data from before the cutoff. Only sampled
  users. Never use `problems.solved_count`.
- Hit rate@10: a hit is a user who attempts at least one of 10 recommended problems in the period.
  Compared with random in range, most popular and popular in range.
- Every method gets the same rating-range options on validation: -100 to +200, 0 to +200, 0 to +300.
- Known limit: users were sampled by their December 2026 rating and activity, after the cutoffs.
- The full data exists only on the user's machine. Give scripts that print short summaries without
  handles; never ask to commit or upload the database.
- Not in the app yet: that is Phase 5.
- Validation result: popular in range 12.2% ± 1.6 is the method to beat. The baseline got 10.7%, so
  focus areas must not be forced to the top of a list.

## Phase 4: models

- **Solve model** (AUC): if a user tries this problem, will they solve it within 7 days? Logistic
  regression, then XGBoost, compared with the rating difference alone.
- **Attempt model** (hit rate@10): will the user try it in the next 4 weeks? A logistic regression that
  orders the best candidates of popular in range, recent popularity (30, 60 or 90 days) and similar
  users (cosine). It learns from the 4 weeks before the measured period.
- Report AUC and hit rate@10 separately. Report an ablation of the attempt model on validation, removing
  one input group at a time.
- Rows look like recommendations: rated user, listed and rated problem, first seen 14 days earlier.
- Features use only what happened before each try. Never use the topic score as a feature.
- Fixed random seeds. Do not change the method without asking the user.
- After validation: propose the final method and stop. The user approves, then the test period is run
  once. `ml/train.py` cannot read the test period.
- Final method: similar users (50 users, last 90 days, -100 to +200), frozen in `ml/final_test.py`.
  **The final test has been seen: never change the Phase 4 method or results.**
- For Phase 5 (decided by the user): do not filter by solve probability, it may be shown as a label.
  Focus areas are explanations only and do not change the order.
- The user's laptop: Windows, 4 logical processors, 7.8 GB RAM, Docker limited to 1.9 GB.

## Phase 5: recommendations in the app

- `python ml/build_recommender.py` writes `data/recommender.npz` and `data/solve_model.json` from
  sampled users only. Run it again after collecting new data.
- `/ml` imports from the backend, never the other way round. Shared code: `history.py`,
  `solve_features.py`, `similar_users.py` in `app/services`. A change there changes the frozen method: the
  `ml/final_test.py` rehearsal must stay the same.
- "For you" is the frozen method. "Focus areas" (-100 to +200) and "Stretch" (+100 to +300) use its scores and
  leave out problems already shown. **Only "For you" has been evaluated.**
- Fewer than 10 tried problems: popular in range. Unrated: popular problems rated 800-1000. An empty
  list always has a message saying why.
- Solve-chance labels are shown and never filter or reorder: Very likely (85%+), Likely (70-85%), Uncertain
  (below 70%, merged by the user's decision). Never change thresholds without asking.
- Revisit list: never solved, or 3 or more failed attempts. Due after 3, 7 and 21 days. An accepted
  submission at least a day after the last attempt or review counts as "Done"; only a failed attempt
  restarts. One solve never counts twice.

## Phase 5.5: user accounts

- Sign in with Google or GitHub. No passwords of our own.
- Save recommendations and revisit history for each account.
- Verify that an account really owns its Codeforces handle, using only official Codeforces services: its
  OpenID Connect or its API.
- The `users` table means *Codeforces users*. Accounts need their own table that links to it.
- **Private data.** Focus areas, strengths, recommendations, revisit history and visualizer code are
  visible only to the logged-in, verified owner of the handle.
- Everyone else, signed in or not, sees only rating, rating history and solved counts. The app must
  stay usable without signing in for these public parts.
- **The backend must enforce this, not just the UI:** the API must refuse to send private data to
  anyone else. Test this for every private endpoint.

Decided and built:

- Public: `/summary`, `/rating-history`, `/breakdown` (solved by rating). Everything else about a user is
  private, including activity, streaks, verdicts and submission counts (`/details`).
- All access rules are in `app/api/access.py`. A new private endpoint goes on a router with `require_owner`.
  `tests/test_access.py` checks every endpoint of the app: a new one must refuse strangers, or be added to the
  public list on purpose. `POST /visualizer` is public since Phase 8, by the user's decision.
- Proof: "Verify with Codeforces" (OpenID Connect, ID token checked with PyJWT, algorithm fixed to HS256). It is
  not a way to sign in, and the handle must be the one on the page. Fallback, always available: a compilation
  error on a random problem within 10 minutes. Compare submission ids, never times.
- One active owner per handle, one active handle per account, the newest proof wins. Old claims stay
  inactive with their history.
- A signed-in user can add the other provider. **Never merge accounts, never by email.** No email is requested.
- Keys are in `.env`, with steps in `docs/oauth-setup.md`. Never ask the user to paste them in chat.
- A visible line above the list says that solve chances assume a submission and are probably too optimistic.
- No demo profile (decided by the user). Visitors see a note with sign-in buttons instead (`PrivatePart.tsx`).

## Phase 6: visualizer core

- Steps: 1. container image and GDB script, 2. backend endpoint and limits, 3. editor and step controls,
  4. array and vector drawings, docs.
- A run is recorded completely, then replayed by the page. `visualizer/tracer.py` runs inside GDB,
  `visualizer/runner.py` is the first program in the container, `runner/sandbox.py` starts it.
- **All limits that protect the computer are in `runner/sandbox.py`**, outside the container. The answer of the
  container is untrusted: it is checked with `app/services/recording.py` before use.
- Limits: compile 10 s, tracing 10 s, whole run 25 s, 512 MB, 1 CPU, 64 processes, no network, 1,000 steps,
  2 MB trace, 64 KB each for code, input and output, 100 items per array (21 x 20 for grids), 1 run at a time.
- `POST /visualizer` with `{code, input}`, for everybody. Code is never stored or logged. 413 too large, 429 busy or
  too many runs, 503 runner problem or switched off.
- Frontend: `monaco-editor` and `@monaco-editor/react`, served by our app and not from a CDN.
- The page is `#visualizer` (`Visualizer.tsx`, `CodeEditor.tsx`, `Replay.tsx`, `recording.ts`). File names in
  `frontend/src` must differ by more than upper and lower case, because of Windows.
- Drawings: `shapes.ts` decides, `ArrayDrawing.tsx` draws, with HTML and CSS only. An arrow needs `a[i]` in the
  code (plus the two ends of a binary search). Tests of these rules: `npm test` in `frontend`.
- After a change in `visualizer`, build the image again. Its tests: `python -m pytest visualizer/tests`.

## Phase 7: visualizer advanced

- Steps: 1. recursion, 2. linked lists and trees, 3. graphs, 4. tests, docs. Only our own SVG with simple layouts, no graph package.
- Step 1, built: `Recording.calls` has every call with its caller, arguments and result. A step stores only the number of
  its call. The variables of an older call come from its last step, and its card says "may be out of date".
- Results only for numbers, bool, characters and enums. More than 60 calls: only the call stack, no tree.
- Step 2, built: `visualizer/nodes.py` follows pointers (`#3` = node 3), at most 50 nodes. A step stores only new and changed
  nodes. `nodes.ts` decides, `NodeDrawing.tsx` draws: lists as rows, everything else as a tree with dashed extra lines.
  Both files must keep the same limit and the same order (running call first, then from `main` on, level by level).
- Step 3, built: `graph.ts` decides, `GraphDrawing.tsx` draws, the recording has no new fields.
  Adjacency lists, with weights for pairs. `adj[u]` marks node u, arrays with the same index (`visited[u]`, `dist[u]`) are
  shown next to the nodes. Guess grid or graph from the name, plus a Grid / Graph button. At most 20
  nodes. Nodes do not move during the replay. Decided by the user:
  1. Global declarations such as `vector<int> adj[200005]` and `visited[]` must work, showing only the nodes that are
     really used.
  2. In graphs that count from 1, node 0 is not drawn if it has no edges.
  3. Arrows for edges in one direction, plain lines if both directions exist.
- Step 4, built: in functions of a class, its fields are variables. `frontend/tests/real` has one real recording, which both
  the visualizer tests and `npm test` use. After a wanted change of the recorder: `python visualizer/tests/test_visualizer.py`.

## Phase 8: ship

- **The public backend has no access to Docker.** It asks `runner/server.py` (standard library only, no secrets), which
  only the backend can reach. Never give the socket to another container.
- On a server the containers run in gVisor (`SANDBOX_RUNTIME=runsc`). Without gVisor nothing runs there. Rootless Docker
  works with GDB, but not together with gVisor in our test.
- `VISUALIZER_ENABLED` is the switch. A new server starts with `false`, until `deploy/check_sandbox.sh` says OK.
- `app/api/limits.py`: per hour 60 runs for each address and each account, 20 lookups that ask Codeforces for each address,
  30 proofs for each account. In memory, so the backend must stay **one process**. Never store or log addresses.
- `docker compose up -d --build --wait` starts the whole app. `... db runner` is for development.
  `docker-compose.server.yml` has only the differences of a server.
- `scripts/transfer_data.py` brings recommendations to a server by handle and by contest and index, **never by database id**.
- `scripts/collect_data.py --refresh` collects the same users again. Then run `build_recommender.py`.
- `scripts/clean_up.py` deletes looked-up users after 30 days, never sampled users or handles with an owner.
- The Content Security Policy is in `frontend/Caddyfile`. Vite does not use it, so test new packages with Docker too.
- The privacy page (`Privacy.tsx`) must stay true. Check it when something new is stored.
- The pictures in `docs/images` show invented example data. Never use a real handle there.

## How to work

- Commits and PRs never contain Co-Authored-By, "Generated with", session lines or any other attribution to an
  assistant.
- Commit with the user's git name and email. Ask the user if they are unknown.
- Write tests for new rules, using saved sample responses, not live calls. All tests must pass before a push
  (`.github/workflows/tests.yml` runs them too).
- Keep `docs/DECISIONS.md`: for each choice, what, why, and why not the main alternative. There are no notes per
  phase in the repository, by the user's decision.
- If something here is wrong or cannot work, say so instead of working around it silently.

The README has the way to run the app (Docker). `docs/setup-guide.md` is for development on Windows, from an empty computer.
Keep the Windows (PowerShell) commands in both accurate.
