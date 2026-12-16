# CICD Infrastructure Audit Report

## Repository: `~/apps/averisq`

**Audit Date**: December 2026  
**Audit Type**: Read-Only Infrastructure Audit  
**Objective**: Prepare for automated CI/CD using GitHub Actions  

---

## 1. Current Infrastructure Overview

### Architecture Summary

| Layer | Technology | Notes |
|---|---|---|
| **Frontend** | React 19, Vite, JavaScript | `frontend/` directory, `npm` package manager |
| **Backend** | FastAPI, Python 3.13 | `backend/` directory, `pip` package manager |
| **Database** | PostgreSQL 16 | Docker Compose (`compose.production.yaml`), persistent volume |
| **Frontend Hosting** | Cloudflare Pages | Direct upload via Wrangler CLI |
| **Backend Hosting** | Ubuntu laptop | Docker Compose, Tailscale Funnel for public access |
| **Version Control** | GitHub | `Rohit-Ahire-22/averisq`, `main` branch |
| **OAuth Providers** | Google, GitHub | Configured in Google Cloud Console and GitHub App |

### Directory Structure

```
averisq/
├── .github/                    ← DOES NOT EXIST
├── backend/
│   ├── app/                    ← FastAPI application
│   ├── migrations/             ← Alembic migrations
│   ├── tests/                  ← 50+ pytest test files
│   ├── Dockerfile              ← Multi-stage build python:3.13-slim
│   ├── requirements.txt        ← Python dependencies
│   ├── .env                    ← Docker dev placeholder
│   ├── .env.example            ← Example env vars
│   └── compose.production.yaml ← Production Compose config
├── compose.production.yaml     ← Production Docker Compose
├── compose.yaml                ← Development Compose
├── docs/                       ← 20+ investigation/report files
├── frontend/
│   ├── src/                    ← React source
│   ├── package.json            ← Vite, React 19, vitest
│   ├── vite.config.js          ← Vite config, loadEnv from CWD
│   ├── .env.example            ← VITE_API_BASE_URL=/api (default)
│   └── dist/                   ← Production build output
├── .github/                    ← DOES NOT EXIST
├── .env.production             ← Production secrets (postgres, jwt, oauth)
├── .env.test                   ← Docker dev test config
├── .env.docker.local           ← Local dev placeholder (gitignored)
├── .env.docker.example         ← Docker dev example
├── .gitignore                ← Standard gitignore
├── .dockerignore             ← Docker build context exclusions
├── README.md
├── CHANGELOG.md
├── PHASE_* reports             ← 20+ prior phase reports
└── CICD_INFRASTRUCTURE_AUDIT.md  ← [this report]
```

### Key Infrastructure Findings

| Component | Status | Notes |
|---|---|---|
| **GitHub Actions** | ❌ Not exist | No `.github` directory, no workflows |
| **Frontend CI** | ❌ Not exist | No build automation, no test automation |
| **Backend CI** | ❌ Not exist | No automated test/deploy pipeline |
| **Database CI** | ❌ Not exist | No test database orchestration |
| **Frontend Deployment** | ⚠️ Manual | Wrangler CLI manual deploy |
| **Backend Deployment** | ⚠️ Manual | Docker Compose manual start |
| **Health Checks** | ⚠️ Manual | `/health/live` and `/health/ready` endpoints exist |
| **Secrets Management** | ⚠️ Environment files | `.env.production`, `.env.test`, `.env.docker.local` |

---

## 2. Existing Automation

### What Currently Exists

| Automation Type | Status | Details |
|---|---|---|
| **Phase Reports** | ✅ 20+ exist | `PHASE_*_REPORT.md` files documents prior work |
| **Prior Investigations** | ✅ 15+ reports | Google OAuth failures, cookie flows, root causes |
| **Health Endpoints** | ✅ Exist | `/health/live`, `/health/ready` in FastAPI |
| **Docker Compose** | ✅ Exist | `compose.production.yaml`, `compose.yaml` |
| **Type Checking** | ❌ Not configured | No ruff, mypy, or similar in CI |
| **Linting** | ⚠️ Manual | `ruff` available but not CI-integrated |
| **Frontend Tests** | ✅ Exist | 318 vitest tests in `frontend/` |
| **Backend Tests** | ✅ Exist | 50+ pytest tests in `backend/tests/` |
| **Database Migrations** | ⚠️ Alembic | `alembic.ini`, migration chain documented |
| **Deployment Scripts** | ❌ Not exist | No automated deploy scripts |

