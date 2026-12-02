# Backend Guide

This guide documents the Averisq backend (`backend/`) at module level based on the actual Python/FastAPI implementation.

---

## 1. Directory Structure

```text
backend/
├── app/
│   ├── api/            # FastAPI routers & dependencies (auth, oauth, account, monitors, analytics, incidents, notifications, status_pages, health)
│   ├── core/           # Settings, security (Argon2/JWT), middleware, exceptions, quotas, SSRF url_safety, logging
│   ├── db/             # SQLAlchemy Base, engine, SessionLocal, get_db, readiness check
│   ├── models/         # SQLAlchemy ORM models (User, Monitor, MonitorResult, MonitorResultProcessing, Incident, Notification*, OAuth*, Email*, Phase4, StatusPage)
│   ├── schemas/        # Pydantic v2 request/response and realtime WebSocket schemas
│   ├── services/       # Business logic, scheduler, durable queue worker, evaluator, dispatcher, analytics, retention, rate limits, status pages
│   └── main.py         # FastAPI app construction, middleware registration, lifespan & worker factories
├── migrations/         # Alembic environment (env.py with sentinel_db guard) and versioned migrations
├── tests/              # Pytest suite with averisq_test_db guard and disabled background workers
├── alembic.ini
├── Dockerfile
└── requirements.txt
```

---

## 2. Core Infrastructure (`app/core/` & `app/db/`)

| Module | Responsibility | Key Symbols & Invariants |
|---|---|---|
| `core/config.py` | Pydantic `Settings` loaded from `backend/.env` or process environment | Validates ordering invariants (`min <= default <= max` interval, `max_active <= max_monitors`, `claim_lease > check_deadline`, `warning < high < critical` storage thresholds). |
| `core/security.py` | Password hashing & JWT creation/validation | Uses `pwdlib.PasswordHash.recommended()` (Argon2) and `PyJWT` (`HS256` default). `decode_access_token` requires `sub`, `iat`, `exp` claims and parses `UUID(sub)`. |
| `core/middleware.py` | HTTP perimeter hardening | `TrustedHostMiddleware`, `CORSMiddleware`, `BodySizeLimitMiddleware` (`MAX_REQUEST_BODY_BYTES`, 413 on overflow), `SecurityHeadersMiddleware`. |
| `core/exceptions.py` | Global exception handlers | Maps `QuotaExceededError` → `409`, `RateLimitStoreUnavailableError` → `503` + `Retry-After`, unhandled `Exception` → sanitized `500`. |
| `core/quotas.py` | Per-user resource quota serialization | `lock_user_quota(db, user_id, resource)` acquires `pg_advisory_xact_lock(hashtext(...))` before checking limits (`max_monitors_per_user`, `max_active_monitors_per_user`, `max_status_pages_per_user`). |
| `core/url_safety.py` | SSRF prevention & DNS pinning | `validate_and_pin_url(url)` enforces `http`/`https`, default ports only (80/443), no embedded credentials, DNS lookup bounded by `MONITOR_DNS_TIMEOUT_SECONDS` (5s), rejects non-global/private/loopback/link-local/metadata IPs, and pins the HTTP target to the validated IP while preserving `Host` and TLS SNI. |
| `core/logging.py` | Structured logging setup | `configure_logging()` configures console logging used by `lifespan()`. |
| `db/database.py` | Engine & session management | Creates `engine` (`pool_pre_ping=True`) and `SessionLocal`. Provides `get_db()` dependency and `check_database_connectivity()` (`SELECT 1`). |

---

## 3. Authentication, OAuth & Account Email

### Password Auth (`services/auth.py`, `api/auth.py`)
- `register_user(db, user_data)`: Normalizes/validates unique email (`409` on duplicate), hashes password with Argon2, creates `User`, and creates default `UserEmailPreference`.
- `authenticate_user(db, user_data)`: Verifies password hash and returns `User` or raises `ValueError` (mapped to `401`).

### OAuth 2.0 / OIDC (`services/oauth.py`, `api/oauth.py`)
- Supports `google` (OIDC ID token verification using PyJWT + JWKS, verifying `iss`, `aud`, `exp`, `nonce`, and `email_verified=True`) and `github` (OAuth token exchange + `/user` & `/user/emails` verification).
- **State & Replay Protection**: `create_authorization_url` stores a random `state` (and `nonce` for Google) in `oauth_auth_states` and sets an `HttpOnly` cookie (`averisq_oauth_state`). `complete_oauth_callback` verifies both the cookie and DB row, atomically consumes `used_at` (`UPDATE ... WHERE used_at IS NULL`), resolves/creates `(provider, provider_subject)` without silently merging existing password accounts by email, and issues a short-lived one-time `OAuthExchangeCode` (stored hashed as `code_hash`).
- `consume_exchange_code` atomically marks `used_at` (`UPDATE ... WHERE used_at IS NULL`) and returns the `User` for JWT issuance (`POST /api/v1/auth/oauth/exchange`).

### Email Verification & Preferences (`services/email_verification.py`, `services/email_preferences.py`, `api/account.py`)
- Tokens are stored as SHA-256 hashes (`email_verification_tokens.token_hash`) with `expires_at` (`EMAIL_VERIFICATION_TTL_SECONDS`, default 900s) and `used_at`.
- Verification and email-change requests enforce `EMAIL_VERIFICATION_RESEND_COOLDOWN_SECONDS` (default 60s) and always return HTTP `202` with a generic message to avoid leaking account state.
- Notification email eligibility (`is_email_eligible`) requires `email_verified=True`, `master_enabled=True`, and the specific event toggle (`incident_opened_enabled` / `incident_resolved_enabled`) enabled.

