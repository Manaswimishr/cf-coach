# Decisions

For each choice: what, why, and why not the main alternative.

## Phase 0

### PostgreSQL runs in Docker; the backend and frontend run directly
- **Why:** the database version is the same on every machine and needs no manual install. Python
  and Node run directly so that auto-reload and the VS Code debugger work without extra setup.
- **Why not everything in Docker:** slower to rebuild and harder to debug while developing.

### Normal (sync) SQLAlchemy and endpoints, not async
- **Why:** easier to read and debug, and the collector script can use the same code. FastAPI runs
  normal `def` endpoints in a thread pool, so one slow request does not block the others.
- **Why not async:** it helps with thousands of simultaneous connections, which we do not have.

### psycopg 3 as the PostgreSQL driver
- **Why:** it is the current version, and it installs without a compiler, including on Windows.
- **Why not psycopg2:** it still works but gets maintenance only; new features go to version 3.

### One root `.env`, with separate values instead of one database URL
- **Why:** Docker Compose and the backend read the same file, so the password is written once.
  `URL.create` escapes special characters in the password.
- **Why not `DATABASE_URL`:** the user, password and database name would be written twice and
  could disagree.

### `/health` runs a real query and returns 503 on failure
- **Why:** "the process is running" is not enough; the app is useless without its database. A 503
  status lets deployment tools detect the problem without reading the body.
- **Why not always 200 with a message:** monitoring tools check the status code first.

### Vite proxies `/api` to the backend
- **Why:** the browser sees one origin, so the backend needs no CORS settings. The prefix also
  keeps API paths separate from future page paths such as `/users/...`.
- **Why not CORS:** one more setting to get right and to lock down later. In deployment
  (Phase 8) the web server must do the same forwarding.

### Alembic is set up without a first migration
- **Why:** there are no tables yet. The first migration comes with the Phase 1 tables.
- **Why not `Base.metadata.create_all()`:** it creates missing tables but never changes existing
  ones, and keeps no history.

### Python packages are pinned to exact versions; plain `uvicorn`
- **Why:** the same versions install everywhere. npm does the same through `package-lock.json`.
- **Why not `uvicorn[standard]`:** its extras are for speed and nicer reloading. We do not need
  them, and one of them does not support Windows.

## Phase 1

### The rate limit lives in a PostgreSQL row
- **What:** lock the row, take the next free time slot, commit, then sleep until the slot.
- **Why:** it works across threads and processes, so the backend and the collector can run together.
  Committing before sleeping means the lock is held for milliseconds, not seconds.
- **Why not `threading.Lock`:** it only works inside one process. **Why not Redis:** another service
  to run, and the database already does the job.
- **Limit:** it only covers processes that use the same database.

### 2.1 seconds between requests, not exactly 2
- **Why:** a program can wake from sleep a little late, which would bring it closer to the next
  request. The extra 0.1 s covers that and adds only about 13 minutes to the full run.

### Retry everything except "handle not found"
- **What:** up to 5 attempts, waiting 5, 10, 20 and 40 seconds. Each retry also obeys the limit.
- **Why:** outages and "Call limit exceeded" go away; a missing handle does not.
- **Also:** the collector stops after 5 failed users in a row, because then the API or the network
  is down, and continuing would only mark good users as failed.

### Extra tables and columns compared with the original plan
| Added | Why |
|---|---|
| `api_rate_limit` table | the shared limit above |
| `users.source` | keeps looked-up users out of the training data |
| `users.sample_order` | the fixed collection order; makes `--limit 5` always mean the same 5 users |
| `users.fetch_status` value `not_found` | so `--retry-failed` never retries missing handles |
| `problems.in_problemset` | separates official problems from gym and other unlisted ones |
| `problems.canonical_problem_id` | counts a Div1/Div2 shared problem once |

### Save the whole sample first, then collect in random order
- **Why:** ratings change daily, so sampling again after a restart would choose different people. In
  random order, even a half-finished run covers all bands in fair proportion.