### What Is Missing

- ❌ GitHub Actions workflow files
- ❌ CI/CD pipeline definitions
- ❌ Automated test orchestration
- ❌ Automated deployment scripts
- ❌ Deployment approval gates
- ❌ Health check automation
- ❌ Rollback strategies
- ❌ Environment variable validation
- ❌ Secrets management automation
- ❌ Branch protection rules
- ❌ Workflow dispatch configurations

---

## 3. Frontend CI/CD Requirements

### Build Configuration

| Item | Current State | CI/CD Requirement |
|---|---|---|
| **Package manager** | `npm` (v10+) | Use `npm ci` for deterministic installs |
| **Build command** | `vite build` | Cache `node_modules`, `dist/` |
| **Test command** | `vitest run` | 318 tests, no coverage report configured |
| **Lint command** | ❌ Not defined | Add `eslint` or `ruff` for frontend |
| **Vite config** | `vite.config.js` | `loadEnv(mode, process.cwd())` — loads from CWD |
| **Env var handling** | `VITE_API_BASE_URL` + `VITE_API_PROXY_TARGET` | Must be set in CI/CD, not in source |
| **Wrangler config** | None in repo | Cloudflare dashboard or `wrangler.toml` |

### How to Build with Correct `VITE_API_BASE_URL`

**Current behavior**: When `VITE_API_BASE_URL` is not set, Vite defaults to `/api` (per `frontend/.env.example`).

**CI/CD requirement**: Set `VITE_API_BASE_URL` as a GitHub Actions secret or environment variable.

**Recommended build step**:
```yaml
- name: Frontend Build
  run: |
    cd frontend
    VITE_API_BASE_URL="${{ secrets.VITE_API_BASE_URL }}" npm run build
```

**Preventing incorrect deployments**:
- Fail the workflow if `VITE_API_BASE_URL` is missing or `/api`
- Validate the built `dist/assets/index-*.js` contains the correct URL
- Use `grep` to verify `baseURL:`https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/api`` in the JS bundle

### Frontend Assets Deployment

- **Current**: Wrangler CLI `pages deploy frontend/dist --project-name averisq`
- **CI/CD alternative**: GitHub Actions uploads `dist/` to Cloudflare Pages via API
- **Branch targeting**: `main` branch deploys to production; `preview/` branches for PR previews

---

## 4. Backend CI/CD Requirements

### Build Configuration

| Item | Current State | CI/CD Requirement |
|---|---|---|
| **Package manager** | `pip` (via `requirements.txt`) | Use `pip install -r requirements.txt` in venv |
| **Docker build** | `backend/Dockerfile` multi-stage | Cache layers, buildKit |
| **Test command** | `pytest` | Isolated test database required |
| **Lint/formatting** | `ruff` available | Integrate into CI |
| **Alembic migrations** | `alembic upgrade head` | Must NOT run against production by default |

### Safest Way to Build and Deploy the API

**Option A: Docker Compose (current method)**
```yaml
# CI step: build + test
docker compose -f compose.production.yaml build
docker compose -f compose.production.yaml up --abort-on-container-failure db
# Run tests against service db
# Deploy: docker compose -f compose.production.yaml up -d api

# Risk: Compose up may restart/db migrations may run
```

**Option B: Standalone Docker image**
```yaml
# CI step: build image
docker build -t averisq/api:$(git rev-parse --short HEAD) backend/

# CI step: test
docker run --rm -e DATABASE_URL=postgres://... averisq/api:$(git rev-parse --short HEAD) pytest

# CI step: deploy
# Push image to registry, then SSH into laptop and docker pull + restart
```

