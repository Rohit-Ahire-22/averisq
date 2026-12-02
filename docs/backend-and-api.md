# Backend Guide & API Reference

This document combines the Averisq backend module guide and the complete HTTP/WebSocket API reference, verified against `backend/app/`.

---

## Part 1 — Backend Structure & Modules

### 1.1 Directory Layout

```text
backend/
├── app/
│   ├── api/            # FastAPI routers & dependencies (auth, oauth, account, monitors, analytics, incidents, notifications, status_pages, health)
│   ├── core/           # Settings, security (Argon2/JWT), middleware, exceptions, quotas, SSRF url_safety, logging
│   ├── db/             # SQLAlchemy Base, engine, SessionLocal, get_db, readiness check
│   ├── models/         # SQLAlchemy ORM models
│   ├── schemas/        # Pydantic v2 request/response and realtime WebSocket schemas
│   ├── services/       # Business logic, scheduler, durable queue worker, evaluator, dispatcher, analytics, retention, rate limits, status pages
│   └── main.py         # FastAPI app construction, middleware registration, lifespan & worker factories
├── migrations/         # Alembic env.py (with sentinel_db guard) and versioned migrations
├── tests/              # Pytest suite (with averisq_test_db guard & disabled background workers)
├── alembic.ini
├── Dockerfile
└── requirements.txt
```

*(Note: Empty `app/` and `migrations/` directories and a duplicate `alembic.ini` at the repository root are unused leftovers; the active backend application and migrations live exclusively under `backend/`.)*

### 1.2 Core Infrastructure (`app/core/` & `app/db/`)

| Module | Responsibility | Key Symbols & Invariants |
|---|---|---|
| `core/config.py` | Pydantic `Settings` loaded from `backend/.env` or environment | Validates ordering invariants (`min <= default <= max` interval, `max_active <= max_monitors`, `claim_lease > check_deadline`, `warning < high < critical` storage thresholds). |
| `core/security.py` | Password hashing & JWT creation/validation | `pwdlib.PasswordHash.recommended()` (Argon2) and `PyJWT` (`HS256` default). `decode_access_token` requires `sub`, `iat`, `exp` and parses `UUID(sub)`. |
| `core/middleware.py` | HTTP perimeter hardening | `TrustedHostMiddleware`, `CORSMiddleware`, `BodySizeLimitMiddleware` (`MAX_REQUEST_BODY_BYTES`, 413), `SecurityHeadersMiddleware`. |
| `core/exceptions.py` | Global exception handlers | `QuotaExceededError` → `409`, `RateLimitStoreUnavailableError` → `503` + `Retry-After`, unhandled `Exception` → sanitized `500`. |
| `core/quotas.py` | Per-user resource quota serialization | `lock_user_quota(db, user_id, resource)` acquires `pg_advisory_xact_lock(hashtext(...))` before checking user quotas. |
| `core/url_safety.py` | SSRF prevention & DNS pinning | `validate_and_pin_url(url)` enforces `http`/`https`, default ports only (80/443), no embedded credentials, 5s DNS timeout, rejects non-global/private/loopback/link-local/metadata IPs, and pins HTTP requests to the checked IP while preserving `Host` and TLS SNI. |
| `core/logging.py` | Logging setup | `configure_logging()` configures console logging in `lifespan()`. |
| `db/database.py` | Engine & session management | Creates `engine` (`pool_pre_ping=True`) and `SessionLocal`; provides `get_db()` and `check_database_connectivity()` (`SELECT 1`). |

### 1.3 Service Modules Reference

