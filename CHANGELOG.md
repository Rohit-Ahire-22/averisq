# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- **Analytics data completeness**: 30-day range now correctly reports `data_complete=false` when rollup cursor has not yet reached the raw-retention cutoff (previously could incorrectly report `true`).
- **Result processing retry scheduling**: Retries now use the passed `now` timestamp instead of `datetime.now(timezone.utc)`, enabling deterministic testing and avoiding clock-skew issues.
- **WebSocket queue overflow**: Changed behavior from immediate connection close (code 1013) to dropping the oldest queued message first, preserving connection stability for high-volume users.
- **Frontend notifications test**: Fixed race condition where test asserted on label text before async data load completed.

### Changed
- **Test expectations updated**: Analytics rollup test (`test_30d_analytics_stays_raw_only_until_rollup_cursor_reaches_cutoff`) and WebSocket overflow test (`test_queue_overflow_drops_oldest_and_isolates_other_users`) updated to match corrected behavior.

## [1.0.0] - 2026-12-02

### Added
- **Authentication & Accounts**: Argon2 password hashing, HS256 JWT bearer auth, Google OIDC and GitHub OAuth 2.0 flows with DB-backed state/nonce and one-time exchange codes, email verification, and granular notification preferences.
- **Synthetic Monitoring**: Configurable HTTP method, interval (60–3600s), timeout (1–15s), expected status code, sanitized custom headers/body, and pause/resume controls.
- **Scheduler & Durable Post-Check Queue**: Per-user fair scheduling (`FOR UPDATE SKIP LOCKED`), grid-anchored cadence, claim-lease heartbeats, atomic `MonitorResult` + `MonitorResultProcessing` commits, and `ResultProcessingWorker` with bounded exponential retries and poison-row isolation.
- **Incident Engine**: Per-monitor PostgreSQL advisory locks, watermark-based idempotency, configurable failure/recovery thresholds, partial unique constraint preventing duplicate `OPEN` incidents, and persisted/derived incident timelines.
- **Notifications & Real-Time UI**: Persistent notification events, unread counters, bounded-attempt delivery worker (`dry-run` or Gmail SMTP STARTTLS) with stale recovery, and authenticated WebSockets with `ping`/`pong` heartbeats, live UI toasts, and bounded per-user / global / queue limits (10 / 200 / 32).
- **Analytics & Retention**: 24h/7d/30d dashboard/monitor KPIs, p50/p95 latency, uptime/coverage metrics, automated daily UTC rollups (`daily_monitor_stats` with JSONB samples), insert-guard trigger, and cursor-gated raw-result pruning.
- **Public Status Pages**: Owner-managed published pages (`/status/:slug`), ETag/304 validation, process-local bounded cache, and safe public payloads (no monitor URLs or private metadata).
- **SSRF Protection**: DNS resolution with validation against private/loopback/metadata ranges and IP pinning before HTTP requests.
- **Rate Limiting**: Per-IP and per-user rate limits with proxy header support (`X-Forwarded-For`, `X-Real-IP`).
- **Quota System**: Configurable limits on monitors, active monitors, and status pages per user.

### Security
- JWT tokens with configurable expiration and refresh
- Argon2 password hashing (via `pwdlib`)
- OAuth state/nonce stored in database with TTL
- Secure, HttpOnly, SameSite=Lax cookies for OAuth state
- SSRF-safe outbound HTTP checks with DNS pinning
- Rate limiting with trusted proxy support

### Infrastructure
- Docker Compose stack (`api`, `db`, `migrate` profile)
- Alembic migrations with protected database guard
- Health endpoints (`/health/live`, `/health/ready`)
- PostgreSQL 16 with `psycopg` 3

### Testing
- 664 backend tests (Pytest)
- 313 frontend tests (Vitest + Testing Library + jsdom)
- Integration test coverage for core workflows
- Mutation-resistant test patterns (time injection, fake WebSocket)