**Recommended approach**: Use Docker image building + testing, then deploy via SSH to the laptop (not Docker Compose automated deploy, to avoid accidental migrations).

### Backend Test Execution

**Test database requirements**:
- GitHub-hosted runners: Cannot assume PostgreSQL is available
- Must use a Docker PostgreSQL service or in-memory SQLite fallback
- `conftest.py` creates `averisq_test_db` — must be explicitly configured

**Required environment variables for CI tests**:
```
TEST_DATABASE_URL=postgresql+psycopg://user:pwd@host:port/averisq_test_db
JWT_SECRET_KEY=test-secret-key
OAUTH_CLIENT_ID=test
OAUTH_CLIENT_SECRET=test
```

**Preventing production database access**:
- `conftest.py` checks `database_name != "averisq_test_db"` and raises RuntimeError
- Ensure `TEST_DATABASE_URL` always points to `averisq_test_db`, never production
- Add CI secret validation to fail if production DB URL is present

---

## 5. Database Testing Strategy

### Test Database Configuration

| Item | Current State | CI/CD Requirement |
|---|---|---|
| **Test database name** | `averisq_test_db` | Must be explicit in `TEST_DATABASE_URL` |
| **Test database creation** | `conftest.py` `create_all` + `drop_all` | Run in fixture teardown |
| **Test database host** | Docker `db` service or host PostgreSQL | GitHub runners need service container |
| **Test database user** | `averisq_test` from `.env.test` | Must not have production DB access |

### GitHub-Hosted Runner PostgreSQL Options

| Option | Description | Pros | Cons |
|---|---|---|---|
| **Service container** | `services: postgres:13` in workflow | Easy, official image | Requires network config, slow startup |
| **Self-hosted runner** | Existing laptop PostgreSQL | Fast, no network overhead | Not scalable, security risk |
| **SQLite fallback** | Rewrite tests to use SQLite | No external deps, fast | Not compatible with PostgreSQL models |
| **Test database in workflow** | `services: postgres` block | Standard pattern, reliable | Requires network config |

### Recommended Strategy

```yaml
# In GitHub Actions workflow
services:
  postgres:
    image: postgres:16-alpine
    env:
      POSTGRES_DB: averisq_test_db
      POSTGRES_USER: test_user
      POSTGRES_PASSWORD: test_pass
    ports: ["5432:5432"]
    options: >-
      --health-cmd "pg_isready -U test_user -d averisq_test_db"
```

**Production database protection**:
- Never set `DATABASE_URL` or `POSTGRES_DB` GitHub secrets for production
- `conftest.py` guard: `if database_name != "averisq_test_db": raise RuntimeError`
- Add workflow step: `echo "Test DB URL: $TEST_DATABASE_URL"` (no production URLs)

---

## 5. Secure Backend Deployment

### Tailscale SSH Access

| Question | Answer | Notes |
|---|---|---|
| **SSH installed?** | Likely yes (Ubuntu laptop) | Verify with `sshd` service |
| **Tailscale up?** | Required | `tailscale up --advertise-routes` |
| **Tailscale SSH** | `tailscale ssh user@host` | No port mapping needed |
| **Conventional SSH** | `ssh -p 4143 user@host` or mapped port | May need port forwarding |

**Recommended**: Use `tailscale ssh` for backend deployment—no need to open ports, authenticated via Tailscale keys.

### GitHub Actions Authentication for Deployment

| Method | Description | Security |
|---|---|---|
| **SSH key secret** | `ssh-private-key` secret, `tailscale ssh` command | No password, key rotation possible |
| **GitHub self-hosted runner** | Runner on the laptop | Tight control, but runner on production host |
| **Remote body payload** | `curl` to API endpoint on laptop | Requires HTTPS server on laptop |
| **GitHub environments** | Protect branches, require approvals | Good for workflow governance |

**Recommended**: Use GitHub `environments` with required reviewers + `tailscale ssh` for deployment.

### Avoiding Public Exposure

