# Owner's Learning Guide

This learning-oriented guide walks through Averisq end-to-end—tracing a single monitor check from PostgreSQL schedule claim to live UI toast—and explains the key engineering patterns protecting the system.

---

## 1. End-to-End Trace: From Scheduled Check to Live UI Toast

1. **Scheduling (`backend/app/services/scheduler.py`)**:
   - Every `5s` (`MONITOR_SCHEDULER_POLL_INTERVAL_SECONDS`), `MonitorScheduler` polls `monitors` for active rows where `next_check_at <= now` and no active claim lease exists.
   - It uses `ROW_NUMBER() OVER (PARTITION BY user_id ...)` + `FOR UPDATE SKIP LOCKED` so every user gets fair access to worker slots and overlapping polls never claim the same monitor twice.
   - `next_check_at` advances to the next grid-aligned slot immediately on claim so slow checks do not cause drift or bursty catch-up.

2. **SSRF-Safe HTTP Check & Atomic Enqueue (`backend/app/core/url_safety.py`, `backend/app/services/monitoring.py`)**:
   - The thread-pool worker calls `check_monitor(db, monitor)`.
   - `validate_and_pin_url` resolves DNS (bounded to `5s`), rejects private/loopback/metadata IPs, and pins the `httpx` connection to the validated IP while preserving `Host` and TLS SNI. Redirects are disabled (`follow_redirects=False`) and body reads stop at `64 KiB`.
   - `check_monitor` writes **both** the `MonitorResult` row and a `MonitorResultProcessing(status="PENDING")` row in **one `db.commit()`**.
   - Immediately after commit, it invalidates the local public status-page cache for any status pages containing that monitor and pushes a `monitor.check.created` WebSocket event.

3. **Durable Post-Check Evaluation (`backend/app/services/result_processing.py`, `backend/app/services/incident_evaluator.py`)**:
   - `ResultProcessingWorker` polls `monitor_result_processing` every `5s`, claiming `PENDING` or stale `PROCESSING` rows with `FOR UPDATE SKIP LOCKED` and incrementing `attempt_count`.
   - It calls `evaluate_completed_check(db, monitor_id, result_id)`.
   - The evaluator acquires `pg_advisory_xact_lock(monitor_id)` and locks the `Monitor` row (`FOR UPDATE`).
   - If the result is older than or equal to the monitor's persisted watermark (`last_evaluated_checked_at`, `last_evaluated_result_id`), it skips evaluation and marks the work row `COMPLETED`.
   - Otherwise, it counts consecutive failures/successes from persisted `MonitorResult` history:
     - Crossing `failure_threshold` with no `OPEN` incident creates an `Incident(status="OPEN")` + `NotificationEvent` + `NotificationDelivery(status="PENDING")`.
     - Crossing `recovery_threshold` with an `OPEN` incident marks it `RESOLVED` + creates a `NotificationEvent` + `NotificationDelivery(status="PENDING")`.
   - The incident change, notification records, monitor watermark, and `MonitorResultProcessing(status="COMPLETED")` commit atomically together. Post-commit, `incident.*`, `monitor.health.changed`, and `notification.created` events are pushed over WebSockets.

4. **Notification Delivery (`backend/app/services/notification_delivery.py`, `backend/app/services/notification_dispatcher.py`)**:
   - `NotificationDispatcher` polls `notification_deliveries` for `PENDING` or due `FAILED` rows, reclaims stale `PROCESSING` rows (marking any at `attempt_count >= max_attempts` as `PERMANENT_FAILED`), sends via `DryRunNotificationProvider` or `EmailNotificationProvider` (Gmail SMTP), and publishes `notification.updated` over WebSockets.

5. **Frontend Real-Time Update (`frontend/src/context/NotificationRealtimeContext.jsx`)**:
   - The browser's single `NotificationWebSocketClient` receives `monitor.check.created`, `incident.opened`, and `notification.created`.
   - `Dashboard` and `MonitorDetail` silently refresh analytics and recent checks; `NotificationToastContext` pops up an actionable toast linking straight to `/incidents/:incidentId`.

---

## 2. Five Key Engineering Patterns in Averisq

1. **Why `check_monitor` and `evaluate_completed_check` Use Separate Transactions**:
   - Keeping check persistence and incident evaluation in separate commits guarantees that every completed HTTP check is preserved even if downstream incident/notification processing hits a transient DB error. `MonitorResultProcessing` bridges the two commits durably so no check is lost on crash.
2. **Why Watermarks + Advisory Locks Exist**:
   - Checks can complete slightly out of order under concurrency. The monitor-keyed `pg_advisory_xact_lock` serializes evaluation per monitor, and the watermark prevents an older check from overwriting state already evaluated by a newer check.
3. **Why Stale Recovery Checks `attempt_count >= max_attempts`**:
   - Claiming a row increments `attempt_count` *before* calling an external provider (e.g., SMTP). If a worker crashes after SMTP accepts the email but before the DB commits `DELIVERED`, checking `attempt_count >= max_attempts` during stale reclaim prevents infinite duplicate email sends.
4. **Why Retention Uses an Insert-Guard Trigger + Cursor**:
   - Raw `monitor_results` cannot be safely deleted until `daily_monitor_stats` has rolled up those UTC days. `retention_state` tracks the exact rolled-up UTC midnight cursor, and `trg_monitor_results_retention_cursor` prevents old backdated inserts from corrupting already-rolled-up days.
5. **Why `avg_response_time_ms` Stores Both Integer Aggregates and `response_time_samples`**:
   - Averaging daily integer averages across days introduces rounding error and cannot compute accurate global `p50`/`p95` percentiles. Storing `response_time_samples` (`JSONB`) enables exact fractional means and percentiles across 30 days, while `data_complete=False` explicitly signals when legacy rollups lack samples.

---

## 3. Safe Habits When Extending Averisq

- **Adding a New Endpoint**: Always enforce `get_current_user`, filter queries by `user_id == current_user.id`, attach the appropriate `rate_limit` policy, and add negative ownership (`404`) tests.
- **Adding a Migration**: Never edit existing migrations; generate a new revision descending from the current head (`e5c9a7b1d3f2`), inspect `upgrade()` and `downgrade()`, and test against `averisq_test_db` or a dev DB.
- **Changing Background Workers**: Keep `MONITOR_*_ENABLED=false` defaults in `backend/tests/conftest.py` so `TestClient` tests never spawn live background threads.