| Service Module | Primary Functions / Classes | Called By | Reads / Writes | Key Invariants & Failure Handling |
|---|---|---|---|---|
| `services/auth.py` | `register_user`, `authenticate_user` | `api/auth.py` | `users`, `user_email_preferences` | Normalizes email, checks uniqueness (`409`), hashes password with Argon2, creates default preferences. |
| `services/oauth.py` | `create_authorization_url`, `complete_oauth_callback`, `consume_exchange_code` | `api/oauth.py` | `oauth_auth_states`, `oauth_exchange_codes`, `oauth_accounts`, `users` | Verifies cookie + DB state (`UPDATE ... WHERE used_at IS NULL`), validates Google OIDC ID token or GitHub verified email, never auto-merges password accounts by email, issues hashed one-time exchange code. |
| `services/email_verification.py`, `email_preferences.py` | `request_verification`, `verify_token`, `get_or_create_preferences`, `update_preferences`, `is_email_eligible` | `api/account.py`, `email_notification_provider.py` | `email_verification_tokens`, `users`, `user_email_preferences` | Stores SHA-256 `token_hash`, enforces resend cooldown, returns generic `202`. Email alerts require `email_verified=True`, `master_enabled=True`, and event toggle enabled. |
| `services/monitor_service.py` | `create_monitor_service`, `update_monitor_service`, `delete_monitor_service` | `api/monitors.py` | `monitors` | Validates URL via `validate_and_pin_url`, enforces quotas under advisory lock, invalidates status cache, publishes `monitor.*` WebSocket events. |
| `services/monitoring.py` | `check_monitor` | `MonitorScheduler` | `monitors`, `monitor_results`, `monitor_result_processing` | Re-validates URL at check time (blocks redirects, caps body at `MONITOR_MAX_RESPONSE_BYTES`). Atomically commits `MonitorResult` + `MonitorResultProcessing(PENDING)`, invalidates status cache, publishes `monitor.check.created`. |
| `services/scheduler.py` | `MonitorScheduler`, `claim_due_monitors` | `main.py` lifespan | `monitors` | Per-user fair ranking + `FOR UPDATE SKIP LOCKED`, grid-anchored `next_check_at`, lease heartbeat with bounded timeouts. Production `post_check_hook` is `_durable_queue_owns_post_check` (no-op). |
| `services/result_processing.py` | `ResultProcessingWorker`, `process_available_result_processing`, `claim_due_result_processing` | `main.py` lifespan | `monitor_result_processing` | Claims `PENDING` or stale `PROCESSING` rows (`FOR UPDATE SKIP LOCKED`), increments `attempt_count`, invokes `evaluate_completed_check`. Backoff on transient failure; terminal `FAILED` at `max_attempts`. `stop()` joins up to 30s and returns `bool`. |
| `services/incident_evaluator.py` | `evaluate_completed_check` | `result_processing.py` | `monitors`, `monitor_results`, `incidents`, `notification_events`, `notification_deliveries`, `monitor_result_processing` | Acquires `pg_advisory_xact_lock` per monitor, skips `<=` watermark, updates incident/notification/watermark/work-item atomically, then publishes WebSocket events post-commit. |
| `services/notification_delivery.py` & `notification_dispatcher.py` | `NotificationDispatcher`, `claim_due_deliveries`, `reclaim_stale_processing`, `process_delivery` | `main.py` lifespan | `notification_deliveries`, `notification_events`, `users`, `user_email_preferences` | Increments `attempt_count` once per claim. `reclaim_stale_processing` marks stale `PROCESSING` rows at `attempt_count >= max_attempts` as `PERMANENT_FAILED`; below limit resets to `PENDING`. Sanitizes error messages. |
| `services/notification_websocket.py` | `NotificationConnectionManager`, `notification_manager` | `api/notifications.py`, `main.py`, services | In-memory connection registry | Per-user (`10`) and global (`200`) caps, bounded `asyncio.Queue` (`32`), `25s` heartbeat pings, duplicate registration guard, deterministic `close_all()`. |
| `services/analytics_service.py` | `get_dashboard_analytics_service`, `get_monitor_analytics_service`, `get_recent_checks_service` | `api/analytics.py`, `status_page_service.py` | `monitors`, `monitor_results`, `daily_monitor_stats`, `incidents`, `retention_state` | Raw queries for `24h`/`7d`, hybrid `daily_monitor_stats` + raw tail for `30d`. Preserves fractional means and marks `data_complete=False` if samples are incomplete. |
| `services/retention.py` | `RetentionService`, `run_retention`, `rollup_daily_stats` | `main.py` lifespan | `monitor_results`, `daily_monitor_stats`, `incidents`, `notification_events`, `rate_limit_counters`, `retention_state` | Acquires `pg_try_advisory_lock`. Rolls up completed UTC days before deleting raw rows up to `cursor`. Protected by DB insert-guard trigger. |
| `services/status_page_service.py` | `build_public_status_page_service`, `invalidate_public_status_page_cache*` | `api/status_pages.py`, `monitors.py`, `monitoring.py` | `status_pages`, `status_page_monitors`, `monitors`, `incidents`, `monitor_results` | Process-local `OrderedDict` cache (max 512) with TTL `min(30, max(0, STATUS_PAGE_CACHE_TTL_SECONDS))`, SHA-256 ETag, explicit `is_stale`. |
| `services/rate_limit.py` | `consume_rate_limit`, `enforce_ip_rate_limit`, `enforce_current_user_rate_limit` | All API routers | `rate_limit_counters` | PostgreSQL atomic fixed-window upsert (`ON CONFLICT DO UPDATE`). Fails closed (`503`) if DB store is unavailable. |

