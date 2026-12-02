# API Reference

All endpoints are served by the FastAPI application (`backend/app/main.py`). Authenticated endpoints require `Authorization: Bearer <jwt>` unless noted otherwise.

---

## 1. Health & Root

| Method | Path | Auth | Rate Limit | Purpose |
|---|---|---|---|---|
| `GET` | `/` | None | None | Welcome response (`{"message": "Welcome to Averisq"}`). |
| `GET` | `/health/live` | None | None | Liveness probe (`200 {"status": "ok"}`). |
| `GET` | `/health/ready` | None | None | Readiness probe; runs `SELECT 1`. Returns `200 {"status": "ready"}` or `503 {"status": "unavailable", "detail": "Service unavailable"}`. |

---

## 2. Authentication (`/api/v1/auth`)

### `POST /api/v1/auth/register`
- **Auth**: None | **Rate Limit**: `REGISTER_POLICY` (3/min per IP)
- **Request Body (`UserCreate`)**: `{ "email": EmailStr, "password": str (8..128) }`
- **Responses**:
  - `201 Created` (`UserRead`): `{ "id": UUID, "email": str, "created_at": datetime | null }`
  - `409 Conflict`: Email already registered.
  - `422 Unprocessable Entity`: Invalid email or password length.

### `POST /api/v1/auth/login`
- **Auth**: None | **Rate Limit**: `LOGIN_POLICY` (5/min per IP)
- **Request Body (`UserLogin`)**: `{ "email": EmailStr, "password": str (8..128) }`
- **Responses**:
  - `200 OK` (`TokenResponse`): `{ "access_token": str, "token_type": "bearer" }`
  - `401 Unauthorized`: Invalid email or password (`WWW-Authenticate: Bearer`).

---

## 3. OAuth (`/api/v1/auth/oauth`)

All OAuth endpoints apply `OAUTH_POLICY` (10/min per IP).

### `GET /api/v1/auth/oauth/{provider}/authorize`
- **Path**: `provider` (`google` or `github`) | **Query**: `redirect_to` (optional relative path)
- **Behavior**: Creates DB-backed `OAuthAuthState`, sets `HttpOnly` cookie `averisq_oauth_state` (`path=/api/v1/auth/oauth`), returns `200 { "authorization_url": str }`. Returns `503` if provider is not configured, `400`/`404` for unsupported provider.

### `GET /api/v1/auth/oauth/{provider}/callback`
- **Query**: `code`, `state`, `error`
- **Behavior**: Verifies state against `averisq_oauth_state` cookie and DB row, exchanges code with provider, validates Google OIDC ID token or GitHub verified email, resolves/creates user without merging existing password accounts, deletes state cookie, and `302` redirects to `{FRONTEND_BASE_URL}/oauth/callback?provider=...&code=...` (or `&error=...`).

### `POST /api/v1/auth/oauth/exchange`
- **Request Body (`OAuthExchangeRequest`)**: `{ "code": str }`
- **Behavior**: Atomically consumes one-time exchange code and returns `200 { "access_token": str, "token_type": "bearer" }`.

---

## 4. Account Email & Preferences (`/api/v1/account`)

Requires JWT (`get_current_user`) and `AUTHENTICATED_POLICY` (120/min per user).

