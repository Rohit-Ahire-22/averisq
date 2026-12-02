# Averisq

**API Reliability, Synthetic Monitoring, Incident Lifecycle & Public Status-Page Platform**

Averisq monitors HTTP/HTTPS endpoints on durable schedules, detects outages using configurable failure and recovery thresholds, delivers real-time WebSocket and email incident notifications, aggregates historical uptime/latency analytics, and publishes owner-curated public status pages.

---

## Problem Solved

Teams running external APIs and web services need reliable uptime monitoring without sacrificing data safety, multi-tenant isolation, or check-to-incident consistency:
- **Durable scheduling & post-check processing**: Checks persist results and queue downstream work atomically in PostgreSQL so process restarts never drop incident transitions.
- **SSRF-safe outbound checks**: Every target URL is DNS-resolved, validated against private/loopback/metadata ranges, and IP-pinned before HTTP requests are sent.
- **Honest historical analytics**: Long-range (30-day) analytics combine daily rollups with raw tail checks and explicitly report `data_complete` when historical samples are absent.

---

## Implemented Capabilities

- **Authentication & Accounts**: Argon2 password hashing, HS256 JWT bearer auth, optional Google OIDC and GitHub OAuth 2.0 flows (with DB-backed state/nonce and one-time exchange codes), email verification, and granular notification preferences.
- **Synthetic Monitoring**: Configurable HTTP method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`), interval (`60–3600s`), timeout (`1–15s`), expected status code, sanitized custom headers/body, and pause/resume controls.
- **Scheduler & Durable Post-Check Queue**: Per-user fair scheduling (`FOR UPDATE SKIP LOCKED`), grid-anchored cadence, claim-lease heartbeats, atomic `MonitorResult` + `MonitorResultProcessing` commits, and `ResultProcessingWorker` with bounded exponential retries and poison-row isolation.
- **Incident Engine**: Per-monitor PostgreSQL advisory locks, watermark-based idempotency, configurable `failure_threshold` and `recovery_threshold`, partial unique constraint preventing duplicate `OPEN` incidents, and persisted/derived incident timelines.
- **Notifications & Real-Time UI**: Persistent notification events, unread counters, bounded-attempt delivery worker (`dry-run` or Gmail SMTP STARTTLS) with stale recovery, and authenticated WebSockets (`/api/v1/notifications/ws`) with `ping`/`pong` heartbeats, live UI toasts, and bounded per-user / global / queue limits (`10` / `200` / `32`).
- **Analytics & Retention**: `24h`, `7d`, and `30d` dashboard/monitor KPIs, `p50`/`p95` latency, uptime/coverage metrics, automated daily UTC rollups (`daily_monitor_stats` with JSONB samples), insert-guard trigger, and cursor-gated raw-result pruning.
- **Public Status Pages**: Owner-managed published pages (`/status/:slug`), `ETag`/`304` validation, process-local bounded cache (`T = min(30, max(0, STATUS_PAGE_CACHE_TTL_SECONDS))`), and safe public payloads (no monitor URLs or private metadata).

---

## Technology Stack

- **Backend**: Python 3.13, FastAPI, SQLAlchemy 2.1, PostgreSQL 16 (`psycopg` 3), Alembic 1.20.1, Pydantic v2, `httpx`, `PyJWT`, `pwdlib[argon2]`
- **Frontend**: React 19, Vite 8, React Router 7, Tailwind CSS 4, Axios 1
- **Testing**: Pytest 9 (backend), Vitest 5 + Testing Library + jsdom (frontend)
- **Containers**: Docker Compose (`api`, `db`, `migrate` profile)

---

## High-Level Architecture

```mermaid
flowchart TB
    Browser["React SPA (Vite / Browser)"]
    API["FastAPI Application & Lifespan"]
    WS["NotificationConnectionManager (WebSockets)"]
    Cache["Public Status Cache (Process-Local, max 512)"]
    Workers["Background Threads<br/>MonitorScheduler | ResultProcessingWorker<br/>NotificationDispatcher | RetentionService"]
    PG[("PostgreSQL 16<br/>Data, Queues, Locks, Rate Limits")]
    Targets["External HTTP/HTTPS Endpoints"]

    Browser -->|"REST /api/v1/*"| API
    Browser -->|"WS /api/v1/notifications/ws"| WS
    API --> Cache
    API --> PG
    Workers --> PG
    Workers --> Targets
    Workers -->|"call_soon_threadsafe"| WS
