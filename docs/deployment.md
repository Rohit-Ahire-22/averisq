# Deployment Guide

This guide covers Docker Compose usage, production configuration, database migration strategy, pre-deployment verification, and current architectural/free-tier limitations.

---

## 1. Deployment Prerequisites

- **PostgreSQL 16** (managed database or containerized `postgres:16-alpine`)
- **Python 3.13** runtime (`backend/Dockerfile` uses multi-stage `python:3.13-slim`, non-root user `app`)
- **Node.js >= 20.19.0** for building the static frontend bundle (`frontend/dist/`)
- **HTTPS / WSS reverse proxy** (Nginx, Caddy, Cloudflare, or managed ingress) for TLS termination in production

---

## 2. Docker Compose Stack (`compose.yaml`)

See [DOCKER.md](../DOCKER.md) for step-by-step Compose commands. Summary of services in `compose.yaml`:

| Service | Purpose | Notes |
|---|---|---|
| `db` | `postgres:16-alpine` with `averisq_postgres_data` volume | Healthchecked via `pg_isready`; port 5432 is not published to host by default. |
| `migrate` | One-shot `alembic upgrade head` (`--profile tools`) | Run after `db` is healthy and before starting `api`. |
| `api` | FastAPI + Uvicorn (`backend/Dockerfile`) on port `8000` | Healthchecked via `/health/ready`; runs **one** instance only (`--scale api=2` is unsupported). |

---

## 3. Production Configuration Checklist

Copy from templates (`backend/.env.example`, `frontend/.env.example`, `.env.docker.example`) and configure securely outside Git:

1. **Secrets**:
   - Generate a high-entropy `JWT_SECRET_KEY` (`secrets.token_urlsafe(64)`).
   - Configure `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_SECRET`, and `SMTP_PASSWORD` (Google App Password) only if using OAuth or real email alerts.
2. **HTTPS & Security Headers**:
   - Set `HSTS_ENABLED=true` and `OAUTH_COOKIE_SECURE=true` behind TLS.
   - Restrict `ALLOWED_HOSTS` and `ALLOWED_ORIGINS` to your exact production hostnames/origins.
   - Set `FRONTEND_BASE_URL` to your deployed frontend origin.
3. **Reverse Proxy Headers**:
   - Set `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS` to your reverse proxy's IP(s) so IP rate limits track real client IPs instead of the proxy IP.
4. **Background Workers & Notifications**:
   - Ensure `MONITOR_SCHEDULER_ENABLED=true`, `MONITOR_POST_CHECK_WORKER_ENABLED=true`, `NOTIFICATION_WORKER_ENABLED=true`, and `RETENTION_ENABLED=true`.
   - Set `NOTIFICATION_PROVIDER=email` and `EMAIL_PROVIDER=gmail_smtp` (plus `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_FROM_ADDRESS`) when ready to send live incident emails.
5. **Frontend Build**:
   - Set `VITE_API_BASE_URL` (and `VITE_WS_BASE_URL` if WebSockets use a separate origin) before running `npm run build` in `frontend/`.

---

## 4. Migration Strategy

- **Sole Current Head**: `30877432d102` (following `e5c9a7b1d3f2`; corrective migration, explicitly irreversible downgrade).
- **Pre-Migration Backup**: Always take a `pg_dump` backup outside the repository before applying migrations to a production database.
- **Explicit Execution**: Migrations never run automatically on `api` startup. Run `alembic upgrade head` explicitly (`docker compose --profile tools run --rm migrate` or from `backend/`).
- **Protected DB Guard**: `backend/migrations/env.py` blocks migrations against `sentinel_db` unless `AVERISQ_ALLOW_PROTECTED_MIGRATIONS=1` is set intentionally for a reviewed rollout.

---

## 5. Pre-Deployment Verification

Run against a clean test/staging environment before promoting:
- Backend tests (guarded `averisq_test_db`): `.\venv\Scripts\pytest.exe --ignore=tests/test_retention_postgres.py --ignore=tests/test_oauth_races.py -q`
- Python compilation: `.\venv\Scripts\python.exe -m compileall -q app tests`
- Frontend tests & build: `npm test -- --run` and `npm run build`
- Runtime probes after startup: `GET /health/live` → `200`, `GET /health/ready` → `200`

---

## 6. Current Limitations & Free-Tier Considerations

- **Single-Process Topology**: WebSocket connections (`NotificationConnectionManager`) and the public status-page cache (`OrderedDict`) are process-local. Do not run multiple backend workers/replicas (`--workers > 1` or `--scale api=2`) until external pub/sub and shared caching (e.g., Redis) are added.
- **Bounded Public Cache Staleness**: Public status pages have a `~2T` staleness ceiling (~30s default, ~60s at max `STATUS_PAGE_CACHE_TTL_SECONDS=30`).
- **Quota Defaults**: Built-in defaults (`5` monitors/user, `2` active monitors/user, `2` status pages/user) are suited to small/free-tier deployments and can be adjusted via environment variables.
- **Gmail SMTP Throughput**: Default email transport uses Gmail SMTP (`smtp.gmail.com:587`), which is subject to Google account sending limits.