### 1.4 Configuration Variables (`app/core/config.py`)

- **Core & Auth**: `DATABASE_URL` (required), `JWT_SECRET_KEY` (required), `JWT_ALGORITHM` (`HS256`), `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (`30`).
- **Scheduler**: `MONITOR_SCHEDULER_ENABLED` (`true`), `MONITOR_SCHEDULER_POLL_INTERVAL_SECONDS` (`5.0`), `MONITOR_SCHEDULER_MAX_CONCURRENT_CHECKS` (`4`), `MONITOR_SCHEDULER_MAX_QUEUED_CHECKS` (`8`), `MONITOR_SCHEDULER_CHECK_DEADLINE_SECONDS` (`30.0`), `MONITOR_SCHEDULER_CLAIM_LEASE_SECONDS` (`90.0`), heartbeat timeouts (`5.0`s statement / `1.0`s lock / `2.0`s pool).
- **Post-Check Worker**: `MONITOR_POST_CHECK_WORKER_ENABLED` (`true`), `MONITOR_POST_CHECK_POLL_INTERVAL_SECONDS` (`5.0`), `MONITOR_POST_CHECK_BATCH_SIZE` (`10`), `MONITOR_POST_CHECK_MAX_ATTEMPTS` (`5`), `MONITOR_POST_CHECK_RETRY_BASE_SECONDS` (`2.0`), `MONITOR_POST_CHECK_RETRY_MAX_SECONDS` (`300.0`), `MONITOR_POST_CHECK_PROCESSING_TIMEOUT_SECONDS` (`120.0`).
- **HTTP & SSRF**: `MONITOR_HTTP_TIMEOUT_SECONDS` (`10.0`), connect/read/write/pool timeouts (`5/10/5/5`), `MONITOR_MAX_RESPONSE_BYTES` (`65536`), `MONITOR_DNS_TIMEOUT_SECONDS` (`5.0`), `MONITOR_REDIRECT_POLICY` (`disabled`), `MONITOR_PRIVATE_TARGET_POLICY` (`block`).
- **Quotas & Limits**: `MAX_MONITORS_PER_USER` (`5`), `MAX_ACTIVE_MONITORS_PER_USER` (`2`), `MONITOR_DEFAULT_INTERVAL_SECONDS` (`300`), `MONITOR_MIN_INTERVAL_SECONDS` (`60`), `MONITOR_MAX_INTERVAL_SECONDS` (`3600`), `MONITOR_MAX_TIMEOUT_SECONDS` (`15`), `MONITOR_MAX_REQUEST_HEADERS` (`10`), `MONITOR_HEADER_NAME_MAX_LENGTH` (`64`), `MONITOR_HEADER_VALUE_MAX_LENGTH` (`512`), `MONITOR_MAX_REQUEST_BODY_BYTES` (`4096`), `MAX_STATUS_PAGES_PER_USER` (`2`), `MAX_MONITORS_PER_STATUS_PAGE` (`5`), `HISTORY_DEFAULT_LIMIT` (`20`), `HISTORY_MAX_LIMIT` (`50`), `MAX_REQUEST_BODY_BYTES` (`16384`).
- **Notifications & Email**: `NOTIFICATION_WORKER_ENABLED` (`true`), `NOTIFICATION_PROVIDER` (`dry-run`), `NOTIFICATION_POLL_INTERVAL_SECONDS` (`5.0`), `NOTIFICATION_BATCH_SIZE` (`10`), `NOTIFICATION_MAX_ATTEMPTS` (`5`), `NOTIFICATION_RETRY_BASE_SECONDS` (`2.0`), `NOTIFICATION_RETRY_MAX_SECONDS` (`300.0`), `NOTIFICATION_PROCESSING_TIMEOUT_SECONDS` (`120.0`), `EMAIL_PROVIDER` (`gmail_smtp`), `EMAIL_ENABLED` (`true`), `SMTP_HOST` (`smtp.gmail.com`), `SMTP_PORT` (`587`), `SMTP_USERNAME`, `SMTP_PASSWORD` (`SecretStr`), `SMTP_TIMEOUT_SECONDS` (`10.0`), `EMAIL_FROM_NAME` (`Averisq Alerts`), `EMAIL_FROM_ADDRESS`, `EMAIL_VERIFICATION_TTL_SECONDS` (`900`), `EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS` (`60`).
- **WebSockets**: `NOTIFICATION_WS_AUTH_TIMEOUT_SECONDS` (`5.0`), `NOTIFICATION_WS_MAX_CONNECTIONS_PER_USER` (`10`), `NOTIFICATION_WS_GLOBAL_MAX_CONNECTIONS` (`200`), `NOTIFICATION_WS_QUEUE_SIZE` (`32`), `NOTIFICATION_WS_MAX_MESSAGE_BYTES` (`4096`), `NOTIFICATION_WS_PING_INTERVAL_SECONDS` (`25.0`).
- **OAuth**: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_REDIRECT_URI`, `FRONTEND_BASE_URL` (`http://127.0.0.1:5173`), `OAUTH_STATE_TTL_SECONDS` (`600`), `OAUTH_COOKIE_SECURE` (`false`), `OAUTH_COOKIE_SAMESITE` (`lax`).
- **Rate Limits & Perimeter**: `RATE_LIMIT_ENABLED` (`true`), per-minute limits (`5` login, `3` register, `10` oauth, `120` authenticated, `20` analytics, `30` public status page), `RATE_LIMIT_STORE_UNAVAILABLE_RETRY_SECONDS` (`5`), `TRUST_PROXY_HEADERS` (`false`), `TRUSTED_PROXY_IPS` (`127.0.0.1,::1`), `ALLOWED_ORIGINS` (`http://localhost:5173,http://127.0.0.1:5173`), `ALLOWED_HOSTS` (`localhost,127.0.0.1,testserver`), `SECURITY_HEADERS_ENABLED` (`true`), `HSTS_ENABLED` (`false`).
- **Retention & Public Cache**: `RETENTION_ENABLED` (`true`), `RETENTION_RAW_RESULTS_DAYS` (`7`), `RETENTION_DAILY_STATS_DAYS` (`30`), `RETENTION_RESOLVED_INCIDENTS_DAYS` (`30`), `RETENTION_NOTIFICATIONS_DAYS` (`14`), `RETENTION_BATCH_SIZE` (`1000`), `RETENTION_POLL_INTERVAL_SECONDS` (`3600.0`), storage warning/high/critical percents (`60.0` / `70.0` / `85.0`), `STATUS_PAGE_CACHE_TTL_SECONDS` (`15`, capped at `30`).

