# System Architecture

This document describes Averisq's implemented architecture, component relationships, and core runtime workflows.

---

## 1. System Overview

Averisq consists of:

- **Frontend (`frontend/`)**: React 19 + Vite 8 + Tailwind CSS 4 single-page application. Communicates with the backend over REST (`/api/v1/*`) and WebSocket (`/api/v1/notifications/ws`).
- **Backend (`backend/`)**: FastAPI application running under Uvicorn with a lifespan-managed set of four process-local background workers:
  1. `MonitorScheduler` (`scheduler.py`)
  2. `ResultProcessingWorker` (`result_processing.py`)
  3. `NotificationDispatcher` (`notification_dispatcher.py`)
  4. `RetentionService` (`retention.py`)
- **Database**: PostgreSQL 16 (via SQLAlchemy 2.1 ORM and `psycopg` 3). Acts as the durable source of truth for monitors, results, durable work queues, incidents, notifications, rate-limit counters, daily rollups, and retention cursors.
- **External Monitoring Targets**: User-configured HTTP/HTTPS endpoints validated against SSRF policies (`url_safety.py`) before each check.
- **Authentication Providers**: Optional Google (OIDC ID token) and GitHub (OAuth 2.0 + email API) login flows.
- **Email Provider**: Pluggable email transport (`dry-run` default or `gmail_smtp` over STARTTLS for incident alerts and account email verification).
- **Docker Compose (`compose.yaml`)**: Provides an isolated backend development stack (`api`, `db`, and one-shot `migrate` under the `tools` profile).

> **Single-instance coordination note:** The scheduler, post-check worker, notification dispatcher, retention worker, WebSocket connection manager, and public status-page cache are process-local. Background DB work uses PostgreSQL row/advisory locks (`FOR UPDATE SKIP LOCKED`, `pg_advisory_xact_lock`, `pg_try_advisory_lock`), while WebSocket connections and the status-page cache are confined to one process.

---

## 2. Mermaid Diagrams

### 2.1 High-Level System Architecture

```mermaid
flowchart TB
    Browser["Browser / React SPA<br/>(Vite / Static Host)"]
    API["FastAPI Application<br/>(Uvicorn + Lifespan)"]
    WS["NotificationConnectionManager<br/>(In-process WebSocket Hub)"]
    Cache["Public Status Cache<br/>(In-process OrderedDict, max 512)"]
    Workers["Background Threads<br/>Scheduler | ResultProcessingWorker<br/>NotificationDispatcher | RetentionService"]
    PG[("PostgreSQL<br/>(App Data, Queues, Locks, Rate Limits)")]
    Targets["External HTTP/HTTPS Targets"]
    OAuth["Google OIDC / GitHub OAuth"]
    SMTP["Gmail SMTP (Optional)"]

    Browser -->|"REST /api/v1/*"| API
    Browser -->|"WS /api/v1/notifications/ws"| WS
    API --> Cache
    API --> PG
    API --> OAuth
    API --> SMTP
    Workers --> PG
    Workers --> Targets
    Workers --> SMTP
    Workers -->|"call_soon_threadsafe"| WS
```

### 2.2 Backend Component Relationships

```mermaid
flowchart LR
    subgraph Routers["API Layer (app/api)"]
        Health["health.py"]
        AuthR["auth.py / oauth.py / account.py"]
        MonitorR["monitors.py"]
        AnalyticsR["analytics.py"]
        IncidentR["incidents.py"]
        NotifR["notifications.py (REST + WS)"]
        StatusR["status_pages.py"]
    end

    subgraph Core["Core & Security (app/core)"]
        Config["config.py"]
        Sec["security.py (Argon2 + JWT)"]
        Mid["middleware.py"]
        UrlSafe["url_safety.py (SSRF)"]
        Quotas["quotas.py"]
        RL["rate_limit.py"]
    end

    subgraph Services["Services & Workers (app/services)"]
        Sched["scheduler.py"]
        Mon["monitoring.py"]
        RPW["result_processing.py"]
        Eval["incident_evaluator.py"]
        NotifD["notification_dispatcher.py / notification_delivery.py"]
        WSMgr["notification_websocket.py"]
        Ret["retention.py"]
        Ana["analytics_service.py"]
        SP["status_page_service.py"]
    end

    Routers --> Core
    Routers --> Services
    Sched --> Mon
    Mon --> UrlSafe
    RPW --> Eval
    Eval --> WSMgr
    NotifD --> WSMgr
    Ret --> Ana
    SP --> Ana
```

### 2.3 Monitoring & Checking Lifecycle