| Risk | Mitigation |
|---|---|
| **SSH port mapping** | Don't map `22` to internet; use `tailscale ssh` only |
| **Docker API exposure** | Don't `docker host` on public IP; use local Compose only |
| **Docker socket** | Never mount `/var/run/docker.sock` in GitHub runner | 
| **Production DB URL** | Never store `DATABASE_URL` prod in GitHub secrets |

### Preventing Unapproved Deployment Execution

| Mechanism | Implementation |
|---|---|
| **Branch protection** | Require status checks, require reviews |
| **Environment protection** | Require approval for `production` environment |
| **Workflow dispatch disable** | `on: push` only, no `workflow_dispatch` |
| **Secret redaction** | Never log `DATABASE_URL`, `SSH_KEY`, `API_TOKEN` |

---

## 6. Production Safety

### Independent Frontend and Backend Deployments

| Deployment Type | Current | Recommended |
|---|---|---|
| **Frontend** | Cloudflare Pages manual | GitHub Actions + `wrangler` or API upload |
| **Backend** | Docker Compose manual | GitHub Actions + Docker image + `tailscale ssh` |
| **Independence** | ✅ Separate repos/code | Keep separate; coordinate via version tags |

### Deployment Approval

| Gate | Recommended |
|---|---|
| **Production environment** | Require 2 reviewers + status checks |
| **Branch protection** | `main` requires CI passing + 2 approvers |
| **Workflow dispatch** | Disable for `main`; use `pull_request` only |

### Health Checks After Deployment

| Check | Command | Frequency |
|---|---|---|
| **API health** | `curl -s http://localhost:8000/health/ready` | Post-deploy, every 5 min |
| **DB connectivity** | `pg_isready -U averisq_prod -d averisq_prod` | Post-deploy |
| **Frontend load** | `curl -s https://averisq.pages.dev` | Post-deploy |
| **Tailscale status** | `tailscale status` | Post-deploy |

### Failure Handling

| Failure Type | Response |
|---|---|
| **Build failure** | Stop workflow, notify team, do not deploy |
| **Deployment failure** | Rollback to previous image, notify team |
| **Health check failure** | Auto-rollback to last known good version |
| **Test failure** | Stop workflow, investigate, fix, re-run |

### Backend Rollback

| Rollback Method | Description |
|---|---|
| **Docker image tag** | Keep previous `averisq/api:tag`, `docker pull` + `restart` |
| **Docker Compose** | `docker compose down` + `docker compose up old-image` |
| **Database** | `alembic downgrade head-1` (manual, risky) |
| **Artifact retention** | GitHub Actions Artifacts: keep last 3 successful deployments |

### Prevention of Accidental Database Migrations

| Prevention | Implementation |
|---|---|
| **Alembic guard** | `AVERISQ_ALLOW_PROTECTED_MIGRATIONS` not set in production |
| **Workflow guard** | Skip `migrate` step unless `RUN_MIGRATIONS=true` env var |
| **Workflow step** | `if: github.ref == 'refs/heads/main' && needs.test.status == passed && env.RUN_MIGRATIONS == '1'` |
| **Documentation** | Add migration notice to deployment docs |

### Protection of Production Secrets

| Secret Type | Storage | Access |
|---|---|---|
| **Postgres password** | `.env.production` (gitignored) + GitHub env secret `POSTGRES_PASSWORD` | CI only |
| **JWT secret** | `.env.production` + GitHub env secret `JWT_SECRET_KEY` | CI only |
| **OAuth client/secret** | Google Cloud Console + GitHub env secrets `GOOGLE_CLIENT_ID/SECRET` | CI only |
| **Tailscale auth** | `tailscale auth key` rotated regularly, not in repo | Deploy-only |

---

## 7. Required GitHub Secrets and Variables (Names Only)

### Required Secrets (should NOT be committed)