- **Why not band by band:** stopping early would leave some bands empty.

### One transaction per user, delete then insert
- **Why:** a crash can only lose the user in progress. Saving a user twice gives the same rows.
- **Why not update row by row:** more code, and rows removed on Codeforces would stay.

### Incomplete and unlisted problems
| Case | Decision |
|---|---|
| No rating | store NULL; never invent a number |
| No tags | store an empty list |
| Not in problemset.problems (gym, twins, special contests) | keep, `in_problemset = false` |
| No `contestId` (for example the old acm.sgu.ru archive) | skip the submission and count it |

- **Why keep unlisted problems:** they are real practice, and filtering later is easy. Data that was
  never stored would need another 4.5 hours.

### Twins: one unlisted + one listed problem, never two listed
- **What:** the names must be equal, and one of two rules must hold.

| Rule | Contest ids apart | Ratings | File |
|---|---|---|---|
| adjacent | 1 | must not disagree; may be missing | `data/twin_pairs.csv` |
| wide | up to 40 | both known and equal | `data/twin_pairs_wide.csv` |

- **Why two rules:** the wide rule was added after real data showed twins that are not adjacent, such
  as 1586/1583 (3 apart) and 1262/1227 (35 apart). The further apart two contests are, the more likely
  it is that an equal name is a coincidence, so the wide rule needs stronger proof: equal ratings.
- **Why never two listed problems:** 515B (rated 1300) and 516E (rated 3100) share a name but are
  different problems. Codeforces lists a truly shared problem only once.
- **Why not guess when two originals match:** a wrong link silently merges two problems. A missing
  link only counts one problem twice.
- **Known gap:** wide twins without a rating are not linked, for example contest 1298, which reuses
  old problems from much earlier contests.
- **Applying it:** `python scripts/link_twins.py` uses only stored data and can be repeated.

### Tags as a PostgreSQL array
- **Why:** tags are always read together with their problem, and `unnest(tags)` splits them for
  statistics.
- **Why not a separate tags table:** two more tables and joins, for no feature that we need.

### Tests run on a real PostgreSQL database
- **Why:** the code depends on row locks, arrays and `ON CONFLICT`. SQLite lacks or changes these,
  so tests on it could pass while the real app fails.

### httpx2 for HTTP
- **Why:** FastAPI's test client already needs it, so it is one library instead of two. It has
  timeouts and a fake transport for tests.
- **Why not `requests`:** faking responses would need yet another library.

### Few large INSERT statements, and retry when the connection breaks
- **What happened:** the full run on Windows stopped twice at the same user with "server closed the
  connection unexpectedly". The PostgreSQL log showed no crash, only "connection to client lost". So
  the connection between Windows and the Docker container broke, not the database.
- **Likely reason (not proven):** passing a list to `session.execute` sends one INSERT per row. For
  this user, thousands of answers came back while thousands of rows were still being sent. The same
  user could be saved without problems on Linux.
- **What:** up to 1000 rows go into one INSERT, so 6,586 statements became 7. If the connection still
  breaks, the collector saves the user again with a new connection, up to 3 times.
- **Why retrying is safe:** a broken connection undoes the whole transaction, so nothing is half saved.
- **Why not `COPY`:** it is the fastest way, but it cannot do `ON CONFLICT`, which problems and users
  need. One method for all tables is simpler.

## Phase 2

### Fetch during the request, with a lock per handle
- **What:** a missing or older than 24 hours user is fetched while the visitor waits. A PostgreSQL
  advisory lock on the handle makes simultaneous requests for one user fetch only once.
- **Why:** it takes about 5 to 15 seconds and needs no extra parts.
- **Why not a background job:** it needs a queue, a worker and status polling.
- **Limit:** each waiting request holds a database connection. That is fine for a few visitors at
  once, and must be looked at again in Phase 8.