---

## Part 2 — API Reference

Authenticated endpoints require `Authorization: Bearer <jwt>` unless noted otherwise.

### 2.1 Health & Root

| Method | Path | Auth | Rate Limit | Response |
|---|---|---|---|---|
| `GET` | `/` | None | None | `200 {"message": "Welcome to Averisq"}` |
| `GET` | `/health/live` | None | None | `200 {"status": "ok"}` |
| `GET` | `/health/ready` | None | None | `200 {"status": "ready"}` or `503 {"status": "unavailable", "detail": "Service unavailable"}` |

### 2.2 Authentication (`/api/v1/auth`)

- **`POST /api/v1/auth/register`** (`REGISTER_POLICY`, 3/min per IP)
  - Body (`UserCreate`): `{ "email": EmailStr, "password": str (8..128) }`
  - Returns `201 UserRead` (`id, email, created_at`), `409` on duplicate email, `422` on validation error.
- **`POST /api/v1/auth/login`** (`LOGIN_POLICY`, 5/min per IP)
  - Body (`UserLogin`): `{ "email": EmailStr, "password": str (8..128) }`
  - Returns `200 TokenResponse` (`access_token, token_type: "bearer"`), `401` (`WWW-Authenticate: Bearer`) on invalid credentials.

### 2.3 OAuth (`/api/v1/auth/oauth`)

All OAuth routes apply `OAUTH_POLICY` (10/min per IP).

- **`GET /api/v1/auth/oauth/{provider}/authorize?redirect_to=...`** (`google` | `github`)
  - Sets `HttpOnly` state cookie `averisq_oauth_state` (`path=/api/v1/auth/oauth`), returns `200 { "authorization_url": str }` (`503` if unconfigured).
