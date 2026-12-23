# Realtime TaskBoard

[![CI](https://github.com/HarshitJoshi-KGP/realtime-taskboard/actions/workflows/test.yml/badge.svg)](https://github.com/HarshitJoshi-KGP/realtime-taskboard/actions/workflows/test.yml)
[![Live demo](https://img.shields.io/badge/demo-live-16803c.svg)](https://realtime-taskboard-production-bdc882a4.up.railway.app)

A collaborative Kanban board (Trello-lite) where everyone sees changes **instantly**. Built to show how to
make a real-time, multi-user system correct under concurrency and horizontally scalable.

**FastAPI · PostgreSQL · Redis pub/sub · WebSockets · React + TypeScript**

## Features

- **Live collaboration**: cards, lists, members and presence update in every open browser without refreshing.
- **Drag-and-drop** cards between lists with optimistic UI, plus card editing (title, description, assignee, due date) and deletion.
- **Role-based access control**: `owner`, `admin`, `member`, `viewer`, enforced on every endpoint and in the UI.
- **Conflict-safe edits**: optimistic concurrency with an atomic version check. Two people editing the same card never silently overwrite each other; the loser gets a clear "load their version" prompt.
- **Presence**: who is online, correct across multiple tabs *and* multiple server instances.
- **Activity feed** with cursor pagination.
- **Member management**: invite by email, remove, with immediate loss of access (open sockets are closed).

- **One-click demo**: "Try the demo" gives each visitor a private board with two people on it, so live sync can be tried in two windows without signing up. Demo boards are deleted after a day.

## Architecture

```
 Browser (React)                      ┌──────────────┐
  ├─ REST  ───────────────────────►   │  FastAPI #1  │ ──┐
  └─ WebSocket (JWT in 1st message)►  └──────────────┘   │      ┌────────────┐
                                      ┌──────────────┐   ├────► │ PostgreSQL │  source of truth
 Browser (React)                      │  FastAPI #2  │ ──┤      └────────────┘
                                      └──────────────┘   │      ┌────────────┐
                                             ▲           └────► │   Redis    │  pub/sub fan-out,
                                             └── board:{id} events, presence counters, board cache
```

Every API instance publishes events to Redis and subscribes to all of them, so a client connected to
instance #2 sees a change made through instance #1. Any number of instances can run side by side.

### Key design decisions

| Concern | Decision |
|---|---|
| **Lost updates** | `UPDATE … WHERE id = :id AND version = :v RETURNING *`, atomic in the database. On 0 rows, a follow-up read distinguishes 404 from **409 + current state**. No read-then-write race. |
| **Event ordering** | Events are published only **after** the transaction commits, so a client that refetches on an event always sees the change (and a failed commit never broadcasts a phantom). |
| **Presence** | A per-(board, user) **connection counter in Redis** with a heartbeat TTL. "Left" is announced only when the last socket *anywhere* closes; a crashed instance can't leave users online forever. |
| **WebSocket auth** | The JWT is sent as the **first message**, never in the URL (keeps it out of logs and history). Access is re-checked on every heartbeat, and removing a member closes their sockets on all instances. |
| **Auth acknowledgement** | `authenticated` is sent only after the socket is counted in Redis, which avoids a connect/disconnect race that flickered presence. |
| **Positions** | Fractional indexing, so a drag-and-drop move updates exactly one row. |
| **Caching** | `GET /boards/{id}` snapshots are cached in Redis for 20 s and invalidated on every mutation; membership is always checked *before* the cache is read. |
| **Resilience** | The Redis listener reconnects with backoff; the client reconnects with jittered exponential backoff and refetches to resync. |
| **Rate limits** | Wrong passwords, sign-ups and demos are counted in Redis, so all instances share the limits. If Redis is down, requests are let through. |
| **Demo logins** | A demo person is kept in `sessionStorage`, so two tabs can be two people. The second person's token travels after the `#` of the link, which browsers never send to a server. |
| **Config safety** | The app refuses to start with a default `SECRET_KEY` when `ENV=production`. |

## Quick start

```bash
docker compose up --build
# UI:       http://localhost:5173
# API docs: http://localhost:8000/docs
```

Migrations run automatically on backend start. Set `DEMO_MODE=true` on the backend to see the demo button.

## Deploy

The `Dockerfile` in the root builds one image in which FastAPI also serves the built frontend, so the app needs
one web service, one PostgreSQL database and one Redis.

The live demo runs on Railway with a Neon database. Create a project from this repository, add a Redis service, and set
`DATABASE_URL`, `REDIS_URL=${{Redis.REDIS_URL}}`, `SECRET_KEY`, `ENV=production`, `DEMO_MODE=true` and `PORT=10000`.

On Render (which may ask for a card), choose **New → Blueprint**, pick this repository and paste a PostgreSQL address for `DATABASE_URL`.
`render.yaml` sets up the rest, including a random `SECRET_KEY`. A Neon address works exactly as Neon shows it.

```bash
# The same image anywhere else
docker build -t taskboard .
docker run -p 10000:10000 -e DATABASE_URL=... -e REDIS_URL=... \
  -e SECRET_KEY=$(openssl rand -hex 32) -e DEMO_MODE=true taskboard
```

### Without Docker

```bash
# backend (needs Postgres and Redis running; copy backend/.env.example to backend/.env)
cd backend
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload

# frontend
cd frontend
npm install
npm run dev
```

## Testing

```bash
# Backend: 74 tests. Uses a throwaway SQLite file by default, no services needed.
cd backend && pytest

# ...or against real Postgres, which is what CI does. The schema is built by running the
# Alembic migrations, so it also catches model/migration drift.
TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/taskboard_test pytest

# Frontend: board-state logic (drag-and-drop maths, event reducer, presence) and sign-in storage
cd frontend && npm test
```

What the backend suite covers:

- **RBAC matrix**: every mutating endpoint × every role.
- **Concurrency**: parallel `PATCH`/`move` requests on separate DB connections; exactly one wins, the rest get 409.
- **Real-time**: fan-out across several manager instances sharing one Redis (fakeredis), presence across tabs
  and instances, dead-socket cleanup, member-removal kicks.
- **WebSocket protocol** end to end: first-message auth, bad/missing/forbidden credentials, heartbeat, access re-check.
- **Hosting**: private demos and their clean-up, rate limits, serving the frontend, Neon-style database addresses.
- **Regressions**: events fire after commit; board detail nests cards; email case-insensitivity; and more.

CI (`.github/workflows/test.yml`) runs the migrations, `alembic check` (fails on schema drift), the backend suite
against Postgres 16 + Redis 7, the frontend tests and production build, and then
starts the production image and opens a demo board in it.

## API overview

All routes are under `/api/v1`. Interactive docs at `/docs`.

| Method | Path | Min. role |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | public |
| GET / POST | `/demo` (is it on / start one) | public |
| GET / POST | `/boards` | authenticated |
| GET | `/boards/{id}` (lists with nested cards, members) | viewer |
| PATCH | `/boards/{id}` | admin |
| POST / PATCH | `/boards/{id}/lists`, `/lists/{lid}` | member |
| DELETE | `/boards/{id}/lists/{lid}` | admin |
| POST | `/boards/{id}/lists/{lid}/cards` | member |
| PATCH / DELETE | `/boards/{id}/cards/{cid}` | member |
| POST | `/boards/{id}/cards/{cid}/move` | member |
| POST / DELETE | `/boards/{id}/members[/{uid}]` (by `user_id` or `email`) | admin |
| GET | `/boards/{id}/activities?limit=&cursor=` | viewer |
| WS | `/ws/boards/{id}` | member |

Mutations to lists and cards take the `version` you last saw and return **409** with the server's current copy
if it has moved on.

### WebSocket protocol

```
client → {"type":"auth","token":"<jwt>"}        (within 5 s of connecting)
server → {"type":"authenticated"}
server → {"type":"presence","users":[1,2]}      then presence.join / presence.leave deltas
server → card.created | card.updated | card.moved | card.deleted | list.* | board.updated | member.*
client → "ping"  every ~25 s   →   server → {"type":"pong"}
```

Closes with code 1008 on failed auth, or when the user loses access to the board.

## Project layout

```
backend/
  app/api/v1/        auth, boards (REST + RBAC), demo, ws (WebSocket endpoint)
  app/core/          config, database, security, deps (require_role)
  app/models/        SQLAlchemy models        app/schemas/   Pydantic schemas
  app/services/      Redis (pub/sub, cache, presence), rate limits, demo boards
  app/websockets/    connection manager + Redis listener
  alembic/           migrations               tests/         pytest suite
frontend/
  src/pages/         Login, BoardList, BoardView, JoinDemo
  src/components/    ListColumn (drag & drop), CardModal, MembersPanel, ActivityFeed, Toasts
  src/lib/           boardState.ts, the pure, unit-tested state logic
                     session.ts, who is signed in in this tab
  src/hooks/         useWebSocket (auth, heartbeat, backoff, resync)
```

## Known limitations

- Access tokens are 24 h with no refresh flow; an expired token sends the user back to the login page.
- Drag-and-drop uses the native HTML5 API (mouse/desktop); cards remain keyboard-openable but cannot be keyboard-dragged, and touch drag is not supported.
- The per-address limits trust the forwarded address, which a determined caller can fake. Demos also have one limit for everyone together.
- Email addresses are not verified at sign-up.
- Card positions are floats; extremely long runs of insertions at the same spot will eventually need a rebalance (not yet implemented).
- Board deletion and role changes after invitation are not exposed in the API/UI yet.

## License

MIT