```mermaid
sequenceDiagram
    participant S as MonitorScheduler
    participant DB as PostgreSQL
    participant M as check_monitor
    participant U as url_safety
    participant T as Target Endpoint
    participant WS as WebSocket Hub

    S->>DB: Poll active due monitors (per-user fairness + FOR UPDATE SKIP LOCKED)
    DB-->>S: Claimed monitor IDs (next_check_at advanced, lease set)
    S->>M: Submit bounded task to ThreadPoolExecutor
    loop Heartbeat while check runs
        S->>DB: Extend claim_expires_at (statement/lock timeouts bounded)
    end
    M->>U: validate_and_pin_url(monitor.url)
    U-->>M: SafeTarget (pinned public IP, host_header, sni_hostname)
    M->>T: HTTP request to pinned IP (redirects disabled, max 64 KiB body)
    T-->>M: Response or network error
    M->>DB: Atomic commit: MonitorResult + MonitorResultProcessing(PENDING)
    M->>WS: Publish monitor.check.created
    S->>DB: Clear claim_claimed_at & claim_expires_at
```

### 2.4 Durable Result-Processing Workflow

```mermaid
stateDiagram-v2
    [*] --> PENDING: check_monitor atomic commit
    PENDING --> PROCESSING: Claimed by ResultProcessingWorker\n(attempt_count += 1, claim_expires_at set)
    PROCESSING --> COMPLETED: evaluate_completed_check succeeds
    PROCESSING --> PENDING: Transient error & attempt_count < max_attempts\n(exponential backoff next_attempt_at)
    PROCESSING --> FAILED: attempt_count >= max_attempts\n(terminal poison isolation)
    PROCESSING --> PROCESSING: Stale timeout exceeded -> reclaimed\n(if attempt_count < max_attempts)
    PROCESSING --> FAILED: Stale timeout exceeded & attempt_count >= max_attempts
```

### 2.5 Incident Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Healthy: New monitor
    Healthy --> OPEN: consecutive_failures >= failure_threshold\n(no existing OPEN incident)
    OPEN --> OPEN: Continued failures\n(uq_incidents_one_open_per_monitor)
    OPEN --> RESOLVED: consecutive_successes >= recovery_threshold
    RESOLVED --> OPEN: Subsequent failure streak >= failure_threshold\n(creates new Incident row)
```

### 2.6 Notification Delivery Workflow

```mermaid
stateDiagram-v2
    [*] --> PENDING: Created with Incident transition
    PENDING --> PROCESSING: Claimed (attempt_count += 1)
    PROCESSING --> DELIVERED: Provider accepted
    PROCESSING --> SKIPPED: Provider skipped (e.g., email unverified/disabled)
    PROCESSING --> FAILED: Retryable failure & attempt_count < max_attempts
    FAILED --> PROCESSING: next_retry_at <= now (attempt_count += 1)
    PROCESSING --> PERMANENT_FAILED: Non-retryable error OR attempt_count >= max_attempts
    PROCESSING --> PENDING: Stale timeout reclaim & attempt_count < max_attempts
    PROCESSING --> PERMANENT_FAILED: Stale timeout reclaim & attempt_count >= max_attempts
```

### 2.7 WebSocket Event Lifecycle

```mermaid
sequenceDiagram
    participant C as React Client
    participant API as /api/v1/notifications/ws
    participant Mgr as NotificationConnectionManager

    C->>API: Connect (Origin checked against ALLOWED_ORIGINS)
    API-->>C: Accept socket
    C->>API: {"type": "auth", "token": "<JWT>"} (within 5s)
    API->>API: Decode JWT & verify User exists in DB
    API->>Mgr: register(user_id, websocket, initial=[auth_ok])
    Mgr-->>C: {"type": "auth_ok"}
    loop Heartbeat (every NOTIFICATION_WS_PING_INTERVAL_SECONDS)
        Mgr-->>C: {"type": "ping"}
        C->>Mgr: {"type": "pong"}
    end
    Note over Mgr,C: Server pushes notification.*, monitor.*, incident.* via bounded asyncio.Queue
    C-->>Mgr: Disconnect or timeout -> close_connection (cancel tasks, drain queue)
```

### 2.8 Retention & Analytics Data Flow

```mermaid
flowchart LR
    Raw["monitor_results<br/>(Raw checks)"] -->|"Daily UTC rollup\n(only after cursor >= midnight)"| Daily["daily_monitor_stats<br/>(Aggregates + JSONB response_time_samples)"]
    Raw -->|"Deleted after retention_raw_results_days (7d)\nONLY IF cursor >= raw_delete_cutoff"| DeletedRaw["Deleted Raw Rows"]
    Daily -->|"Deleted after retention_daily_stats_days (30d)"| DeletedDaily["Deleted Rollups"]
    Raw -->|"24h / 7d queries"| Analytics["analytics_service.py"]
    Raw -->|"30d recent tail"| Analytics
    Daily -->|"30d historical days"| Analytics
