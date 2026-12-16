# Averisq Ubuntu Hybrid Deployment Guide

## Architecture and Data Flow

This deployment model combines Cloudflare Pages (frontend) with Docker Compose (backend + database) running on a local Ubuntu laptop.

### Components

| Component | Technology | Hosting |
|---|---|---|
| **Frontend** | React + Tailwind | Cloudflare Pages |
| **Backend API** | FastAPI + Uvicorn | Docker container on Ubuntu |
| **Database** | PostgreSQL 16 | Docker container on Ubuntu |
| **Networking** | Tailscale VPN + Compose internal network | Laptop local network + Tailscale |

### Data Flow

1. **User visits Cloudflare Pages URL** → Frontend JavaScript loads
2. **Frontend API calls** → Routes to `https://api.YOUR_CLOUDFLARE_PAGES.origin` (via VITE_API_BASE_URL)
3. **Cloudflare Pages proxy** forwards to local laptop via Tailscale Funnel (future phase) or direct Tailscale IP
4. **Backend FastAPI** receives request, validates, queries PostgreSQL
5. **PostgreSQL** (Docker, internal network only) returns data
6. **Response** flows back through the same path

### Development vs Production Configuration

| Aspect | Development (`compose.yaml`) | Production (`compose.production.yaml`) |
|---|---|---|
| **Database volume** | `averisq_postgres_data` | `averisq_production_postgres_data` |
| **API port binding** | `8000:8000` (all interfaces) | `127.0.0.1:8000:8000` (localhost only) |
| **Database port exposure** | Not published to host | Not published to host |
| **Allowed hosts/origins** | `localhost, 127.0.0.1, testserver` | Backend hostname + localhost + placeholder for Cloudflare |
| **OAuth callback URLs** | `http://127.0.0.1:8000/...` | `https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/...` |
| **Environment file** | `.env.docker.local` | `.env.production` |
| **Test database** | `averisq_test_db` | N/A (no TEST_DATABASE_URL in production) |
| **Migrate service profile** | `tools` | `tools` |
| **OAuth secure cookie** | `false` (HTTP ok) | `true` (requires HTTPS) |

### Production Environment File and Secret Handling

**File**: `.env.production`

**Critical rules**:
- **Never commit to Git** — this file contains secrets and production credentials
- **Add to `.gitignore`** immediately after creation
- **File permissions**: `chmod 600 .env.production` (owner read/write only)
- **Generate fresh secrets** for each deployment — do not reuse across environments
- **Do not share** `.env.production` across development and production

**Secret generation** (done during setup):
- `POSTGRES_PASSWORD` — 32 random bytes, hex-encoded
- `JWT_SECRET_KEY` — 32 random bytes, hex-encoded

**The `.env.production` file includes these generated values** (see the file contents). The values are hex-encoded random bytes stored securely.

**Environment variable precedence**: The backend `Settings` class reads from `.env` file (see `backend/app/core/config.py:12-16`). The production file overrides all defaults.

**Important**: `TEST_DATABASE_URL` is intentionally **not included** in `.env.production` (per the task requirements). Production tests, if any, must use a separate mechanism.

### Secret Values in `.env.production`

| Variable | Value Type | Source |
|---|---|---|
| `POSTGRES_PASSWORD` | Hex-encoded 32-byte random | Generated at setup |
| `JWT_SECRET_KEY` | Hex-encoded 32-byte random | Generated at setup |
| `GOOGLE_CLIENT_SECRET` | Empty (to be filled) | OAuth provider console |
| `GITHUB_CLIENT_SECRET` | Empty (to be filled) | OAuth provider console |

### Validating Compose Configuration Without Starting Services

You can validate the production Compose file without running any services:

```bash
# Check syntax and service definitions (does not start containers)
docker compose --env-file .env.production -f compose.production.yaml config --quiet

# List all service names
docker compose --env-file .env.production -f compose.production.yaml config --services

# Verify API port binding
# Expected: 127.0.0.1:8000:8000 (not 0.0.0.0:8000:8000)

# Verify PostgreSQL has no host port publishing
# Expected: No port mapping for db service

# Check volume names differ between dev and prod
# dev: averisq_postgres_data
# prod: averisq_production_postgres_data
```