- **`GET /api/v1/auth/oauth/{provider}/callback?code=...&state=...&error=...`**
  - Validates state cookie + DB row, validates OIDC/OAuth identity, deletes state cookie, and `302` redirects to `{FRONTEND_BASE_URL}/oauth/callback?provider=...&code=...` (or `&error=...`).
- **`POST /api/v1/auth/oauth/exchange`**
  - Body: `{ "code": str }` → atomically consumes one-time code and returns `200 { "access_token": str, "token_type": "bearer" }`.

### 2.4 Account Email & Preferences (`/api/v1/account`)

Requires JWT and `AUTHENTICATED_POLICY` (120/min per user).

| Method | Path | Body | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/v1/account/email` | — | `200 EmailStatusResponse` (`email, email_verified, email_verified_at, pending_email`) | Current verification status. |
| `GET` | `/api/v1/account/email/preferences` | — | `200 EmailPreferencesResponse` (`master_enabled, incident_opened_enabled, incident_resolved_enabled`) | Lazily creates defaults (`false`). |
| `PATCH` | `/api/v1/account/email/preferences` | `EmailPreferencesUpdate` (3 bools) | `200 EmailPreferencesUpdated` | Updates toggles. |
| `POST` | `/api/v1/account/email/verification/request` | — | `202 { message }` | Generic message even on cooldown/error. |
| `POST` | `/api/v1/account/email/verification/resend` | — | `202 { message }` | Alias of verification request. |
| `POST` | `/api/v1/account/email/change` | `{ "new_email": EmailStr }` | `202 { message }` | Initiates verification for `pending_email`. |
| `POST` | `/api/v1/account/email/verification/confirm` | `{ "token": str }` | `200 { "verified": true, "email": str }` | `400` if invalid/expired/used. |

### 2.5 Monitors, Results & Statistics (`/api/v1/monitors`)

Requires JWT and `AUTHENTICATED_POLICY`. Strictly owner-scoped (`404` if not owned).

- **`POST /api/v1/monitors/`** → `201 MonitorResponse` | `409` (quota/constraint) | `422` (SSRF/header/body validation).
  - `MonitorCreate`: `name` (1..100), `url` (SSRF-validated), `interval` (`60..3600`, default `300`), `failure_threshold` (`1..100`, default `3`), `recovery_threshold` (`1..100`, default `2`), `method` (`GET|POST|PUT|PATCH|DELETE|HEAD`), `timeout_seconds` (`1..15`, default `10`), `expected_status_code` (`100..599 | null`), `request_headers` (max 10, forbids `Authorization`/`Cookie`/`Host`/secret-like names), `request_body` (max 4096 bytes, no null bytes).
  - `MonitorResponse`: `id, name, url, interval, status, failure_threshold, recovery_threshold, method, timeout_seconds, expected_status_code, request_headers, has_request_body`.
- **`GET /api/v1/monitors/?limit=10&offset=0`** → `200 MonitorListResponse` (`limit` 1..100, `offset >= 0`).
- **`GET /api/v1/monitors/{monitor_id}`** → `200 MonitorResponse` | `404`.
- **`PATCH /api/v1/monitors/{monitor_id}`** (`MonitorUpdate`, including `status: "active"|"paused"`) → `200 MonitorResponse` | `404` | `409`.
- **`DELETE /api/v1/monitors/{monitor_id}`** → `204` | `404`.
- **`GET /api/v1/monitors/{monitor_id}/results`**
  - Query: `limit` (`1..50`, default `20`), `offset >= 0`, `is_success`, `status_class` (`2xx|3xx|4xx|5xx|network`), `checked_after`, `checked_before`.
  - Returns `200 MonitorResultListResponse` (`items: MonitorResultResponse[]`, `total, limit, offset`).
- **`GET /api/v1/monitors/{monitor_id}/results/{result_id}`** → `200 MonitorResultDetailResponse` (`+ monitor_name, monitor_url, error_category`) | `404`.
- **`GET /api/v1/monitors/{monitor_id}/statistics`** → `200 MonitorStatisticsResponse` (`total_checks, successful_checks, failed_checks, success_rate_percentage, average_response_time_ms`) | `404`.
- **`GET /api/v1/monitors/{monitor_id}/incidents?limit=10&offset=0&status=OPEN|RESOLVED`** → `200 IncidentListResponse` | `404`.

### 2.6 Incidents (`/api/v1/incidents`)

Requires JWT and `AUTHENTICATED_POLICY`. Strictly owner-scoped (`404` if not owned).

- `GET /api/v1/incidents/?limit=10&offset=0&status=OPEN|RESOLVED` → `200 IncidentListResponse`.
- `GET /api/v1/incidents/{incident_id}` → `200 IncidentResponse` (`id, monitor_id, status, opened_at, resolved_at, failure_reason`) | `404`.
- `GET /api/v1/incidents/{incident_id}/timeline` → `200 IncidentTimelineResponse` (`incident_id, events[], result_count, truncated`) | `404`.

### 2.7 Analytics (`/api/v1/analytics`)

Requires JWT and `ANALYTICS_POLICY` (20/min per user).

- `GET /api/v1/analytics/dashboard?range=24h|7d|30d` → `200 DashboardAnalyticsResponse` (`range, from, to, bucket_minutes, generated_at, definitions, data_complete, kpis, monitors, series, recent_activity`).
- `GET /api/v1/analytics/monitors/{monitor_id}?range=24h|7d|30d` → `200 MonitorAnalyticsResponse` | `404`.
- `GET /api/v1/analytics/recent-checks?limit=50&monitor_id=<uuid>` (`limit` 1..100) → `200 RecentChecksResponse` (`generated_at, checks[]`).

### 2.8 Notifications & WebSocket (`/api/v1/notifications`)

#### REST Endpoints (JWT + `AUTHENTICATED_POLICY`)
- `GET /api/v1/notifications/?limit=10&offset=0&event_type=&monitor_id=&incident_id=` → `200 NotificationListResponse`.
- `GET /api/v1/notifications/unread-count` → `200 { "unread_count": int }`.
- `POST /api/v1/notifications/read-all` → `200 { "updated_count": int }`.
- `GET /api/v1/notifications/{notification_id}` → `200 NotificationDetailResponse` (`+ deliveries[]`) | `404`.
- `POST /api/v1/notifications/{notification_id}/read` → `200 NotificationResponse` | `404`.

#### WebSocket: `WS /api/v1/notifications/ws`
1. **Origin Check**: Rejects disallowed `Origin` with close code `1008`.
2. **Auth Handshake**: Accepts socket; client must send `{"type": "auth", "token": "<JWT>"}` within `5s` (`<= 4096` bytes). Close codes: `4400` malformed, `4409` too large, `4401` auth failed, `4408` auth timeout, `1013` connection limit reached.
3. **Auth Ack & Heartbeat**: Server sends `{"type": "auth_ok"}`, then `{"type": "ping"}` every `25s`; client replies `{"type": "pong"}`.
4. **Push Event Types**: `notification.created`, `notification.read`, `notifications.read_all`, `notification.updated`, `monitor.check.created`, `monitor.created`, `monitor.updated`, `monitor.deleted`, `monitor.health.changed`, `incident.opened`, `incident.resolved`, `incident.updated`.

### 2.9 Status Pages (`/api/v1/status-pages`)

- **Public (`PUBLIC_STATUS_PAGE_POLICY`, 30/min per IP)**:
  - `GET /api/v1/status-pages/public/{slug}?incident_limit=10&incident_offset=0` → `200 PublicStatusPageResponse` (`Cache-Control: public, max-age=T, must-revalidate` + `ETag`; `If-None-Match` → `304`; missing/unpublished → `404` with `Cache-Control: no-store`).
- **Owner Management (JWT + `AUTHENTICATED_POLICY`)**:
  - `GET /api/v1/status-pages/?limit=10&offset=0` → `200 StatusPageListResponse`
  - `POST /api/v1/status-pages/` → `201 StatusPageResponse` | `409` | `422`
  - `GET /api/v1/status-pages/{status_page_id}` → `200 StatusPageResponse` | `404`
  - `PATCH /api/v1/status-pages/{status_page_id}` → `200 StatusPageResponse` | `404` | `409` | `422`
  - `DELETE /api/v1/status-pages/{status_page_id}` → `204` | `404`
  - `POST /api/v1/status-pages/{status_page_id}/publish` & `/unpublish` → `200 StatusPageResponse` | `404`

### 2.10 Common Error Status Codes

- `401` Unauthorized | `409` Conflict / Quota exceeded (`detail.code == "quota_exceeded"`) | `413` Request body too large | `422` Validation error | `429` Rate limit exceeded (`Retry-After`, `X-RateLimit-*`) | `503` Service / rate-limit store unavailable (`Retry-After`).
