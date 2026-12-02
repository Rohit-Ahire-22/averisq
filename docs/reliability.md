# Reliability, Background Workers & Data Guarantees

This document details Averisq's background workers, durable queues, recovery boundaries, analytics precision, retention safety, and public status-page caching.

---

## 1. Monitoring Scheduler (`scheduler.py`)

- **Due Selection & Fairness**: `claim_due_monitors` ranks active due monitors per `user_id` (`ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY next_check_at ASC, id ASC)`) and locks rows with `FOR UPDATE SKIP LOCKED`, preventing one user with many monitors from starving others.
- **Cadence Preservation**: `next_scheduled_check_at` anchors to the previous planned slot (`previous_check_at + interval`) and advances past any missed intervals without replaying missed slots in a burst.
- **Bounded Execution & Leases**:
  - Pool limits: `MONITOR_SCHEDULER_MAX_CONCURRENT_CHECKS` (4), `MONITOR_SCHEDULER_MAX_QUEUED_CHECKS` (8).
  - Deadline: `MONITOR_SCHEDULER_CHECK_DEADLINE_SECONDS` (30s); claim lease: `MONITOR_SCHEDULER_CLAIM_LEASE_SECONDS` (90s, validated `> check_deadline`).
  - Active checks renew `claim_expires_at` via a heartbeat using bounded PostgreSQL timeouts (`5s` statement, `1s` lock, `2s` pool).
- **Decoupled Post-Check Hook**: In `backend/app/main.py`, `create_scheduler()` passes `_durable_queue_owns_post_check` (a no-op) so the scheduler never runs downstream incident evaluation directly.
- **Shutdown**: `scheduler.stop()` signals shutdown and joins active futures cleanly via `asyncio.to_thread(scheduler.stop)` in FastAPI lifespan.

---

## 2. Durable Post-Check Queue & Worker (`monitoring.py`, `result_processing.py`)

- **Atomic Enqueue**: `check_monitor` adds both `MonitorResult` and `MonitorResultProcessing(status="PENDING", attempt_count=0, max_attempts=settings.monitor_post_check_max_attempts)` before a single `db.commit()`. A process crash after commit leaves durable work in PostgreSQL.
- **Worker Ownership & Lifecycle**: `ResultProcessingWorker` starts in FastAPI `lifespan()` when `MONITOR_POST_CHECK_WORKER_ENABLED=true` (production default). `start()` is idempotent while the daemon thread is alive.
- **Claiming, Retries & Poison Isolation**:
  - `claim_due_result_processing` selects `PENDING` (`next_attempt_at <= now`) or stale `PROCESSING` (`updated_at < now - stale_timeout_seconds`) rows using `FOR UPDATE SKIP LOCKED`.
  - Rows already at `attempt_count >= max_attempts` are marked `FAILED` (terminal poison isolation) without running downstream evaluation.
  - Otherwise `attempt_count += 1`, `status = "PROCESSING"`, and `claim_expires_at` is set.
  - Transient errors schedule exponential backoff (`retry_base_seconds * 2^(attempt_count - 1)`, capped at `retry_max_seconds`).
- **Bounded Shutdown**: `ResultProcessingWorker.stop(timeout_seconds=30.0) -> bool` sets `_stop_event`, joins up to 30 seconds, checks `thread.is_alive()`, logs a warning and returns `False` if still running (leaving `self._thread` intact), or clears `self._thread` and returns `True`. `lifespan()` logs stop vs timeout accordingly.

---

## 3. Incident Evaluator (`incident_evaluator.py`)

- **Serialization**: Acquires `pg_advisory_xact_lock` keyed by `monitor_id` and locks both the `Monitor` and `MonitorResult` rows (`FOR UPDATE`).
- **Watermark Idempotency**: Skips results older than or equal to `(monitor.last_evaluated_checked_at, monitor.last_evaluated_result_id)`.
- **State Transitions**:
  - Queries the latest `max(failure_threshold, recovery_threshold)` results up to `(result.checked_at, result.id)` ordered by `checked_at DESC, id DESC`.
  - Opens an `Incident` (`status="OPEN"`) when no `OPEN` incident exists (enforced by partial unique index `uq_incidents_one_open_per_monitor`) and `consecutive_failures >= failure_threshold`.
  - Resolves the `OPEN` incident (`status="RESOLVED"`) when `consecutive_successes >= recovery_threshold`.
- **Transactional Coupling**: Incident change, `NotificationEvent` + initial `NotificationDelivery`, monitor watermark update, and `MonitorResultProcessing(status="COMPLETED")` are committed in **one transaction**. WebSocket events (`incident.*`, `monitor.health.changed`, `notification.created`) are published only after commit succeeds.

---

## 4. Notification Delivery & Stale Recovery (`notification_delivery.py`, `notification_dispatcher.py`)

