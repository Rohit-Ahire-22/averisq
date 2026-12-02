# Docker Development Environment

T3.3 adds an isolated Docker development stack for the Averisq backend. The host Python installation and host PostgreSQL server are not required to run the API.

## Prerequisites

- Docker Engine 29+ or Docker Desktop with Compose v2/v5 (`docker compose version`)
- Host port `8000` available
- Roughly 1 GB of free disk space for the Python and PostgreSQL images
- No need for a local Python interpreter, virtual environment, or PostgreSQL service

## Architecture

| Service | Image / build | Purpose | Host access |
|---|---|---|---|
| `api` | `backend/Dockerfile` (Python 3.13 slim, multi-stage, non-root) | FastAPI + Uvicorn with lifespan-managed scheduler and dry-run notification dispatcher | `http://localhost:8000` |
| `db` | `postgres:16-alpine` | Dedicated PostgreSQL instance | Not published by default |
| `migrate` | Same backend image | One-shot Alembic job, on the `tools` profile | None |

- Compose's default network lets the API reach PostgreSQL at `db:5432`.
- The API container listens on `0.0.0.0:8000`; Compose publishes host port `8000` to container port `8000`.
- PostgreSQL data lives in the named volume `averisq_postgres_data`.
- Only one `api` container is supported. The monitor scheduler and notification dispatcher are process-local and have no distributed coordination; do not run `docker compose up --scale api=2`.

### Host ports vs container ports

`8000:8000` means "host port 8000 forwards to container port 8000". Inside the Compose network the API is `api:8000`, and PostgreSQL is `db:5432`. `localhost` inside a container means that container itself, so the API must never use `localhost` for its database URL. The Docker database is not published to the host, so there is no conflict with a host PostgreSQL server listening on `5432`.

## Configuration

Two files are involved:

- `.env.docker.example` — repository-provided, placeholder-only template.
- `.env.docker.local` — untracked, holds real local values and is ignored by Git.

OAuth variables (`GOOGLE_*`, `GITHUB_*`, `FRONTEND_BASE_URL`, `OAUTH_*`) are optional for normal Docker startup. If provider credentials are not configured, OAuth authorize/callback endpoints return a safe "not configured" response and existing email/password auth continues to work.

Create the local file on a fresh checkout:

```powershell
Copy-Item .env.docker.example .env.docker.local
```

Then replace:

- `POSTGRES_PASSWORD` with a random local password.
- `JWT_SECRET_KEY` with a long random secret.
- Keep `DATABASE_URL` pointing at `db:5432` with the `postgresql+psycopg://` driver.

Generate secrets with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Notes:

- `backend/.env` is never read by the container and is never modified by T3.3.
- No environment file is copied into the Docker image; Compose injects `.env.docker.local` at runtime.
- Do not set `AVERISQ_ALLOW_PROTECTED_MIGRATIONS`. The Docker database is `averisq_docker_db`, not `sentinel_db`.

## Build and start

Run these from the repository root:

```powershell
docker compose config --quiet
docker compose build
docker compose up -d --build db
docker compose --profile tools run --rm migrate
docker compose up -d --build api
```

Starting `db` and running the one-shot `migrate` job before `api` avoids the scheduler polling tables that do not exist yet. The API also waits for the database health check via `depends_on: condition: service_healthy`.

## Access the API

- Swagger UI: <http://localhost:8000/docs>
- OpenAPI: <http://localhost:8000/openapi.json>
- Welcome: <http://localhost:8000/>
- Liveness: <http://localhost:8000/health/live> → `{"status":"ok"}`
- Readiness: <http://localhost:8000/health/ready> → `{"status":"ready"}`

Quick check:

```powershell
curl.exe http://localhost:8000/health/live
curl.exe http://localhost:8000/health/ready
```

The container health check uses `/health/ready`, not `/health/live`. Readiness performs a read-only `SELECT 1` against PostgreSQL, so it reflects whether the API can actually serve database-backed requests. Liveness only proves the process is running and remains available for external probes.

## Logs and lifecycle

```powershell
docker compose logs -f api db
docker compose ps
docker compose restart api
docker compose down
```

`docker compose down` stops and removes containers and the default network but **keeps** the named volume. Never use `docker compose down -v`, `docker volume prune`, or any other volume-deletion command for this stack.

## Migrations

Migrations are explicit and scoped to the Docker database through `DATABASE_URL` from `.env.docker.local`:

```powershell
docker compose --profile tools run --rm migrate
docker compose run --rm api alembic current
```

For B5.3, the OAuth migration is `c8d1e2f3a4b5` (down revision `f4b7c2e9d5a1`). It adds `oauth_accounts`, `oauth_auth_states`, and `oauth_exchange_codes` without modifying existing user/monitor/incident/notification data.

The existing `backend/migrations/env.py` guard is preserved. It refuses to migrate `sentinel_db` unless a deliberate override is set; do not set that override. No migration runs automatically on API startup.

## PostgreSQL persistence and access

Data is stored in the named volume `averisq_postgres_data` mounted at `/var/lib/postgresql/data`. It survives `docker compose down`, container restarts, and `docker compose up -d --force-recreate db`.

Connect without publishing a host port:

```powershell
docker compose exec db psql -U averisq_docker -d averisq_docker_db
```

If direct host access is genuinely needed, add a `compose.override.yaml` (not part of the default stack) that uses a non-conflicting loopback port:

```yaml
services:
  db:
    ports:
      - "127.0.0.1:55432:5432"
```

Then connect with `psql -h 127.0.0.1 -p 55432 -U averisq_docker -d averisq_docker_db`. Port `55432` avoids the common host PostgreSQL port `5432`; remove the override when finished.

## Troubleshooting

| Symptom | Check |
|---|---|
| `env file /home/.../.env.docker.local not found` | Copy `.env.docker.example` to `.env.docker.local` in the repository root. |
| `api` is unhealthy | `docker compose logs api`; confirm `/health/ready` returns 200 and the DB host in the URL is `db`, not `localhost`. |
| Notification deliveries not processing | Confirm `NOTIFICATION_WORKER_ENABLED=true`, check `docker compose logs api` for `Notification dispatcher started`, and ensure migration `f4b7c2e9d5a1` is applied. |
| `db` is unhealthy | `docker compose logs db`; `pg_isready -U averisq_docker -d averisq_docker_db` must succeed. |
| Port `8000` already allocated | Stop the conflicting host process or change the host side of the `ports` mapping. |
| Migration fails with "Refusing to run Alembic against protected database" | `DATABASE_URL` is wrong; it must target `averisq_docker_db`. Do not set the protected-DB override. |
| Scheduler logs polling errors | Run `migrate` before starting `api`; the tables must exist. |
| Tests fail | Run tests from `backend/` with the existing `TEST_DATABASE_URL` pointing to `averisq_test_db`; Docker configuration does not change tests. |

## Host PostgreSQL vs Docker PostgreSQL

| | Host server | Docker stack |
|---|---|---|
| Hostname from app | `localhost` / host-specific | `db` |
| Port from app | usually `5432` | `5432` inside Compose only |
| Database | existing host databases (for example `averisq`, `averisq_test_db`) | `averisq_docker_db` |
| User/password | existing host credentials | local values from `.env.docker.local` |
| Published to host | yes, by the host service itself | no |
| Storage | host PostgreSQL data directory | `averisq_postgres_data` named volume |

The two are separate. Docker commands never connect to or migrate the host databases, and the existing test suite remains pointed at the designated `averisq_test_db`.