**What `--quiet` does**: Returns `0` if the configuration is valid, non-zero if there are errors. It does not print the configuration.

**What `--services` does**: Lists service names defined in the Compose file. No services are started.

### Building the Production API Image

The production API image is built from the existing `backend/Dockerfile` using the production environment:

```bash
# From the repository root
docker compose --env-file .env.production -f compose.production.yaml build api
```

**What this does**:
- Reads `backend/Dockerfile`
- Builds the multi-stage Docker image
- Applies no-cache build (matching the Dockerfile `RUN` commands)
- Uses `.env.production` for any `ARG` or `ENV` directives

**Image tag**: By default, Docker Compose uses `latest` or the service name. You can add `image:` to `compose.production.yaml` to control tagging.

**Do not run** `docker compose --env-file .env.production -f compose.production.yaml up` at this stage — building the image alone is the goal of this step.

### Starting PostgreSQL and API Safely

**Step 1**: Ensure Docker is running

```bash
docker info > /dev/null 2>&1 && echo "Docker is running" || echo "Docker not running"
```

**Step 2**: Start only PostgreSQL (db service)

```bash
docker compose --env-file .env.production -f compose.production.yaml up -d db
```

**Step 3**: Verify PostgreSQL is healthy

```bash
docker compose --env-file .env.production -f compose.production.yaml ps db
# Should show status: healthy
```

**Step 4**: Start the API

```bash
docker compose --env-file .env.production -f compose.production.yaml up -d api
```

**Step 5**: Verify API health

```bash
# The API is bound to 127.0.0.1:8000 inside Docker
# Access via: http://127.0.0.1:8000/health/ready
curl -s http://127.0.0.1:8000/health/ready
# Expected: 200 OK
```

**Step 6**: Check service status

```bash
docker compose --env-file .env.production -f compose.production.yaml ps
# Should show both db and api as "up"
```

### Checking Service Health

**PostgreSQL healthcheck**: The `db` service runs `pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"` every 5 seconds. If healthy, `docker compose --env-file .env.production -f compose.production.yaml ps db` shows `healthy`.

**API healthcheck**: The `api` service has a custom healthcheck at `/health/ready` via Python urllib. This checks the FastAPI application is running and can be reached on `127.0.0.1:8000`.

**Manual health checks**:

```bash
# PostgreSQL
docker exec <db_container> pg_isready -U averisq_prod -d averisq_prod

# API
curl http://127.0.0.1:8000/health/ready
# Should return 200

# API liveness (simple)
curl http://127.0.0.1:8000/health/live
# Should return 200
```

### Executing Migrations Explicitly

Migrations are **not** run automatically during API startup. They must be executed explicitly using the `migrate` service (behind the `tools` profile):

```bash
# Run migrations explicitly
docker compose --env-file .env.production -f compose.production.yaml --profile tools run --rm migrate
```

**What this does**:
- Starts the migrate service ( FastAPI backend image)
- Runs `alembic upgrade head` against the db service
- Creates the initial schema if not already present
- The `--rm` flag removes the container after completion
- `--profile tools` enables only the migrate service (api and db are not started)

**Pre-migration checklist**:
1. PostgreSQL db service is `up` and `healthy`
2. `.env.production` is mounted and `DATABASE_URL` is correct
3. Alembic migration head is `30877432d102` (verify with `docker compose --env-file .env.production -f compose.production.yaml --profile tools run --rm migrate current`)
4. Take a `pg_dump` backup of the production database before applying new migrations (outside the container)

**Never run migrations** as part of `docker compose --env-file .env.production -f compose.production.yaml up` or `docker compose --env-file .env.production -f compose.production.yaml down`.

### Verifying the Database and API Locally

After starting both services:

```bash
# Check containers are running
docker compose --env-file .env.production -f compose.production.yaml ps

# Verify API responds
curl http://127.0.0.1:8000/health/ready
curl http://127.0.0.1:8000/health/live

# Verify API docs are accessible
curl http://127.0.0.1:8000/docs
# Should return OpenAPI JSON/HTML
```

**Database-only verification** (API container not needed):

```bash
# Connect to PostgreSQL directly
docker exec <db_container> psql -U averisq_prod -d averisq_prod -c "\dt"
# Lists all tables

# Check version
docker exec <db_container> psql -U averisq_prod -d averisq_prod -c "SELECT version()"
```

