# ADR 0001: Durable Post-Check Processing Queue

## Status
Accepted

## Context
Synthetic monitoring requires executing HTTP checks on schedules and reliably processing results to detect incidents. Process restarts, crashes, or deployments must not lose check results or incident transitions.

## Decision
Use a two-table atomic commit pattern in PostgreSQL:
- `monitor_results` - immutable check outcomes (status, latency, timestamps)
- `monitor_result_processing` - work queue with states (PENDING, CLAIMED, COMPLETED, FAILED, RETRY_SCHEDULED)

The scheduler inserts both rows in a single transaction. `ResultProcessingWorker` claims work with `FOR UPDATE SKIP LOCKED`, processes with bounded exponential backoff retries, and isolates poison rows after max retries.

## Consequences
- ✅ Zero data loss on process restart
- ✅ Idempotent incident evaluation via watermark advancement
- ✅ Testable with time-injected `now` parameter
- ⚠️ Requires PostgreSQL advisory locks for per-monitor incident serialization
- ⚠️ Retry scheduling uses wall-clock time; clock skew affects retry delays

## References
- `backend/app/services/monitor_result_service.py:check_monitor`
- `backend/app/services/result_processing.py:_process_result`
- `backend/app/services/scheduler.py:MonitorScheduler`

---

# ADR 0002: SSRF-Safe Outbound HTTP Checks

## Status
Accepted

## Context
Monitoring arbitrary user-supplied URLs creates SSRF risk. Attackers could target internal metadata services (169.254.169.254), private RFC1918 ranges, or loopback addresses.

## Decision
Validate every target URL before HTTP request:
1. Parse URL and resolve hostname to IP(s) via `socket.getaddrinfo`
2. Reject if any resolved IP is private (10/8, 172.16/12, 192.168/16), loopback (127/8), link-local (169.254/16), or metadata (169.254.169.254)
3. Pin the resolved IP and send request to `http://<ip>/<path>` with `Host` header set to original hostname
4. Enforce timeout (1-15s) and redirect limits

## Consequences
- ✅ Prevents SSRF against internal services
- ✅ IPv6 supported via dual-stack resolution
- ⚠️ DNS rebinding still possible between resolution and connect (mitigated by short TTL and IP pinning)
- ⚠️ Adds ~10-50ms latency per check for DNS resolution

## References
- `backend/app/core/url_safety.py:resolve_and_validate_target`
- `backend/app/services/monitoring.py:check_monitor`

---

# ADR 0003: Honest Historical Analytics with Data Completeness Flag

## Status
Accepted

## Context
Long-range analytics (30-day) combine daily rollups (pre-aggregated) with raw tail checks. Users must know when historical samples are missing due to retention policies.

## Decision
Report `data_complete` boolean in all analytics responses:
- For 30-day range: `data_complete = False` when rollup cursor < `current_time - retention_raw_results_days`
- For 7-day/24h ranges: `data_complete = True` (always within raw retention window)
- Frontend displays "partial data" indicator when `data_complete = False`

## Consequences
- ✅ Users never misinterpret incomplete data as complete
- ✅ Retention pruning never silently degrades analytics quality
- ⚠️ Requires cursor-tracking table (`retention_state`) updated by rollup job
- ⚠️ 30-day dashboard shows `data_complete: false` until first rollup completes

## References
- `backend/app/services/analytics_service.py:_monthly_context`
- `backend/app/services/retention.py:RetentionService`

---

# ADR 0004: Single-Process WebSocket and Cache Topology

## Status
Accepted

## Context
WebSocket connections and public status-page cache are process-local. Running multiple backend workers requires external pub/sub and shared cache.

## Decision
- `NotificationConnectionManager` holds connections in memory per process
- Public status cache uses `OrderedDict` with TTL (max 512 entries)
- Document limitation: `--workers > 1` or `--scale api=2` unsupported until Redis added
- Free-tier deployments (single replica) work correctly

## Consequences
- ✅ Simple deployment for free tier (Render, Fly.io, Railway single instance)
- ✅ No external Redis dependency for core features
- ⚠️ Horizontal scaling requires Redis pub/sub for WebSockets and shared cache
- ⚠️ Status page cache staleness up to ~2x TTL under load

## References
- `backend/app/services/notification_websocket.py:NotificationConnectionManager`
- `backend/app/services/status_page_service.py:StatusPageService`
- `docs/deployment.md#6-current-limitations--free-tier-considerations`

---

# ADR 0005: OAuth Cookie Path and Proxy Rate Limiting

## Status
Accepted

## Context
OAuth state cookies need correct `Path` attribute. Rate limiting behind reverse proxy must track real client IPs.

## Decision
- OAuth cookies: `Path=/` (not `/api/v1/oauth/...`) so browser sends cookie on redirect back to frontend origin
- Rate limiting: Read `X-Forwarded-For` / `X-Real-IP` headers when `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS` configured
- First non-trusted IP in `X-Forwarded-For` chain used as client identifier

## Consequences
- ✅ OAuth flow works across subdomain/frontend origins
- ✅ Rate limits track real users behind CDN/proxy
- ⚠️ Misconfigured `TRUSTED_PROXY_IPS` allows IP spoofing

## References
- `backend/app/api/auth.py:oauth_login`
- `backend/app/core/rate_limit.py:RateLimiter.get_client_ip`

---

# ADR 0006: WebSocket Queue Overflow - Drop Oldest, Not Close

## Status
Accepted

## Context
High-volume notification bursts could overflow per-connection queues (max 32). Previous behavior closed connection with code 1013.

## Decision
On queue full: drop oldest message (`get_nowait`), enqueue new message. Only close with 1013 if still full after drop (should not happen with size 32).

## Consequences
- ✅ Connection survives transient bursts
- ✅ Newer notifications prioritized (more relevant)
- ✅ Other users' connections unaffected (per-user queues)
- ⚠️ Oldest notification lost (acceptable for incident notifications where latest state matters)

## References
- `backend/app/services/notification_websocket.py:_enqueue_for_user`
- `backend/tests/test_notification_websocket.py:test_queue_overflow_drops_oldest_and_isolates_other_users`

---

# ADR 0007: Result Processing Retry Uses Injected Time

## Status
Accepted

## Context
Retry scheduling used `datetime.now(timezone.utc)` directly, making tests non-deterministic and vulnerable to clock skew.

## Decision
Pass `now: datetime` parameter through call chain (`process_available_result_processing` → `_process_result` → `_schedule_retry`). Tests inject fixed timestamps.

## Consequences
- ✅ Deterministic retry timing in tests
- ✅ No clock-skew issues in production
- ⚠️ Requires threading discipline (all callers must pass `now`)

## References
- `backend/app/services/result_processing.py:_process_result`
- `backend/app/services/result_processing.py:_schedule_retry`