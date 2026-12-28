# Phase 0: how the setup works

## The three parts

    Browser  ->  Vite (port 5173)  ->  FastAPI (port 8000)  ->  PostgreSQL (port 5432, Docker)

1. The React page asks for `/api/health` when it opens.
2. Vite, the development server, removes `/api` and forwards the request to FastAPI.
3. FastAPI opens a database session and runs `SELECT 1`, the smallest possible query.
4. If it works, the answer is 200 and `{"status": "ok", "database": "ok"}`. If not, it is 503 and
   both say `"unavailable"`.
5. The page shows one of four states: checking, all good, database down, or backend down.

## The important files

- `docker-compose.yml` starts PostgreSQL. Data lives in a named volume, so it survives restarts.
- `backend/app/config.py` reads `.env` and builds the database address.
- `backend/app/db.py` creates one engine for the whole app and one session per request.
- `backend/app/api/health.py` is the endpoint.
- `backend/app/models/base.py` is the parent class for all future tables.
- `backend/alembic/env.py` connects Alembic to our settings and tables.
- `frontend/src/api.ts` calls the backend; `frontend/src/App.tsx` shows the result.

## Words to know

- **Engine:** holds the connection pool, a set of open database connections that get reused.
- **Session:** one conversation with the database, usually one per request.
- **Migration:** a versioned script that changes the database structure. The `alembic_version`
  table remembers which migration was applied last.
- **Dependency injection:** the endpoint declares that it needs a session and FastAPI supplies
  it. Tests can then supply a different one.

## Interview questions

**1. Why does the health check run a query instead of just returning "ok"?**
Because the backend can be running while the database is down, and then no real feature works.
`SELECT 1` proves that the network, the login and the database all work, at almost no cost.

**2. What is a connection pool, and why use `pool_pre_ping`?**
Opening a connection is slow, because it needs a network handshake and a login. A pool keeps
connections open and reuses them. If the database restarts, those connections are dead.
`pool_pre_ping` tests each one before use and replaces dead ones, so requests do not fail.

**3. Why use migrations instead of letting SQLAlchemy create the tables?**
`create_all` only creates missing tables. It cannot add a column to a table that already has
data. Migrations are ordered, reviewable scripts, so every database reaches the same structure.

**4. What is CORS, and how did you avoid needing it?**
Browsers stop a page from reading responses from a different origin (scheme, host and port)
unless that server allows it. Our page is on port 5173 and the API on 8000, so they are different
origins. Vite's proxy makes the browser see a single origin, so CORS does not apply.

**5. How do you test the "database down" case without stopping a database?**
The endpoint gets its session through dependency injection. The test replaces it with a session
that points to a port where nothing is listening. The connection really fails, and the test checks
for a 503 and that the response leaks no password or host name.