### Cloudflare Pages Configuration

**Repository**: `Rohit-Ahire-22/averisq`
**Branch**: `main`
**Root directory**: `frontend`
**Build command**: `npm run build`
**Output directory**: `dist`

**Environment variables to set in Cloudflare Pages**:

| Variable | Value | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/api` | Base URL for API calls from frontend |
| `VITE_WS_BASE_URL` | `wss://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net` | Base URL for WebSocket connections |

**Important**: Replace `rohit-ahire-aspire-a715-79g.tail36da8a.ts.net` with the actual Tailscale hostname **after** Tailscale is configured. Until then, use the placeholder.

**Cloudflare Pages setup steps**:
1. Connect your GitHub repository `Rohit-Ahire-22/averisq` to Cloudflare Pages
2. Framework preset: `Vite`
3. Build command: `npm run build`
4. Output directory: `dist`
5. Add the two environment variables above
6. Save and deploy

**DNS**: Cloudflare will provide a `*.pages.dev` URL. Map your custom domain (if desired) through Cloudflare DNS.

### Tailscale Funnel Documentation (Corrected)

**Do not enable Tailscale Funnel before the security verification phase**.

The existing known hostname is:

```
rohit-ahire-aspire-a715-79g.tail36da8a.ts.net
```

This hostname does not randomly change as long as Tailscale is configured consistently.

**Funnel exposes only the localhost-bound API service**:

Since the API is bound to `127.0.0.1:8000` inside Docker and not exposed to the host network externally, Tailscale Funnel will make this service accessible at a public URL while remaining restricted to localhost-connectivity patterns.

**HTTPS and WebSocket behavior**:

- Tailscale provides HTTPS for Funnel URLs
- WebSocket connections (`wss://`) are supported through Funnel
- The frontend `VITE_WS_BASE_URL` should point to the Funnel-provided WebSocket URL once Funnel is activated

**Proxy-header trust must remain disabled until verified**:

`TRUST_PROXY_HEADERS` should remain `false` in `.env.production` until a reverse proxy (e.g., Nginx, Caddy) is placed in front of the API and its IP is verified. Do not set `TRUST_PROXY_HEADERS=true` without a confirmed proxy infrastructure.

**Exact future activation steps as a separate deployment phase**:

1. Ensure Tailscale is running: `tailscale up`
2. Verify the API is accessible at `http://127.0.0.1:8000/health/ready`
3. Enable Funnel for the API: `tailscale funnel 8000`
4. This provides a public URL like `https-<random>.tailscale.net`
5. Update `VITE_API_BASE_URL` and `VITE_WS_BASE_URL` in Cloudflare Pages to the Funnel URLs
6. Set `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS` to the Funnel proxy IP if needed
7. Set `HSTS_ENABLED=true` only after full HTTPS verification

**Do not** execute Tailscale commands during this phase. Do not expose the Vite development server through Funnel.

### Email Configuration (Future Optional Phase)

**Do not configure SMTP credentials during this phase**.

When email functionality is needed:

1. Set `EMAIL_ENABLED=true` in `.env.production`
2. Configure `EMAIL_PROVIDER=gmail_smtp`
3. Set `SMTP_HOST=smtp.gmail.com`
4. Set `SMTP_PORT=587`
5. Generate a Gmail App Password and set `SMTP_PASSWORD`
6. Set `EMAIL_FROM_NAME` and `EMAIL_FROM_ADDRESS`
7. Set `NOTIFICATION_PROVIDER=email`
8. Set `NOTIFICATION_WORKER_ENABLED=true`

**Never commit real SMTP credentials to Git**. Use a secret management solution or platform secrets (Cloudflare Workers KV, Docker secrets, etc.).

### Canonical Production Compose Command Format

Use this exact command prefix for **all** production Docker Compose operations:

```bash
docker compose --env-file .env.production -f compose.production.yaml
```

Why this is required:
- `-f compose.production.yaml` selects the production Compose file (not `compose.yaml`).
- `--env-file .env.production` loads production variables for Compose interpolation (required because the `db` service uses `${POSTGRES_DB}`, `${POSTGRES_USER}`, and `${POSTGRES_PASSWORD}`).
- Using the same prefix everywhere prevents accidental development/production cross-targeting.