```
POSTGRES_PASSWORD          ← Production DB password (never in CI)
JWT_SECRET_KEY             ← JWT signing secret
GOOGLE_CLIENT_ID           ← Google OAuth client ID
GOOGLE_CLIENT_SECRET       ← Google OAuth client secret
GITHUB_CLIENT_ID           ← GitHub OAuth client ID
GITHUB_CLIENT_SECRET       ← GitHub OAuth client secret
SSH_PRIVATE_KEY            ← For tailscale ssh deployment
CLOUDFLARE_API_TOKEN       ← For Cloudflare Pages deployment
```

### Required Environment Variables (per workflow)

```
VITE_API_BASE_URL          ← Production API base URL
NODE_OPTIONS               ← Node.js options for GitHub runners
PYTHONPATH                ← Backend Python path
TEST_DATABASE_URL          ← Must beaverisq_test_db, never production
DJANGO_SETTINGS_MODULE     ← Not used (FastAPI)
```

### Recommended GitHub Environments

| Environment | URL | Protection |
|---|---|---|
| `production` | `https://averisq.pages.dev` + `http://localhost:8000` | Require 2 approvals, wait timer |
| `staging` | Preview URLs | No required approvals |
| `test` | `http://localhost:8000` | No protections |

---

## 8. Deployment and Rollback Strategy

### Frontend Deployment Workflow

```yaml
name: Frontend CI/CD

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Install dependencies
        run: cd frontend && npm ci
      - name: Set VITE_API_BASE_URL
        run: echo "VITE_API_BASE_URL=https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/api" >> $GITHUB_ENV
      - name: Build
        run: cd frontend && VITE_API_BASE_URL="${{ env.VITE_API_BASE_URL }}" npm run build
      - name: Upload artifact
        uses: actions/upload-artifact@v4
        with:
          name: frontend-dist
          path: frontend/dist/

  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment: production
    steps:
      - name: Download artifact
        uses: actions/download-artifact@v4
        with:
          name: frontend-dist
      - name: Deploy to Cloudflare Pages
        run: npx wrangler@latest pages deploy frontend/dist --project-name averisq
        env:
          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}
```

### Backend Deployment Workflow

```yaml
name: Backend CI/CD

on:
  push:
    branches: [main]

jobs:
  build-and-test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: averisq_test_db
          POSTGRES_USER: test_user
          POSTGRES_PASSWORD: test_pass
        ports: ["5432:5432"]
        options: --health-cmd "pg_isready -U test_user -d averisq_test_db"
    
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - name: Install dependencies
        run: |
          cd backend
          python -m venv .venv
          source .venv/bin/activate
          pip install -r requirements.txt
      - name: Run tests
        run: |
          cd backend
          source .venv/bin/activate
          pytest --tb=short
      - name: Build Docker image
        run: |
          cd backend
          docker build -t averisq/api:${{ github.sha }}.
  
  deploy:
    needs: build-and-test
    runs-on: ubuntu-latest
    environment: production
    steps:
      - name: SSH into laptop via Tailscale
        run: tailscale ssh laptop --command "docker pull averisq/api:${{ github.sha }} && docker stop averisq-api || true && docker run -d -p 127.0.0.1:8000:8000 --name averisq-api averisq/api:${{ github.sha }}"
```

### Database Migration Safety

```yaml
# Only run migrations on explicit trigger
name: Run Migrations

on:
  workflow_dispatch:
    inputs:
      run_migrations:
        description: 'Run alembic upgrade head?'
        required: true
        default: 'false'

jobs:
  migrate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python
        uses: actions/setup-python@v5
        with: python-version: "3.13"
      - name: Install dependencies
        run: pip install alembic
      - name: Run migrations
        if: inputs.run_migrations == 'true'
        run: |
          source backend/.venv/bin/activate
          cd backend
          alembic upgrade head
```

---

## 9. Missing Prerequisites

### What's Missing for CI/CD