| Method | Path | Request Body | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/v1/account/email` | — | `200 EmailStatusResponse`: `{ email, email_verified, email_verified_at, pending_email }` | Returns current verification status. |
| `GET` | `/api/v1/account/email/preferences` | — | `200 EmailPreferencesResponse`: `{ master_enabled, incident_opened_enabled, incident_resolved_enabled }` | Lazily creates default row (`false`). |
| `PATCH` | `/api/v1/account/email/preferences` | `EmailPreferencesUpdate` (all 3 booleans) | `200 EmailPreferencesUpdated` | Updates user email notification toggles. |
| `POST` | `/api/v1/account/email/verification/request` | — | `202 EmailRequestAccepted`: `{ message }` | Sends verification email; generic message even on cooldown/error. |
| `POST` | `/api/v1/account/email/verification/resend` | — | `202 EmailRequestAccepted` | Alias of verification request. |
| `POST` | `/api/v1/account/email/change` | `EmailChangeRequest`: `{ new_email }` | `202 EmailRequestAccepted` | Initiates verification for pending new email. |
| `POST` | `/api/v1/account/email/verification/confirm` | `EmailVerificationConfirm`: `{ token }` | `200 EmailVerificationResult`: `{ verified: true, email }` | `400` if token invalid/expired/used. |

---

## 5. Monitors, Results & Statistics (`/api/v1/monitors`)

Requires JWT and `AUTHENTICATED_POLICY`. All queries and mutations are strictly owner-scoped (`user_id == current_user.id`); unowned IDs return `404`.

### Monitor CRUD
- `POST /api/v1/monitors/` → `201 MonitorResponse` (or `409` on quota exceeded / constraint conflict, `422` on SSRF/header/body validation failure).
  - Request (`MonitorCreate`): `name` (1..100), `url` (HttpUrl, SSRF-validated), `interval` (`60..3600`, default `300`), `failure_threshold` (`1..100`, default `3`), `recovery_threshold` (`1..100`, default `2`), `method` (`GET|POST|PUT|PATCH|DELETE|HEAD`, default `GET`), `timeout_seconds` (`1..15`, default `10`), `expected_status_code` (`100..599 | null`), `request_headers` (`dict[str, str]`, max 10 entries, blocks `Authorization`, `Cookie`, `Host`, etc., and secret-like header names), `request_body` (`str | null`, max 4096 bytes, no null bytes).
  - Response (`MonitorResponse`): `id, name, url, interval, status, failure_threshold, recovery_threshold, method, timeout_seconds, expected_status_code, request_headers, has_request_body`.
- `GET /api/v1/monitors/?limit=10&offset=0` → `200 MonitorListResponse` (`limit` 1..100, `offset >= 0`).
- `GET /api/v1/monitors/{monitor_id}` → `200 MonitorResponse` | `404`.
- `PATCH /api/v1/monitors/{monitor_id}` (`MonitorUpdate`, supports partial updates including `status: "active" | "paused"`) → `200 MonitorResponse` | `404` | `409`.
- `DELETE /api/v1/monitors/{monitor_id}` → `204 No Content` | `404`.

### Monitor Results, Statistics & Monitor-Scoped Incidents
- `GET /api/v1/monitors/{monitor_id}/results`
  - Query: `limit` (`1..50`, default `20`), `offset >= 0`, `is_success: bool`, `status_class` (`2xx|3xx|4xx|5xx|network`), `checked_after: datetime`, `checked_before: datetime`.
  - Response: `200 MonitorResultListResponse` (`items: MonitorResultResponse[]`, `total`, `limit`, `offset`).
- `GET /api/v1/monitors/{monitor_id}/results/{result_id}`
  - Response: `200 MonitorResultDetailResponse` (adds `monitor_name`, `monitor_url`, `error_category`) | `404`.
- `GET /api/v1/monitors/{monitor_id}/statistics`
  - Response: `200 MonitorStatisticsResponse` (`total_checks, successful_checks, failed_checks, success_rate_percentage, average_response_time_ms`) | `404`.
- `GET /api/v1/monitors/{monitor_id}/incidents?limit=10&offset=0&status=OPEN|RESOLVED`
  - Response: `200 IncidentListResponse` | `404`.

---

## 6. Incidents (`/api/v1/incidents`)

Requires JWT and `AUTHENTICATED_POLICY`. Strictly owner-scoped (`404` if not owned).

- `GET /api/v1/incidents/?limit=10&offset=0&status=OPEN|RESOLVED` → `200 IncidentListResponse`.
- `GET /api/v1/incidents/{incident_id}` → `200 IncidentResponse` (`id, monitor_id, status, opened_at, resolved_at, failure_reason`) | `404`.
- `GET /api/v1/incidents/{incident_id}/timeline` → `200 IncidentTimelineResponse` (`incident_id, events[], result_count, truncated`) | `404`.

---

## 7. Analytics (`/api/v1/analytics`)

Requires JWT and `ANALYTICS_POLICY` (20/min per user).

- `GET /api/v1/analytics/dashboard?range=24h|7d|30d` → `200 DashboardAnalyticsResponse`
  - Contains `range`, `from`, `to`, `bucket_minutes` (5 / 60 / 1440), `generated_at`, `definitions`, `data_complete`, `kpis` (`DashboardKpis`), `monitors` (`MonitorHealth[]`), `series` (`AnalyticsBucket[]`), and `recent_activity` (`RecentActivity`).
- `GET /api/v1/analytics/monitors/{monitor_id}?range=24h|7d|30d` → `200 MonitorAnalyticsResponse` | `404`.
- `GET /api/v1/analytics/recent-checks?limit=50&monitor_id=<uuid>` (`limit` 1..100) → `200 RecentChecksResponse` (`generated_at, checks[]`).

---

## 8. Notifications (`/api/v1/notifications`)

### REST Endpoints (JWT + `AUTHENTICATED_POLICY`)
- `GET /api/v1/notifications/?limit=10&offset=0&event_type=&monitor_id=&incident_id=` → `200 NotificationListResponse`.
- `GET /api/v1/notifications/unread-count` → `200 { "unread_count": int }`.
- `POST /api/v1/notifications/read-all` → `200 { "updated_count": int }`.
- `GET /api/v1/notifications/{notification_id}` → `200 NotificationDetailResponse` (includes `deliveries: NotificationDeliveryResponse[]`) | `404`.
- `POST /api/v1/notifications/{notification_id}/read` → `200 NotificationResponse` | `404`.

### WebSocket Endpoint: `WS /api/v1/notifications/ws`

1. **Origin Check**: If `Origin` header is present and not in `ALLOWED_ORIGINS`, closes immediately with code `1008` (`Origin not allowed`).
2. **Authentication Handshake**: Accepts socket; client must send `{"type": "auth", "token": "<JWT>"}` within `NOTIFICATION_WS_AUTH_TIMEOUT_SECONDS` (5s) and `<= NOTIFICATION_WS_MAX_MESSAGE_BYTES` (4096 bytes).
   - Malformed message → `4400`
   - Message too large → `4409`
   - Invalid/expired JWT or unknown user → `4401`
   - Auth timeout → `4408`
   - Per-user (10) or global (200) cap reached → `1013`
3. **Auth Acknowledgment**: Server sends `{"type": "auth_ok"}`.
4. **Heartbeat**: Server sends `{"type": "ping"}` every `NOTIFICATION_WS_PING_INTERVAL_SECONDS` (25s); client responds with `{"type": "pong"}`. Missing/stale responses trigger connection cleanup.
5. **Server Push Event Types**:
   - `notification.created` (`NotificationWebSocketMessage`)
   - `notification.read` (`NotificationReadMessage`)
   - `notifications.read_all` (`NotificationsReadAllMessage`)
   - `notification.updated` (`NotificationUpdatedEvent`)
   - `monitor.check.created` (`MonitorCheckEvent`)
   - `monitor.created` / `monitor.updated` / `monitor.deleted` (`MonitorConfigEvent`)
   - `monitor.health.changed` (`MonitorHealthChangedEvent`)
   - `incident.opened` / `incident.resolved` / `incident.updated` (`IncidentChangedEvent`)
6. **Client Reconnection (`NotificationWebSocketClient`)**: Does not reconnect on permanent auth failures (`4400`, `4401`); uses exponential backoff (`1s` to `30s`) on transient disconnects.

---

## 9. Status Pages (`/api/v1/status-pages`)

### Public Endpoint (Unauthenticated, `PUBLIC_STATUS_PAGE_POLICY`: 30/min per IP)
- `GET /api/v1/status-pages/public/{slug}?incident_limit=10&incident_offset=0` (`incident_limit` 1..100, `incident_offset` 0..10000)
  - Returns `200 PublicStatusPageResponse` (`name, description, slug, is_published, overall_status, last_updated_at, generated_at, last_check_at, is_stale, monitors[], incidents[], incident_total, incident_limit, incident_offset`). Excludes internal monitor URLs and private user metadata.
  - Headers: `Cache-Control: public, max-age=T, must-revalidate` (where `T = min(30, max(0, STATUS_PAGE_CACHE_TTL_SECONDS))`) and `ETag: "<sha256>"`.
  - Supports `If-None-Match` → `304 Not Modified`.
  - Unpublished or missing slug → `404` with `Cache-Control: no-store`.

### Owner Management Endpoints (JWT + `AUTHENTICATED_POLICY`)
- `GET /api/v1/status-pages/?limit=10&offset=0` → `200 StatusPageListResponse`.
- `POST /api/v1/status-pages/` (`StatusPageCreate`: `name`, `description`, `slug`, `monitor_ids`, `is_published`) → `201 StatusPageResponse` | `409` (slug conflict or quota exceeded) | `422` (invalid monitors).
- `GET /api/v1/status-pages/{status_page_id}` → `200 StatusPageResponse` | `404`.
- `PATCH /api/v1/status-pages/{status_page_id}` → `200 StatusPageResponse` | `404` | `409` | `422`.
- `DELETE /api/v1/status-pages/{status_page_id}` → `204` | `404`.
- `POST /api/v1/status-pages/{status_page_id}/publish` → `200 StatusPageResponse` | `404`.
- `POST /api/v1/status-pages/{status_page_id}/unpublish` → `200 StatusPageResponse` | `404`.

---

## 10. Common Error Responses

- `401 Unauthorized`: Missing, invalid, or expired JWT.
- `409 Conflict`: Uniqueness/constraint conflict or user resource quota exceeded (`detail.code == "quota_exceeded"`).
- `413 Content Too Large`: Request body exceeds `MAX_REQUEST_BODY_BYTES`.
- `422 Unprocessable Entity`: Pydantic request/query validation failure.
- `429 Too Many Requests`: Rate limit exceeded (`Retry-After`, `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`).
- `503 Service Unavailable`: Database readiness failure or rate-limit store unavailable (`Retry-After`).