Examples (append the subcommand):

```bash
docker compose --env-file .env.production -f compose.production.yaml config --quiet
docker compose --env-file .env.production -f compose.production.yaml ps
docker compose --env-file .env.production -f compose.production.yaml logs api
```

**Do not** use `compose.yaml`, `.env.docker.local`, or development volume names (`averisq_postgres_data`) for production operations.

### Backup Procedure (Production)

**Purpose:** create a point-in-time PostgreSQL backup file outside the repository. This does **not** restore data and does **not** restart services.

Run backup commands only against the **production** Compose project (`compose.production.yaml`) and the **production** database service/container (`db`). The database port is not published to the host, so backups must run via `docker compose exec`.

```bash
# Create a production backup (custom-format dump) outside the repository
docker compose --env-file .env.production -f compose.production.yaml exec -T db \
  pg_dump -U averisq_prod -d averisq_prod -Fc > "$HOME/averisq-production-backup-$(date +%Y%m%d-%H%M%S).dump"
```

After creating the backup:

```bash
# Restrict backup file permissions (run on the host)
chmod 600 "$HOME"/averisq-production-backup-*.dump
```

**Backup safety rules:**
- Save backups outside the repository (`$HOME/...` or a dedicated `/backups/` directory).
- Keep the `averisq-production-backup-...` filename prefix so production backups are identifiable.
- Do not use host-level `pg_dump -h 127.0.0.1 ...`; the production database port is not published.
- Do not use development compose files, development env files, or development volumes.
- Do not run `docker compose ... down -v` (it deletes named volumes, including database data).

### Restore Procedure (Production, Destructive)

**Purpose:** restore a known-good production backup into the **production** database. This is **destructive** to existing database contents in the target database.

**Warnings (read before restoring):**
- **Destructive operation:** restoring overwrites/replaces database objects and data in the target database.
- **Production target only:** restore only into `averisq_prod` on the `averisq_production_postgres_data` volume via `compose.production.yaml`.
- **Do not restore into development:** never use `compose.yaml`, `.env.docker.local`, or the development volume `averisq_postgres_data`.
- **Do not delete volumes:** never run `docker compose ... down -v` or `docker volume rm` for production data.
- **No guessed commands:** if the backup file, target DB, or volume is not clearly identified, stop and verify first.

#### 1. Verify the backup file (host)

```bash
# Set the exact backup file you intend to restore
BACKUP_FILE="$HOME/averisq-production-backup-YYYYMMDD-HHMMSS.dump"

# Verify the file exists and is a readable non-empty regular file
test -f "$BACKUP_FILE"
ls -lh "$BACKUP_FILE"
```

#### 2. Confirm the intended production database and volume (no data changes)

```bash
# Confirm production services/volumes are the intended target
docker compose --env-file .env.production -f compose.production.yaml config --services
docker volume ls | grep averisq_production_postgres_data
```

Expected production identifiers:
- Compose file: `compose.production.yaml`
- Env file: `.env.production`
- Database service: `db`
- Database name/user: `averisq_prod` / `averisq_prod`
- Volume: `averisq_production_postgres_data` (production only)

#### 3. Stop the API safely (keep DB and volumes intact)

```bash
# Stop only the API so it does not write during restore; do NOT remove volumes
docker compose --env-file .env.production -f compose.production.yaml stop api
```

#### 4. Preserve the existing database volume (required)

- Do **not** run `down -v`.
- Do **not** remove `averisq_production_postgres_data`.
- The DB container/volume must remain present; only the API is stopped.

#### 5. Restore the backup using the correct PostgreSQL tooling/options

Use `pg_restore` (custom-format dump created by `pg_dump -Fc`) via the production `db` container. The command reads the backup file from the host and streams it to `pg_restore` inside the container.

```bash
# Restore into the PRODUCTION database (destructive to existing DB contents)
cat "$BACKUP_FILE" | docker compose --env-file .env.production -f compose.production.yaml exec -T db \
  pg_restore -U averisq_prod -d averisq_prod --clean --if-exists --no-owner --no-privileges
```

Notes:
- `--clean --if-exists` drops existing restore-managed objects before recreating them (appropriate for an in-place restore into the existing production DB).
- `--no-owner --no-privileges` avoids role/permission mismatches across environments.
- This command targets the production `db` service from `compose.production.yaml` only.

