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