---

## 4. Key Service Modules Reference

| Service Module | Primary Functions / Classes | Called By | Reads / Writes | Key Invariants & Failure Handling |
|---|---|---|---|---|
| `services/monitor_service.py` | `create_monitor_service`, `update_monitor_service`, `delete_monitor_service` | `api/monitors.py` | `monitors` | Validates URL via `validate_and_pin_url`, enforces quotas under advisory lock, invalidates public status cache, publishes `monitor.*` WebSocket events. |
| `services/monitoring.py` | `check_monitor` | `MonitorScheduler` | `monitors`, `monitor_results`, `monitor_result_processing` | Re-validates URL via `validate_and_pin_url` at check time (blocks redirects, caps body at `MONITOR_MAX_RESPONSE_BYTES`). Atomically commits `MonitorResult` + `MonitorResultProcessing(PENDING)` in one transaction, then invalidates status cache and publishes `monitor.check.created`. |
| `services/scheduler.py` | `MonitorScheduler`, `claim_due_monitors` | `main.py` lifespan | `monitors` | Uses per-user window ranking + `FOR UPDATE SKIP LOCKED` so one user cannot starve others. Advances `next_check_at` anchored to planned slots. Renews claim lease via heartbeat with bounded timeouts. `post_check_hook` in production is `_durable_queue_owns_post_check` (no-op). |
| `services/result_processing.py` | `ResultProcessingWorker`, `process_available_result_processing`, `claim_due_result_processing` | `main.py` lifespan | `monitor_result_processing` | Claims `PENDING` or stale `PROCESSING` rows (`FOR UPDATE SKIP LOCKED`), increments `attempt_count`, runs `evaluate_completed_check`. On transient failure, schedules exponential backoff; at `max_attempts`, marks `FAILED` (poison isolation). `stop()` joins up to 30s and returns `bool`. |
| `services/incident_evaluator.py` | `evaluate_completed_check` | `result_processing.py` | `monitors`, `monitor_results`, `incidents`, `notification_events`, `notification_deliveries`, `monitor_result_processing` | Acquires `pg_advisory_xact_lock` per monitor, skips results `<=` persisted watermark (`last_evaluated_checked_at`, `last_evaluated_result_id`), updates incident/notification/watermark/work-item atomically, then publishes WebSocket events after commit. |
| `services/notification_delivery.py` & `notification_dispatcher.py` | `NotificationDispatcher`, `claim_due_deliveries`, `reclaim_stale_processing`, `process_delivery` | `main.py` lifespan | `notification_deliveries`, `notification_events`, `users`, `user_email_preferences` | Increments `attempt_count` once per claim. `reclaim_stale_processing` marks stale `PROCESSING` rows at `attempt_count >= max_attempts` as `PERMANENT_FAILED`; below limit resets to `PENDING`. Errors are sanitized (`sanitize_error_message`). |
| `services/notification_websocket.py` | `NotificationConnectionManager`, `notification_manager` | `api/notifications.py`, `main.py`, services | In-memory connection registry | Enforces per-user (`10`) and global (`200`) caps, bounded `asyncio.Queue` (`32`), periodic `ping`/`pong` heartbeat (`25s`), duplicate registration guard, and deterministic shutdown via `close_all()`. |
| `services/analytics_service.py` | `get_dashboard_analytics_service`, `get_monitor_analytics_service`, `get_recent_checks_service` | `api/analytics.py`, `status_page_service.py` | `monitors`, `monitor_results`, `daily_monitor_stats`, `incidents`, `retention_state` | Uses raw rows for `24h`/`7d`, and hybrid `daily_monitor_stats` + raw tail for `30d`. Preserves fractional means and marks `data_complete=False` if samples are missing or incomplete. |
| `services/retention.py` | `RetentionService`, `run_retention`, `rollup_daily_stats` | `main.py` lifespan | `monitor_results`, `daily_monitor_stats`, `incidents`, `notification_events`, `rate_limit_counters`, `retention_state` | Acquires `pg_try_advisory_lock`. Rolls up completed UTC days from `retention_state` cursor, then deletes raw rows only up to `cursor` (`>= raw_delete_cutoff`). Protected by DB insert-guard trigger. |
| `services/status_page_service.py` | `build_public_status_page_service`, `invalidate_public_status_page_cache*` | `api/status_pages.py`, `monitors.py`, `monitoring.py` | `status_pages`, `status_page_monitors`, `monitors`, `incidents`, `monitor_results` | Process-local `OrderedDict` cache (max 512) with TTL `min(30, max(0, STATUS_PAGE_CACHE_TTL_SECONDS))`, SHA-256 ETag, and explicit `is_stale` / `Cache-Control` handling. |
| `services/rate_limit.py` | `consume_rate_limit`, `enforce_ip_rate_limit`, `enforce_current_user_rate_limit` | All API routers | `rate_limit_counters` | PostgreSQL atomic upsert fixed-window counter (`ON CONFLICT DO UPDATE`). Fails closed (`503`) if DB store is unavailable. |

---

## 5. Configuration Reference

All settings in `backend/app/core/config.py` (with defaults):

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