#### 6. Start the API

```bash
docker compose --env-file .env.production -f compose.production.yaml start api
```

#### 7. Verify application health (after restore)

```bash
docker compose --env-file .env.production -f compose.production.yaml ps
curl -s http://127.0.0.1:8000/health/live
curl -s http://127.0.0.1:8000/health/ready
```

If readiness is not `200`, inspect logs before taking further action:

```bash
docker compose --env-file .env.production -f compose.production.yaml logs --tail=200 api
docker compose --env-file .env.production -f compose.production.yaml logs --tail=200 db
```

### Restart / Shutdown / Health Verification (Production)

**Purpose:** distinguish normal stop/start/restart operations from backup/restore. These commands do not create or restore backups.

| Action | Command | Effect / Notes |
|---|---|---|
| Stop containers (keep data) | `docker compose --env-file .env.production -f compose.production.yaml down` | Stops/removes containers and network; **keeps named volumes** (including `averisq_production_postgres_data`). |
| Stop API only (safe during restore prep) | `docker compose --env-file .env.production -f compose.production.yaml stop api` | Stops API container only; DB keeps running; data preserved. |
| Start API only | `docker compose --env-file .env.production -f compose.production.yaml start api` | Starts an existing stopped API container. |
| Restart services (safe) | `docker compose --env-file .env.production -f compose.production.yaml down && docker compose --env-file .env.production -f compose.production.yaml up -d` | Full stop/start of Compose services; **keeps named volumes**. |
| Pause services | `docker compose --env-file .env.production -f compose.production.yaml pause` | Pauses running containers (no data loss). |
| Unpause services | `docker compose --env-file .env.production -f compose.production.yaml unpause` | Resumes paused containers. |
| Health verification (API) | `curl -s http://127.0.0.1:8000/health/live && echo && curl -s http://127.0.0.1:8000/health/ready` | Confirms liveness/readiness after start/restart/restore. |

**Dangerous command (do NOT use for normal restart/shutdown):**

```bash
# DANGEROUS: deletes named volumes (including production DB data)
docker compose --env-file .env.production -f compose.production.yaml down -v
```

Never run `down -v` against production unless you have a verified backup, an explicit recovery plan, and intentional approval to destroy volume data.

### Security and Troubleshooting (Corrected)

**Do not run** `docker exec <container> env` — this can expose secrets (POSTGRES_PASSWORD, JWT_SECRET_KEY, etc.) to the terminal output.

**Do not recommend enabling** `TRUST_PROXY_HEADERS=true` **without a verified proxy configuration**.

The `TRUST_PROXY_HEADERS` setting should remain `false` in `.env.production` until a reverse proxy (e.g., Nginx, Caddy) is placed in front of the API and its IP addresses are confirmed. Once verified, update:

```env
TRUST_PROXY_HEADERS=true
TRUSTED_PROXY_IPS=<proxy-ip-1>,<proxy-ip-2>
```

**Correct troubleshooting instructions**:

| Symptom | Likely Cause | Resolution |
|---|---|---|
| `api` container restarts immediately | `DATABASE_URL` incorrect in `.env.production` | Verify `DATABASE_URL` matches `POSTGRES_DB`, `POSTGRES_USER`, and reachable `db` hostname |
| `db` container not healthy | PostgreSQL not started or `pg_isready` failing | `docker compose --env-file .env.production -f compose.production.yaml logs db`; check `pg_isready -U averisq_prod -d averisq_prod` manually inside the `db` container |
| `CORS` errors from frontend | `ALLOWED_ORIGINS` not matching Cloudflare origin | Update `ALLOWED_ORIGINS` in `.env.production` to `https://YOUR_CLOUDFLARE_PAGES.origin` |
| OAuth redirect loop | `GOOGLE_REDIRECT_URI` or `GITHUB_REDIRECT_URI` mismatch | Ensure both match `https://<backend-hostname>/api/v1/auth/oauth/<provider>/callback` |
| `401 Unauthorized` on API calls | Missing or invalid JWT token | Verify authentication flow; check `Authorization: Bearer <token>` header |
| `503 Service Unavailable` | `monitor_scheduler_enabled` or database connection | Ensure `MONITOR_SCHEDULER_ENABLED=true` and PostgreSQL is healthy |
| `rate limit exceeded` | Rate limiter active | Check `RATE_LIMIT_*_PER_MINUTE` values; expected for production traffic |
| `WebSocket disconnect` | `TRUST_PROXY_HEADERS` misconfigured | If behind reverse proxy, set `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS` to proxy IP (after verification) |
| `docker compose --env-file .env.production -f compose.production.yaml up` fails | Syntax error, missing env file, or env interpolation issue | `docker compose --env-file .env.production -f compose.production.yaml config --quiet` to validate |
| pg_dump permission denied | PostgreSQL user permissions | Verify `averisq_prod` user has `pg_dump` privileges; use correct `POSTGRES_USER` |
| Cloudflare Pages deploy fails | Build command or output directory incorrect | Verify: Build = `npm run build`, Output = `dist`, Root = `frontend` |

