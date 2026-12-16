# Database, Migrations & Security

This document covers Averisq's PostgreSQL schema, Alembic migration chain, and implemented security controls.

---

## Part 1 — Database Schema & Migrations

Averisq uses **PostgreSQL 16** with **SQLAlchemy 2.1** (`psycopg` 3) and **Alembic 1.20.1**.

### 1.1 Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ monitors : owns
    users ||--o{ oauth_accounts : links
    users ||--o{ oauth_auth_states : initiates
    users ||--o{ oauth_exchange_codes : exchanges
    users ||--o| user_email_preferences : configures
    users ||--o{ email_verification_tokens : verifies
    users ||--o{ notification_events : receives
    users ||--o{ status_pages : owns

    monitors ||--o{ monitor_results : records
    monitors ||--o{ monitor_result_processing : queues
    monitors ||--o{ incidents : triggers
    monitors ||--o{ daily_monitor_stats : aggregates
    monitors ||--o{ notification_events : references
    monitors ||--o{ status_page_monitors : listed_on

    monitor_results ||--|| monitor_result_processing : processed_by
    incidents ||--o{ notification_events : emits
    notification_events ||--o{ notification_deliveries : delivers
    status_pages ||--o{ status_page_monitors : includes
```

### 1.2 Tables, Constraints & Lifecycles

| Table | Purpose & Key Columns | Constraints & Indexes | Lifecycle & Retention |
|---|---|---|---|
| `users` | Account identity (`id`, `email`, `password_hash`, `email_verified`, `email_verified_at`, `pending_email`, `email_verification_requested_at`, `created_at`) | `UNIQUE(email)` | Persistent; deleting user cascades (`ON DELETE CASCADE`) to all owned rows. |
| `oauth_accounts` | Linked Google/GitHub identities (`provider`, `provider_subject`, `provider_email`) | `UNIQUE(provider, provider_subject)`, `UNIQUE(user_id, provider)`, `idx_oauth_accounts_user_id` | Persistent until user deletion. |
| `oauth_auth_states` | Short-lived CSRF/nonce state (`state`, `nonce`, `code_verifier`, `redirect_to`, `mode`, `expires_at`, `used_at`) | `UNIQUE(state)`, `idx_oauth_auth_states_expires_at` | Consumed once atomically; expired rows cleaned by `cleanup_expired_oauth`. |
| `oauth_exchange_codes` | One-time frontend exchange codes (`code_hash`, `provider`, `expires_at`, `used_at`) | `UNIQUE(code_hash)`, `idx_oauth_exchange_codes_expires_at` | Consumed once atomically on `POST /oauth/exchange`. |
| `user_email_preferences` | Per-user alert toggles (`master_enabled`, `incident_opened_enabled`, `incident_resolved_enabled`) | `UNIQUE(user_id)` | Created at registration or first preferences lookup. |
| `email_verification_tokens` | Hashed verification tokens (`token_hash`, `new_email`, `expires_at`, `used_at`) | `UNIQUE(token_hash)`, indexes on `user_id`, `expires_at` | Single-use; expires after `EMAIL_VERIFICATION_TTL_SECONDS`. |
| `monitors` | Config, schedule & watermark (`url`, `method`, `interval_seconds`, `status`, `failure_threshold`, `recovery_threshold`, `last_evaluated_checked_at`, `last_evaluated_result_id`, `next_check_at`, `check_claimed_at`, `claim_expires_at`) | Check constraints on intervals, thresholds, status, method, timeout, expected status, plus Phase 4 `NOT VALID` constraints. Partial due indexes `idx_monitors_due_schedule` and `idx_monitors_due_user_schedule` (`WHERE status = 'active'`). | Active or paused; cascades on delete to results, incidents, stats, and status page links. |
| `monitor_results` | Individual check outcomes (`status_code`, `response_time_ms`, `is_success`, `error_message`, `checked_at`) | `CHECK(response_time_ms >= 0)`, `idx_monitor_results_monitor_checked (monitor_id, checked_at DESC)` | Guarded by `trg_monitor_results_retention_cursor`; pruned in batches after 7d **only after** daily rollup cursor passes cutoff. |
| `monitor_result_processing` | Durable post-check queue (`result_id` PK/FK, `monitor_id`, `status`, `attempt_count`, `max_attempts`, `next_attempt_at`, `claim_expires_at`, `last_error`, `completed_at`) | Check constraints on `status` (`PENDING`, `PROCESSING`, `COMPLETED`, `FAILED`), `attempt_count >= 0`, `max_attempts > 0`; `idx_monitor_result_processing_queue (status, next_attempt_at)` | Created atomically with `MonitorResult`; marked `COMPLETED` or `FAILED` by `ResultProcessingWorker`; cascades with `monitor_results`. |
| `incidents` | Outage lifecycle (`status` `OPEN|RESOLVED`, `opened_at`, `resolved_at`, `failure_reason`) | `CHECK(status IN ('OPEN', 'RESOLVED'))`, partial unique index `uq_incidents_one_open_per_monitor` (`WHERE status = 'OPEN'`), indexes on `(monitor_id, opened_at DESC, id DESC)` and `(status, opened_at DESC, id DESC)` | `OPEN` persists indefinitely; `RESOLVED` deleted after 30d. |
| `notification_events` | User-visible alert events (`event_type`, `monitor_name`, `failure_reason`, `idempotency_key`, `read_at`, threshold metadata) | `CHECK(event_type IN ('INCIDENT_OPENED', 'INCIDENT_RESOLVED'))`, `UNIQUE(idempotency_key)`, unread and user-created indexes | Deleted in batches after 14d. |
| `notification_deliveries` | Per-provider delivery state (`provider`, `status`, `attempt_count`, `max_attempts`, `delivered_at`, `next_retry_at`, `last_error`, `provider_reference`) | Check constraints on `status` and attempt bounds; `UNIQUE(event_id, provider)`; `idx_notification_deliveries_queue (status, next_retry_at)` | Cascades with `notification_events`. |
| `status_pages` & `status_page_monitors` | Public status pages (`name`, `description`, `slug`, `is_published`) and M2M join to `monitors` | `CHECK` on `name` length (3..120) and `slug` regex/length (3..63); `UNIQUE(slug)` | Persistent until deleted by owner. |
| `daily_monitor_stats` | Pre-aggregated UTC daily check metrics + `JSONB` `response_time_samples` | `UNIQUE(monitor_id, day)`, indexes on `(monitor_id, day)` and `day` | Retained for 30d. |
| `retention_state` | Stores `daily_stats_cursor` (`last_cursor_value`, `cursor_provenance`) and `maintenance_run` (`last_completed_at`) | Primary key `name` | Persistent singleton state rows. |
| `rate_limit_counters` | Fixed-window API rate limit counters (`bucket_key`, `window_start`, `count`, `expires_at`) | Primary key `bucket_key`, `idx_rate_limit_counters_expires_at` | Expired buckets pruned during retention runs. |

### 1.3 Migration History (Linear Chain)

All revisions live in `backend/migrations/versions/`:

1. `b6362a0c6d9f` (`down_revision = None`) — Baseline existing schema.
2. `d3f8b2a6c914` → `b6362a0c6d9f` — Add `monitors.user_id` index.
3. `a7c3e91f2b4d` → `d3f8b2a6c914` — Add `incidents` and monitor incident policy columns/watermarks.
4. `f4b7c2e9d5a1` → `a7c3e91f2b4d` — Add `notification_events` and `notification_deliveries`.
5. `c8d1e2f3a4b5` → `f4b7c2e9d5a1` — Add `oauth_accounts`, `oauth_auth_states`, `oauth_exchange_codes`.
6. `e9b1c4d7f2a3` → `c8d1e2f3a4b5` — Add `read_at` to `notification_events`.
7. `b9e7a1c4d6f8` → `e9b1c4d7f2a3` — Add email verification and `user_email_preferences`.
8. `c1d2e3f4a5b6` → `b9e7a1c4d6f8` — Add advanced monitor configuration columns.
9. `d4e6f8a9b0c2` → `c1d2e3f4a5b6` — Add `status_pages` and `status_page_monitors`.
10. `4f1a2b3c4d5e` → `d4e6f8a9b0c2` — Phase 4 limits, `rate_limit_counters`, `daily_monitor_stats`, `retention_state`.
11. `7a9d2c4e6f81` → `4f1a2b3c4d5e` — Add monitor schedule/claim columns.
12. `9c4e7a1b2d60` → `7a9d2c4e6f81` — Harden retention cursor bootstrap and insert-guard trigger (`trg_monitor_results_retention_cursor`).
13. **`e5c9a7b1d3f2`** → `9c4e7a1b2d60` — Add `monitor_result_processing` table and `daily_monitor_stats.response_time_samples`.
14. **`30877432d102`** → `e5c9a7b1d3f2` (**Current Sole Head**) — Restore retention cursor baseline row (corrective migration; downgrade is explicitly irreversible).

### 1.4 Migration Safety & Workflows

- **Protected DB Guard (`backend/migrations/env.py`)**: `_assert_safe_migration_target()` refuses to run Alembic offline or online against `sentinel_db` unless `AVERISQ_ALLOW_PROTECTED_MIGRATIONS=1` is explicitly set.
- **Creating & Reviewing**: Run `.\venv\Scripts\alembic.exe revision -m "describe_change"` from `backend/`, inspect both `upgrade()` and `downgrade()`, verify `DATABASE_URL`, and apply with `.\venv\Scripts\alembic.exe upgrade head` (or `docker compose --profile tools run --rm migrate`).
- **Downgrades**: Every migration defines a matching `downgrade()` function (`alembic downgrade -1` in dev/test).

---

## Part 2 — Implemented Security Controls

| Control | Threat Addressed | Implementation | Location | Tests | Known Limitations |
|---|---|---|---|---|---|
| **Password Hashing** | Offline brute force | `pwdlib.PasswordHash.recommended()` (Argon2). | `core/security.py` | `test_auth.py`, `test_security.py` | Requires strong `JWT_SECRET_KEY`. |
| **JWT Validation** | Forged/expired tokens | `PyJWT` (`HS256` default) requiring `sub`, `iat`, `exp`; parses `UUID(sub)` and checks user exists. | `core/security.py`, `api/deps.py` | `test_auth.py`, `test_security.py` | No server-side revocation or refresh tokens; browser stores JWT in `localStorage`. |
| **OAuth State & Code Atomicity** | CSRF, replay, email-merge takeover | DB `OAuthAuthState` + `HttpOnly` cookie, atomic `UPDATE ... WHERE used_at IS NULL` on state and hashed `OAuthExchangeCode`. Google OIDC checks JWKS/iss/aud/exp/nonce/`email_verified`; GitHub checks verified emails. Never auto-merges password accounts by email. | `services/oauth.py`, `api/oauth.py` | `test_oauth.py`, `test_oauth_races.py` | `OAUTH_COOKIE_SECURE` defaults to `false` for local HTTP; set `true` in HTTPS production. |
| **Ownership Isolation** | IDOR / cross-tenant access | Every user-scoped query filters by `user_id == current_user.id`; unowned IDs return `404`. | `api/*.py`, `services/*.py` | `test_monitors.py`, `test_incidents_api.py`, `test_notifications_api.py`, `test_status_pages.py` | Public status pages expose only published pages and explicitly safe fields. |
| **SSRF Validation & DNS Pinning** | Internal network / metadata probing & DNS rebinding | `validate_and_pin_url` enforces `http`/`https`, ports 80/443 only, no credentials, 5s DNS timeout, rejects private/loopback/link-local/metadata IPs, and pins `httpx` to the checked IP with `Host` + TLS SNI. Fails closed unless `MONITOR_PRIVATE_TARGET_POLICY=block`. | `core/url_safety.py`, `services/monitoring.py` | `test_monitoring.py`, `test_security.py` | Custom non-80/443 ports are disallowed. |
| **Redirect & Body Bounds** | Redirect SSRF & memory exhaustion | `follow_redirects=False` and streaming body cap at `MONITOR_MAX_RESPONSE_BYTES` (64 KiB). | `services/monitoring.py` | `test_monitoring.py` | `3xx` redirects are not followed. |
| **Header & Payload Sanitization** | Header injection / secret leakage / oversized payloads | Rejects CRLF, forbids `Authorization`/`Cookie`/`Host`/secret-like header names, caps headers (10) & body (4 KiB), rejects null bytes. `BodySizeLimitMiddleware` caps HTTP bodies at 16 KiB (`413`). | `schemas/monitor.py`, `core/middleware.py` | `test_phase4_limits.py`, `test_monitors.py` | Targets requiring custom auth headers cannot be checked with them. |
| **PostgreSQL Rate Limiting** | Brute force & scraping | Atomic fixed 1-min upsert (`rate_limit_counters`); fails closed (`503` + `Retry-After`) on DB error. Honors `X-Forwarded-For` only from `TRUSTED_PROXY_IPS` when `TRUST_PROXY_HEADERS=true`. | `services/rate_limit.py`, `core/exceptions.py` | `test_authenticated_rate_limits.py`, `test_phase4_limits.py` | Fixed windows allow up to 2x burst across minute boundaries. |
| **Resource Quotas** | Unbounded resource creation | `lock_user_quota` acquires `pg_advisory_xact_lock` per `(resource, user_id)` before checking user limits. | `core/quotas.py` | `test_phase4_limits.py` | Global env limits rather than per-plan DB quotas. |
| **WebSocket Security** | CSWSH, unauthenticated sockets, connection/memory DoS | Exact `Origin` allowlist, 5s auth timeout (`4408`), 4 KiB inbound cap (`4409`), DB user lookup, per-user (10) & global (200) caps (`1013`), bounded outbound queue (`32`), `25s` pings. | `api/notifications.py`, `services/notification_websocket.py` | `test_notification_websocket.py` | In-process connection tracking (single-instance). |
| **HTTP Perimeter & Redaction** | Host attacks, clickjacking, MIME sniffing, error leakage | `TrustedHostMiddleware`, `CORSMiddleware`, `SecurityHeadersMiddleware`, `sanitize_error_message`, sanitized `500` responses. | `core/middleware.py`, `core/exceptions.py`, `services/notification_delivery.py` | `test_security.py`, `test_exception_handling.py`, `test_notification_delivery_crash.py` | `HSTS_ENABLED` defaults to `false` for local HTTP. |
| **Test & Migration Guards** | Accidental wipe/migration on wrong DB | `conftest.py` requires `averisq_test_db` and disables workers; `migrations/env.py` blocks `sentinel_db`. | `tests/conftest.py`, `migrations/env.py` | `test_database.py` | Relies on DB naming conventions. |