- **Claiming**: `claim_due_deliveries` claims `PENDING` or due `FAILED` (`next_retry_at <= now`) rows with `FOR UPDATE SKIP LOCKED`, sets `status = "PROCESSING"`, and increments `attempt_count += 1` once per claim.
- **Stale Recovery**: `reclaim_stale_processing` locks `PROCESSING` rows older than `NOTIFICATION_PROCESSING_TIMEOUT_SECONDS` (120s).
  - If `attempt_count >= max_attempts`: marks `PERMANENT_FAILED` (terminal) to prevent unbounded resubmission.
  - If `attempt_count < max_attempts`: resets to `PENDING` (`next_retry_at = None`).
- **Delivery Semantics**: At-least-once within `max_attempts` (5 by default). If a process crashes *after* provider acceptance (`GmailSmtpEmailProvider`) and *before* local commit, a retry may deliver again unless `attempt_count == max_attempts`, in which case stale reclaim marks it `PERMANENT_FAILED`.
- **Sanitization**: `sanitize_error_message` redacts credentials/sensitive fields before storing `last_error`.

---

## 5. WebSocket Lifecycle (`notification_websocket.py`)

- **Bounded Queues & Caps**: Per-user cap (`10`), global cap (`200`), per-connection `asyncio.Queue(maxsize=32)`. Overflowing queues or missed heartbeat pings trigger connection teardown (`1013` / cleanup).
- **Thread-Safe Publishing**: Background threads schedule sends onto the bound asyncio loop via `loop.call_soon_threadsafe(...)`.
- **Deterministic Shutdown**: `close_all()` blocks new registrations (`_closing = True`), closes all active connections with `1013 Server shutting down` using a 1s teardown timeout, cancels sender/receiver tasks, and drains queues.

---

## 6. Retention & Daily Rollups (`retention.py`)

- **Concurrency Lock**: `run_retention` acquires a session-level PostgreSQL advisory lock (`pg_try_advisory_lock`) so overlapping runs skip safely.
- **Insert-Guard Trigger**: `_assert_insert_guard` verifies `trg_monitor_results_retention_cursor` exists before mutating data.
- **Safe Ordering**:
  1. `rollup_daily_stats` advances the `daily_stats_cursor` one UTC day at a time up to today's UTC midnight, inserting/upserting `daily_monitor_stats` including exact `response_time_samples` (`JSONB`).
  2. Raw `monitor_results` older than `RETENTION_RAW_RESULTS_DAYS` (7d) are deleted in batches (`RETENTION_BATCH_SIZE = 1000`) **only if** `cursor >= raw_delete_cutoff`.
  3. Old `daily_monitor_stats` (30d), `RESOLVED` `incidents` (30d), `notification_events` (14d), and expired `rate_limit_counters` are pruned in batches.

---

## 7. Analytics Precision & Completeness (`analytics_service.py`)

- **Ranges**: `24h` (5-min buckets, raw), `7d` (1-hour buckets, raw), `30d` (1-day UTC buckets, hybrid `daily_monitor_stats` + raw tail).
- **Exact Fractional Means & Percentiles**: `_aggregate_rollup_rows` uses `response_time_samples` only when non-null, integer-parseable, and `len(samples) == successful_checks`. Average latency uses float division (preserving fractional means).
- **Explicit Incompleteness (`data_complete`)**:
  - `24h` / `7d`: `data_complete` is `False` if the range exceeds `RETENTION_RAW_RESULTS_DAYS`.
  - `30d`: `data_complete` is `False` if `range_start` predates `RETENTION_DAILY_STATS_DAYS`, or if any rollup row with `successful_checks > 0` lacks complete `response_time_samples` (`samples_complete = False`), or lacks `last_checked_at` when `total_checks > 0`.
  - Missing sample arrays fall back to stored integer `avg_response_time_ms` for weighted averages while explicitly marking `data_complete = False`; if no usable average exists, `average_response_time_ms` is `None`.

---

## 8. Public Status-Page Caching (`status_page_service.py`, `api/status_pages.py`)

- **Effective TTL**: `T = min(30, max(0, STATUS_PAGE_CACHE_TTL_SECONDS))` (default `15`s, hard cap `30`s).
- **HTTP Headers**: `Cache-Control: public, max-age=T, must-revalidate` and `ETag: "<sha256>"` (`If-None-Match` returns `304`). Missing/unpublished pages return `404` with `Cache-Control: no-store`.
- **Process-Local Cache & Staleness**: Cached in an in-process `OrderedDict` (max 512 entries), invalidated on status-page mutations and monitor updates/checks. An invalidation can race with an in-flight cache insert, so client-visible staleness can approach `~2T` (~30s at default, ~60s at max) and separate processes may briefly disagree.
