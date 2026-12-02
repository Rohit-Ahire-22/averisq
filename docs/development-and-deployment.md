# Development, Testing & Deployment

This guide covers running Averisq locally, using the Docker Compose stack, running tests safely, and troubleshooting common issues.

---

## 1. Prerequisites

- **Python**: 3.13 (project virtual environment in `backend/venv/`)
- **Node.js**: `>= 20.19.0` with `npm`
- **PostgreSQL**: 16 (local server or Docker `postgres:16-alpine`)
- **Docker** (optional): Docker Engine / Docker Desktop with Compose v2+

---

## 2. Local Development Setup

### Backend (`backend/`)
1. Create and activate the virtual environment (or use existing `backend/venv`):
   ```powershell
   cd backend
   .\venv\Scripts\Activate.ps1
   ```
2. Configure `backend/.env` from `backend/.env.example`:
   - Set `DATABASE_URL` to your local development PostgreSQL database (never point tests at `sentinel_db` or your app DB).
   - Set `TEST_DATABASE_URL` to `postgresql+psycopg://<user>:<password>@localhost:5432/averisq_test_db`.
   - Generate a random `JWT_SECRET_KEY`:
     ```powershell
     python -c "import secrets; print(secrets.token_urlsafe(64))"
     ```
3. Run migrations against your development database:
   ```powershell
   .\venv\Scripts\alembic.exe upgrade head
   ```
4. Start the API server:
   ```powershell
   .\venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
   ```

### Frontend (`frontend/`)
1. Install dependencies and copy env template:
   ```powershell
   cd frontend
   npm install
   Copy-Item .env.example .env.local
   ```
2. Start the Vite dev server (`http://127.0.0.1:5173`, proxying `/api` and WebSockets to `http://127.0.0.1:8000`):
   ```powershell
   npm run dev
   ```

---

## 3. Docker Compose Backend Stack

Refer to [compose.yaml](../compose.yaml) and [DOCKER.md](../DOCKER.md) for full details. Quick summary:

```powershell
Copy-Item .env.docker.example .env.docker.local
# Edit .env.docker.local to set POSTGRES_PASSWORD and JWT_SECRET_KEY
docker compose up -d --build db
docker compose --profile tools run --rm migrate
docker compose up -d --build api
```

- Runs a single `api` container (`http://localhost:8000`) and `db` (`averisq_docker_db` inside the Compose network, persisted in `averisq_postgres_data`).
- Do **not** scale `api` (`--scale api=2`) because background workers, WebSockets, and the public status cache are process-local.
- Never use `docker compose down -v` if you want to preserve database volume data.

---

## 4. Safe Testing & Verification

### Backend Tests (`averisq_test_db` Guard)
`backend/tests/conftest.py` enforces two critical safety guards before any test runs:
1. Sets `MONITOR_SCHEDULER_ENABLED`, `MONITOR_POST_CHECK_WORKER_ENABLED`, `NOTIFICATION_WORKER_ENABLED`, and `RETENTION_ENABLED` to `"false"` prior to importing `app.main`.
2. Refuses to execute if `test_engine.url.database != "averisq_test_db"`.

Run the standard backend suite (excluding scratch-DB suites that create/target separate test databases):
```powershell
cd backend
.\venv\Scripts\pytest.exe --ignore=tests/test_retention_postgres.py --ignore=tests/test_oauth_races.py -q
```

Run Python static compilation:
```powershell
cd backend
.\venv\Scripts\python.exe -m compileall -q app tests
```

### Frontend Tests & Production Build
```powershell
cd frontend
npm test -- --run
npm run build
```

---

## 5. Production Deployment Considerations

- Serve behind a TLS-terminating reverse proxy (`HTTPS` / `WSS`).
- Set `HSTS_ENABLED=true`, `OAUTH_COOKIE_SECURE=true`, `TRUST_PROXY_HEADERS=true`, and exact `TRUSTED_PROXY_IPS`, `ALLOWED_HOSTS`, `ALLOWED_ORIGINS`, and `FRONTEND_BASE_URL`.
- Set `NOTIFICATION_PROVIDER=email` and configure `SMTP_USERNAME` / `SMTP_PASSWORD` (Google App Password) for real incident alert emails.
- Run a single backend worker/process until WebSocket pub/sub and status-page caching are externalized (e.g., Redis).

---

## 6. Troubleshooting

| Symptom | Likely Cause | Resolution |
|---|---|---|
| `Refusing to run tests against an unsafe database` | `TEST_DATABASE_URL` does not target `averisq_test_db`. | Point `TEST_DATABASE_URL` at `averisq_test_db`. |
| `Refusing to run Alembic against protected database 'sentinel_db'` | `DATABASE_URL` targets `sentinel_db`. | Target your development/Docker DB; never bypass unless performing an intentional reviewed migration. |
| `503 Rate limit service unavailable` | `rate_limit_counters` table missing or DB unreachable. | Verify PostgreSQL is running and migrations up to `e5c9a7b1d3f2` are applied. |
| WebSocket closes with `1008 Origin not allowed` | Frontend origin not in `ALLOWED_ORIGINS`. | Add the frontend origin to `ALLOWED_ORIGINS` in backend config. |
| `Post-check result processing worker shutdown timed out` | An in-flight check evaluation exceeded the 30s join timeout during shutdown. | Inspect logs for slow DB/evaluation queries; the daemon thread terminates when `run_once()` finishes or process exits. |
| Public status page shows old status briefly | Process-local cache (`~2T` staleness ceiling) or browser ETag revalidation. | Wait up to `2 * min(30, STATUS_PAGE_CACHE_TTL_SECONDS)` or verify invalidation on single-process backend. |