### Show an error when Codeforces is down, even if old data is stored
- **Why:** simple and honest: the page never shows old numbers as if they were current.
- **Why not show the old data:** friendlier, but it needs an "out of date" state in every part.

### Looked-up users are `on_demand`; sampled users stay `sampled`
- **Why:** training users must be a random sample. People who visit the app chose themselves. A
  sampled user who is looked up was still chosen at random, so they stay.
- **Renames:** submission ids never change, so they identify a person who has a new handle.

### Refresh the problem list once a day
- **What:** the new column `problems.updated_at` stores when the list was last loaded.
- **Why:** new problems get their ratings days after a contest. Without a refresh, they would stay
  unrated in our database and be missing from the topic scores.

### Statistics are calculated in Python for each request, not in SQL or stored
- **Why:** plain functions are easy to read and to test by hand. Even a user with 10,000 submissions
  takes a fraction of a second.
- **Why not SQL:** "wrong attempts before the first accepted" needs window functions, which are harder
  to explain and test. **Why not store the results:** they could become outdated.

### What counts as an attempt
- Not counted: compilation errors, SKIPPED (a later submission replaced it) and submissions still
  being judged. None of them says whether the solution was right.

### The weak/strong score (display only)

    expected = 1 / (1 + 10^((problem_rating - user_rating) / 400))
    diff     = (1 if solved else 0) - expected
    score    = sum over tag of (diff - user's average diff) / (n + 5)

- **Why Elo:** Codeforces ratings are built on the same idea, so the difficulty is already on the same
  scale as the user.
- **Why subtract the user's average:** people retry until they solve, so almost every topic would look
  strong.
- **Why + 5:** with few problems, the score stays close to 0 instead of jumping to extremes.
- **Why not the plain solve rate:** solving 90% of easy problems is not better than solving 60% of very
  hard ones.
- **Never for training:** if a user was unrated at the first attempt, the current rating is used. That
  is information from the future.
- **To check again:** on the first 8 users the 0.10 cutoff gave many strong and few weak topics. One
  reason is that harder problems have more tags, and solving them gives a larger diff. Look at the
  full sample before Phase 3 uses weak tags.

## Phase 2.5

### The handle is remembered in the browser (localStorage)
- **Why:** it needs no account, no cookie and no server storage, and clearing it is one line.
- **Why not a cookie:** cookies are sent with every request, and the server does not need this.
- **Limit:** it works per browser. Accounts (Phase 5.5) can follow the user to other devices.

### The browser sends its time zone; the backend groups by day
- **Why:** a submission at 01:30 in India is still "yesterday" in UTC. Grouping by UTC would show
  wrong days and break streaks. Calculating in the backend lets pytest test it.
- **Why not send all timestamps to the browser:** more data, and the logic would have no tests,
  because the project has no frontend test tool.

### `zoneinfo` + `tzdata`, not PostgreSQL's time zones
- **Why:** Chrome in India reports `Asia/Calcutta`, an old name. The PostgreSQL image does not know
  old names and answers with an error. The `tzdata` package knows them, also on Windows, which has no
  time zone list of its own.

### What counts for a streak
- **What:** any stored submission, whatever its verdict. A streak that reached yesterday is still
  "current", because today is not over.
- **Why not only solved problems:** the heatmap shows submissions, so a colored day should always
  count. Effort on a hard problem is practice too.
- **Limit:** team submissions are not stored, so days with only team contests look empty.

### Two endpoints, `/activity` and `/breakdown`
- **Why separate from `/summary`:** only the activity depends on the viewer's time zone.
- **Why nothing is stored:** everything is calculated from existing tables, so there is no schema
  change and nothing can become outdated.

### Heatmap from plain HTML; other charts from Recharts
- **Why:** Recharts has no heatmap. A CSS grid with one box per day is about 40 lines.
- **Colors:** one blue that gets darker, with fixed limits (1, 3, 6, 10), so the same color means the
  same number for every user.