```

---

## 3. Backend Architecture

The FastAPI backend (`backend/app/main.py`) separates concerns across four layers:

1. **Middleware & Exception Handling (`app/core/middleware.py`, `app/core/exceptions.py`)**:
   - `TrustedHostMiddleware` validates the `Host` header.
   - `CORSMiddleware` restricts cross-origin requests to `ALLOWED_ORIGINS` with `Authorization`, `Content-Type`, and `If-None-Match`.
   - `BodySizeLimitMiddleware` enforces `MAX_REQUEST_BODY_BYTES` (default 16 KiB) on both declared `Content-Length` and streamed request bodies, returning `413`.
   - `SecurityHeadersMiddleware` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, restrictive `Content-Security-Policy`, `Permissions-Policy`, and optional `Strict-Transport-Security`.
   - Global exception handlers convert `QuotaExceededError` to `409`, `RateLimitStoreUnavailableError` to `503` with `Retry-After`, and unhandled exceptions to sanitized `500` responses.
2. **API Layer (`app/api/`)**: Validates HTTP parameters and request bodies via Pydantic schemas, enforces auth (`deps.py`) and PostgreSQL-backed rate limits (`rate_limit.py`), delegates to services, and maps domain exceptions to HTTP status codes.
3. **Service & Worker Layer (`app/services/`)**: Encapsulates all database queries, transactions, advisory locks, SSRF validation, analytics SQL, public cache management, and background thread loops.
4. **Persistence Layer (`app/models/`, `app/db/`)**: Maps SQLAlchemy 2.1 models to PostgreSQL with explicit check constraints, partial unique indexes, and cascade rules.

### Application Lifespan

`lifespan(app)` in `backend/app/main.py`:
- Binds the running asyncio event loop to `notification_manager`.
- Conditionally starts `MonitorScheduler` (`MONITOR_SCHEDULER_ENABLED`), `ResultProcessingWorker` (`MONITOR_POST_CHECK_WORKER_ENABLED`), `NotificationDispatcher` (`NOTIFICATION_WORKER_ENABLED`), and `RetentionService` (`RETENTION_ENABLED`).
- Stores active instances on `app.state`.
- On shutdown (`finally`), closes all WebSocket connections (`notification_manager.close_all()`), stops each active background worker off the event loop via `asyncio.to_thread(...)`, logs whether `ResultProcessingWorker.stop()` completed or hit its 30s timeout, and clears `app.state`.

---

## 4. Frontend Architecture

The frontend (`frontend/src/`) is a client-rendered React 19 application built with Vite 8 and Tailwind CSS 4:

- **Entry & Routing (`main.jsx`, `App.jsx`, `routes/ProtectedRoute.jsx`)**:
  - `GuestRoute` redirects authenticated users from `/login` and `/register` to `/dashboard`.
  - `ProtectedRoute` redirects unauthenticated users to `/login` while preserving the intended path (`redirect_to`).
  - Public routes: `/` (`LandingPage`), `/oauth/callback` (`OAuthCallback`), `/status/:slug` (`PublicStatusPage`).
- **Context & Real-Time Layer (`src/context/`)**:
  - `AuthContext.jsx`: Manages the JWT stored in `localStorage` (`averisq_access_token`) and listens for `averisq:unauthorized` (`401`) events emitted by Axios.
  - `NotificationRealtimeContext.jsx`: Maintains one authenticated `NotificationWebSocketClient` per logged-in session, tracks connection state (`connecting`, `connected`, `reconnecting`, `offline`, `error`), exposes unread counts, and broadcasts normalized realtime events (`monitor.check.created`, `incident.*`, `monitor.*`, `notification.*`) to subscribed pages.
  - `NotificationToastContext.jsx`: Displays dismissible incident toast alerts across protected pages.
- **API Client (`src/api/`)**:
  - `axios.js` configures baseURL (`VITE_API_BASE_URL || '/api'`), attaches `Authorization: Bearer <token>`, formats Pydantic `422` validation errors and `429` `Retry-After` messages, and triggers logout on `401`.
  - `notificationsWebSocket.js` handles `auth` handshake, `ping`/`pong` heartbeats, exponential reconnect backoff (`1s` to `30s`), permanent auth close codes (`4400`, `4401`), and event deduplication.
- **UI States**: Pages distinguish loading skeletons, empty states (no monitors/incidents/notifications), actionable error states with retry, and analytics incompleteness/stale indicators (`data_complete`, `insufficient_history`, `is_stale`).