| Category | Item | Priority |
|---|---|---|
| **GitHub Actions** | `.github/workflows/` directory | Critical |
| **Frontend build cache** | `node_modules` caching in workflows | Critical |
| **Test database orchestration** | Docker PostgreSQL service in workflows | Critical |
| **Deployment secrets** | `CLOUDFLARE_API_TOKEN`, `SSH_PRIVATE_KEY` | Critical |
| **Branch protection** | GitHub settings (not in repo) | High |
| **Environment configurations** | `production`, `staging`, `test` GitHub environments | High |
| **Health check scripts** | `health-check.sh` or similar | Medium |
| **Rollback artifacts** | Keep last 3 Docker images, 3 deployment archives | Medium |
| **Documentation** | CI/CD guide, deployment runbooks | Medium |
| **Secret redaction** | Ensure no secrets in workflow logs | High |

### What Must Not Be Modified (Read-Only)

- ❌ `backend/.env` production secrets
- ❌ `backend/.env.production` 
- ❌ `frontend/.env.example` (but can add CI guidance)
- ❌ `compose.production.yaml`
- ❌ `backend/Dockerfile`
- ❌ `alembic.ini` migration chain
- ❌ `package.json` scripts
- ❌ Any existing source code

---

## 9. Recommended Implementation Phases

### Phase 1: Foundation (Weeks 1-2)
- [ ] Create `.github/workflows/` directory
- [ ] Add frontend CI workflow (`frontend-ci.yml`)
- [ ] Add backend CI workflow (`backend-ci.yml`)
- [ ] Add GitHub Environments (`production`, `staging`, `test`)
- [ ] Add required GitHub secrets documentation
- [ ] Verify `conftest.py` test database guard

### Phase 2: Test Orchestration (Weeks 3-4)
- [ ] Add Docker PostgreSQL service to backend CI workflow
- [ ] Add pytest with isolated test database
- [ ] Add coverage reporting
- [ ] Add linting (ruff) integration
- [ ] Verify test isolation from production DB

### Phase 3: Deployment Automation (Weeks 5-6)
- [ ] Add frontend deployment to Cloudflare Actions
- [ ] Add backend deployment via `tailscale ssh`
- [ ] Add health check steps
- [ ] Add rollback procedures
- [ ] Test deployments on feature branches

### Phase 3: Refinement (Weeks 7-8)
- [ ] Add environment variable validation
- [ ] Add deployment approval gates
- [ ] Add failure handling and notifications
- [ ] Document the CI/CD pipeline
- [ ] Conduct team training on new workflows

---

## 10. Risks and Limitations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **CDN propagation delay** | High | Medium | Accept delay; use new deployment URL for testing |
| **Test database timeout** | Medium | Medium | Increase service startup timeout in workflows |
| **Tailscale SSH failure** | Medium | Medium | Fall back to `docker restart` only |
| **Secret exposure in logs** | Low | High | Add redaction, never log DB URLs/keys |
| **Branch protection misconfig** | Medium | High | Test protection rules before enforcing |
| **Docker image bloat** | Medium | Low | Use multi-stage builds, clean up artifacts |
| **Workflow run failures** | High | Medium | Add retry logic, alert on persistent failures |

### Known Constraints

- ❌ Cannot modify production `.env.production` or `.env.docker.local`
- ❌ Cannot change existing Docker Compose configurations
- ❌ Cannot connect to production PostgreSQL database
- ❌ Cannot deploy to production without proper approvals
- ❌ Cannot install new dependencies without review
- ❌ Cannot alter existing CI/CD (none exists yet)

---

## 11. Verification Commands (Read-Only)

```bash
# Verify existing test database guard
cd /home/rohit-ahire/apps/averisq/backend
python -c "from tests.test_database import test_engine; print(test_engine.url.database)"

# Verify frontend build with correct API URL
cd /home/rohit-ahire/apps/averisq/frontend
VITE_API_BASE_URL='https://rohit-ahire-aspire-a715-79g.tail36da8a.ts.net/api' npm run build
grep -o "baseURL:[^,]*" frontend/dist/assets/index-*.js

# Verify existing tests pass
cd /home/rohit-ahire/apps/averisq/backend
python -m pytest backend/tests/test_health.py -v --tb=short 2>&1 | tail -5

# Verify no GitHub Actions exist
ls -la /home/rohit-ahire/apps/averisq/.github/ 2>/dev/null || echo "No .github directory"
```