```

### Core Workflows

1. **Check & Enqueue**: `MonitorScheduler` claims due monitors and calls `check_monitor`, which SSRF-validates the URL, executes the HTTP check, atomically commits `MonitorResult` + `MonitorResultProcessing(PENDING)`, invalidates status-page caches, and emits `monitor.check.created`.
2. **Evaluate & Notify**: `ResultProcessingWorker` claims pending work items, runs `evaluate_completed_check` (advancing monitor watermarks and opening/resolving `Incident` rows + creating `NotificationEvent`/`NotificationDelivery` records in one commit), and pushes WebSocket updates. `NotificationDispatcher` processes deliveries with bounded retries.
3. **Rollup & Prune**: `RetentionService` aggregates completed UTC days into `daily_monitor_stats` (storing `response_time_samples`), advances the `retention_state` cursor, and prunes raw `monitor_results` only after the cursor passes the retention cutoff.

---

## Project Structure

```text
averisq/
├── backend/
│   ├── app/
│   │   ├── api/           # FastAPI REST & WebSocket routers
│   │   ├── core/          # Config, security, middleware, quotas, SSRF url_safety
│   │   ├── db/            # SQLAlchemy engine, sessions, readiness probe
│   │   ├── models/        # ORM models
│   │   ├── schemas/       # Pydantic v2 schemas
│   │   ├── services/      # Scheduler, workers, evaluator, analytics, retention, status pages
│   │   └── main.py        # App wiring & lifespan
│   ├── migrations/        # Alembic env & linear migration history (head: e5c9a7b1d3f2)
│   └── tests/             # Pytest suite (guarded to averisq_test_db)
├── frontend/
│   └── src/
│       ├── api/           # Axios client & WebSocket client
│       ├── components/    # Domain UI components
│       ├── context/       # Auth, Realtime WebSocket, and Toast providers
│       ├── layouts/       # Auth & Dashboard layouts
│       ├── pages/         # Route views
│       └── utils/         # Formatters, limits, redirect helpers
├── docs/                  # Detailed technical documentation
├── compose.yaml           # Isolated Docker Compose stack (api, db, migrate)
└── DOCKER.md              # Docker setup and troubleshooting guide
```

---

## Prerequisites

- **Python 3.13** (with `backend/venv` or equivalent environment)
- **Node.js >= 20.19.0** and **npm**
- **PostgreSQL 16** (or **Docker** with Compose v2+ for the containerized backend stack)

---

## Local Setup & Startup

### 1. Backend

```powershell
cd backend
Copy-Item .env.example .env
# Edit .env to set DATABASE_URL, TEST_DATABASE_URL (averisq_test_db), and a random JWT_SECRET_KEY
.\venv\Scripts\alembic.exe upgrade head
.\venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` (HTTP and WebSocket) to `http://127.0.0.1:8000`.

### 3. Docker Compose (Optional Backend Stack)

See [DOCKER.md](DOCKER.md) for the isolated `compose.yaml` workflow (`db`, `migrate`, `api`).

---

## Configuration Overview

Never commit `.env`, `.env.local`, or `.env.docker.local`. Templates are provided in [backend/.env.example](backend/.env.example), [frontend/.env.example](frontend/.env.example), and [.env.docker.example](.env.docker.example).

| Area | Key Variables |
|---|---|
| **Database & Auth** | `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET_KEY`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` |
| **Workers** | `MONITOR_SCHEDULER_ENABLED`, `MONITOR_POST_CHECK_WORKER_ENABLED`, `NOTIFICATION_WORKER_ENABLED`, `RETENTION_ENABLED` |
| **SSRF & HTTP Bounds** | `MONITOR_PRIVATE_TARGET_POLICY=block`, `MONITOR_REDIRECT_POLICY=disabled`, `MONITOR_MAX_RESPONSE_BYTES`, `MONITOR_DNS_TIMEOUT_SECONDS` |
| **Notifications & Email** | `NOTIFICATION_PROVIDER` (`dry-run` \| `email`), `EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` |
| **OAuth (Optional)** | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `FRONTEND_BASE_URL`, `OAUTH_COOKIE_SECURE` |
| **Rate Limits & Security** | `RATE_LIMIT_ENABLED`, `ALLOWED_ORIGINS`, `ALLOWED_HOSTS`, `TRUST_PROXY_HEADERS`, `HSTS_ENABLED` |
| **Status Cache & Retention** | `STATUS_PAGE_CACHE_TTL_SECONDS`, `RETENTION_RAW_RESULTS_DAYS`, `RETENTION_DAILY_STATS_DAYS` |

---

## Running Tests

### Backend (Guarded to `averisq_test_db`)

`backend/tests/conftest.py` disables all background workers and refuses to run unless `TEST_DATABASE_URL` points to `averisq_test_db`:

```powershell
cd backend
.\venv\Scripts\pytest.exe --ignore=tests/test_retention_postgres.py --ignore=tests/test_oauth_races.py -q
.\venv\Scripts\python.exe -m compileall -q app tests
```

*(Note: `test_retention_postgres.py` and `test_oauth_races.py` manage scratch databases outside `averisq_test_db` and are excluded when running strictly under the `averisq_test_db` boundary.)*

### Frontend

```powershell
cd frontend
npm test -- --run
npm run build
```

---

## Documentation

Browse the full technical documentation in [docs/README.md](docs/README.md):

- [System Architecture & Diagrams](docs/architecture.md)
- [Backend Guide](docs/backend.md)
- [Frontend Guide](docs/frontend.md)
- [API & WebSocket Reference](docs/api-reference.md)
- [Database Schema & Migrations](docs/database-and-migrations.md)
- [Security Controls](docs/security.md)
- [Reliability, Workers & Guarantees](docs/reliability.md)
- [Development, Testing & Deployment](docs/development-and-deployment.md)
- [Owner's Technical Walkthrough](docs/owner-walkthrough.md)

---

## Current Limitations

- **Single-process coordination**: WebSocket connection registries and the public status-page cache (`~2T` staleness ceiling: ~30s default / ~60s max) are process-local. Multi-instance backend deployments are not yet supported without external pub/sub and shared caching.
- **Browser token storage**: The frontend stores JWTs in `localStorage` without refresh-token rotation or server-side token revocation.
- **Notification delivery boundary**: Email delivery is at-least-once within `NOTIFICATION_MAX_ATTEMPTS` if a process crashes after SMTP acceptance and before local DB commit.
- **Strict target rules**: Monitor checks disallow custom ports (only 80/443), do not follow HTTP redirects, and block secret-bearing header names.

---

## Future Work (Not Implemented)

- Distributed coordination (e.g., Redis) for multi-instance WebSocket broadcasting and shared public status-page caching.
- HttpOnly cookie sessions with refresh-token rotation and server-side revocation.
- Additional notification channels (Slack, webhooks, PagerDuty) beyond in-app WebSocket and Gmail SMTP email.
- Custom per-account/plan resource quotas in the database instead of global environment limits.