**Debugging commands** (avoid `docker exec <container> env`):

```bash
# View Compose config validation
docker compose --env-file .env.production -f compose.production.yaml config --quiet

# View service logs
docker compose --env-file .env.production -f compose.production.yaml logs api
docker compose --env-file .env.production -f compose.production.yaml logs db

# Inspect running containers
docker compose --env-file .env.production -f compose.production.yaml ps

# Execute commands in running containers (safe, no secret exposure)
docker exec -it <db_container> sh
docker exec -it <api_container> sh

# Check environment variables safely (via docker inspect)
docker inspect --format='{{range .Config.Env}}{{println .}}{{end}}' <container_name>
```

### Laptop Availability Limitations

**Important architecture note**:

The frontend hosted on Cloudflare Pages remains available while the laptop is off, because Cloudflare Pages is a global hosting platform. However:

- **Backend-dependent functionality** (API calls, WebSockets, OAuth callback completion, notifications) **requires** the laptop, Docker, PostgreSQL, and Tailscale to be running.
- If the laptop is off, users can view static content on Cloudflare Pages but cannot:
  - Create/modify monitors
  - Receive incident notifications
  - Use OAuth sign-in (callback cannot complete)
  - Access real-time data

**Workaround for always-available functionality**:
- Migrate backend to a cloud hosting service (AWS, GCP, Azure) if 24/7 availability is required
- This phase assumes the laptop is the primary host; always-on availability is a future phase goal

### OAuth Provider Configuration

**Google OAuth**:
1. Go to Google Cloud Console → APIs & Services → Credentials
2. Create OAuth 2.0 Client ID
3. Authorized redirect URI:
   `https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/api/v1/auth/oauth/google/callback`
4. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env.production`
5. Enable required APIs: Google+ API, People API (or newer equivalents)

**GitHub OAuth**:
1. Go to GitHub Developer Settings → OAuth Apps
2. Register a new OAuth App
3. Authorization callback URL:
   `https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/api/v1/auth/oauth/github/callback`
4. Set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in `.env.production`
5. Note: GitHub OAuth requires a valid website URL; use the Tailscale hostname or a placeholder

**OAuth will not work** until real provider credentials and matching callback settings are configured in `.env.production`. The OAuth flow is intentionally disabled in production until credentials are provisioned.

### Shutdown Procedure Summary

Use the canonical production command prefix for every command in this section:

`docker compose --env-file .env.production -f compose.production.yaml`

| Action | Command | Effect |
|---|---|---|
| Stop containers, keep data | `docker compose --env-file .env.production -f compose.production.yaml down` | Stops/removes containers and network; **keeps named volumes** (including production DB data). |
| Stop API only | `docker compose --env-file .env.production -f compose.production.yaml stop api` | Stops only the API container; DB remains running. |
| Pause all services | `docker compose --env-file .env.production -f compose.production.yaml pause` | Pauses running containers. |
| Unpause all services | `docker compose --env-file .env.production -f compose.production.yaml unpause` | Resumes paused containers. |
| Full restart (safe) | `docker compose --env-file .env.production -f compose.production.yaml down && docker compose --env-file .env.production -f compose.production.yaml up -d` | Stops then starts services; **keeps named volumes**. |

**Dangerous (not a normal shutdown/restart):**

```bash
# DANGEROUS: deletes named volumes (including production DB data)
docker compose --env-file .env.production -f compose.production.yaml down -v
```

### Configuration Files Created

| File | Purpose | Key contents |
|---|---|---|
| `.env.production` | Production environment variables | Secrets, database config, security settings, OAuth callbacks, Cloudflare placeholders |
| `compose.production.yaml` | Production Docker Compose | API (127.0.0.1:8000), db (no host port, 3 vars only), migrate (tools profile), production volume, bridge network |
| `docs/deployment-ubuntu-hybrid.md` | Deployment guide | Full architecture, procedures, security checklist, troubleshooting |

### Files NOT Modified (preservation rules respected)

- `compose.yaml` — development Compose file, unchanged
- `.env.docker.local` — development secrets, unchanged
- `.env.docker.example` — example template, unchanged
- `backend/.env.example` — example template, unchanged
- Backend application source code — unchanged
- Frontend source code — unchanged
- Migrations — unchanged
- Dockerfile — unchanged
- Existing database configuration — unchanged

### Unresolved Placeholders Requiring Attention

Before production startup, resolve these placeholders:

1. **`.env.production`**:
   - `YOUR_CLOUDFLARE_PAGES.origin` → Actual Cloudflare Pages domain
   - Backend hostname `rohit-ahire-aspire-a715-79g.tail36da8a.ts.net` → Verify with `tailscale ip`
   - `GOOGLE_CLIENT_ID` → Real Google OAuth client ID
   - `GOOGLE_CLIENT_SECRET` → Real Google OAuth client secret
   - `GITHUB_CLIENT_ID` → Real GitHub OAuth client ID
   - `GITHUB_CLIENT_SECRET` → Real GitHub OAuth client secret

2. **Cloudflare Pages**:
   - Repository: `Rohit-Ahire-22/averisq`
   - Branch: `main`
   - Root directory: `frontend`
   - Build command: `npm run build`
   - Output directory: `dist`
   - Environment variables: `VITE_API_BASE_URL` = `https://<hostname>/api`, `VITE_WS_BASE_URL` = `wss://<hostname>` (replace placeholders)

3. **Tailscale Funnel** (future phase):
   - Enable after security verification
   - Update `VITE_API_BASE_URL` and `VITE_WS_BASE_URL` to Funnel URLs
   - Tailscale must be running on laptop for backend functionality

4. **Reverse proxy (if needed)**:
   - `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS` configuration
   - HTTPS termination before setting `HSTS_ENABLED=true`

### Final Validation Checklist

Configuration validation (run before first startup):

```bash
# 1. Verify .env.production permissions
ls -la .env.production
# Expected: -rw------- (600)

# 2. Verify .env.production is ignored by Git
git check-ignore .env.production
# Expected: .env.production (if git-tracked and ignored)

# 3. Verify Compose config syntax
docker compose --env-file .env.production -f compose.production.yaml config --quiet
# Expected: exit code 0 (no errors)

# 4. Verify API port binding
# Expected: 127.0.0.1:8000:8000 (not 0.0.0.0:8000:8000)

# 5. Verify PostgreSQL has no host port
# Expected: No port mapping for db service in config output

# 6. Verify volume names differ
# Expected: averisq_production_postgres_data (prod) != averisq_postgres_data (dev)

# 7. Verify frontend build variables absent from .env.production
# Expected: No VITE_API_BASE_URL or VITE_WS_BASE_URL assignments (only documented as Cloudflare Pages config)

# 8. Verify database receives only its three required environment variables
# (Verify via `docker compose --env-file .env.production -f compose.production.yaml config` output or Compose file inspection)

# 9. Verify all services share the intended bridge network
# Expected: production_net network connects api, db, migrate

# 10. Verify reports and documentation contain no actual secret values
# Expected: grep -E "(password|secret|key)" returns only commented or documented references
```

**All validation checks should pass before any services are started.**

### End of Guide

This deployment guide covers the hybrid Cloudflare Pages + Docker + Tailscale architecture for Averisq. Follow the steps in order, resolve all placeholders, and verify each validation check before proceeding to the next phase.

**Safety reminder**: Never run `docker compose --env-file .env.production -f compose.production.yaml down -v` on production data without a verified backup. Always use `docker compose --env-file .env.production -f compose.production.yaml down` to stop containers while preserving volume data. Always distinguish production data (`averisq_production_` prefix) from development data.

---
