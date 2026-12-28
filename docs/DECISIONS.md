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
- **Why:** real data showed that "same name, adjacent contest" alone is wrong. 515B (rated 1300) and
  516E (rated 3100) share a name but are different problems, and both are listed. Codeforces lists a
  truly shared problem only once.
- **Known gap:** some twins are more than one contest id apart (1586/1583) and are not linked yet.
- **To check:** every pair is written to `data/twin_pairs.csv` with links.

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
