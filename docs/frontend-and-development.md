# Frontend, Local Development & Testing

This guide covers the React 19 frontend architecture, local host development setup, test execution (with database safety boundaries), and troubleshooting.

---

## Part 1 — Frontend Architecture (`frontend/`)

Built with **React 19**, **Vite 8**, **Tailwind CSS 4**, **React Router 7**, and **Axios 1**.

### 1.1 Directory Layout

```text
frontend/src/
├── api/            # Axios client, tokenStorage, auth, account, monitors, monitorResults, analytics, incidents, notifications, statusPages, notificationsWebSocket
├── components/     # Reusable UI components grouped by domain (analytics, common, incidents, monitors, notifications)
├── context/        # AuthContext, NotificationRealtimeContext, NotificationToastContext
├── layouts/        # AuthLayout, DashboardLayout
├── pages/          # Route page components
├── routes/         # ProtectedRoute & GuestRoute
├── test/           # Vitest setup
├── utils/          # formatters, limits, redirects, notificationFormatters, notificationDebug
├── App.jsx         # Route definitions & top-level providers
└── main.jsx        # React root & BrowserRouter + AuthProvider
```

### 1.2 Routing (`src/App.jsx`, `src/routes/ProtectedRoute.jsx`)

| Path | Guard | Page Component | Purpose |
|---|---|---|---|
| `/` | Public | `LandingPage` | Product overview without opening an authenticated WebSocket. |
| `/login` | `GuestRoute` | `Login` | Email/password login and Google/GitHub OAuth entry points. |
| `/register` | `GuestRoute` | `Register` | Account registration (`POST /api/v1/auth/register`). |
| `/oauth/callback` | Public | `OAuthCallback` | Exchanges one-time `code` (`POST /api/v1/auth/oauth/exchange`) and stores JWT. |
| `/status/:slug` | Public | `PublicStatusPage` | Read-only status page with browser-local timestamps and stale indicator. |
| `/dashboard` | `ProtectedRoute` | `Dashboard` | Monitor list, create/edit/delete, dashboard analytics (`24h`/`7d`/`30d`), recent checks feed. |
| `/monitors/:monitorId` | `ProtectedRoute` | `MonitorDetail` | Monitor stats, analytics, check history with filters/pagination, monitor incidents. |
| `/incidents` | `ProtectedRoute` | `Incidents` | Owner-scoped incident list with status filters (`OPEN`/`RESOLVED`). |
| `/incidents/:incidentId` | `ProtectedRoute` | `IncidentDetail` | Incident details and persisted/derived event timeline. |
| `/notifications` | `ProtectedRoute` | `Notifications` | Notification feed, filters, read-all/mark-read actions, and delivery history. |
| `/settings` | `ProtectedRoute` | `Settings` | Email verification status/requests, email change, and incident alert preferences. |
| `/status-pages` | `ProtectedRoute` | `StatusPages` | Create, edit, publish/unpublish, preview, and copy URLs for status pages. |

Unmatched routes redirect to `/dashboard`.

### 1.3 Authentication, Axios & Real-Time WebSockets

- **Token Storage**: `tokenStorage.js` stores the JWT in `localStorage` under `averisq_access_token`.
- **Axios Interceptors (`src/api/axios.js`)**: Attaches `Authorization: Bearer <token>`, dispatches `averisq:unauthorized` on HTTP `401` (clearing the token and redirecting to `/login` with `redirect_to`), and maps `422` validation arrays and `429` `Retry-After` headers to actionable UI errors.
- **WebSocket Client (`src/api/notificationsWebSocket.js`, `src/context/NotificationRealtimeContext.jsx`)**:
  - Uses `VITE_WS_BASE_URL` or `VITE_API_BASE_URL` (default `/api/v1/notifications/ws`).
  - Sends `{"type": "auth", "token": "..."}`, responds `pong` to server `ping` heartbeats, reconnects with exponential backoff (`1s` → `30s`) on transient drops, stops on permanent auth close codes (`4400`, `4401`), and deduplicates events (`MAX_SEEN_NOTIFICATION_IDS = 500`).
  - `Dashboard`, `MonitorDetail`, `Incidents`, `IncidentDetail`, and `Notifications` subscribe to live events; `NotificationToastContext` renders dismissible incident toasts on protected routes.
- **UI States**: Pages handle loading, empty, error-with-retry, `data_complete=false`, `insufficient_history`, and `is_stale` states explicitly.

---

## Part 2 — Local Development & Testing

### 2.1 Prerequisites

- **Python**: 3.13 (`backend/venv/`)
- **Node.js**: `>= 20.19.0` with `npm`
- **PostgreSQL**: 16 (local server or Docker `postgres:16-alpine`)

### 2.2 Local Startup

1. **Backend**:
   ```powershell
   cd backend
   Copy-Item .env.example .env
   # Edit .env to set DATABASE_URL, TEST_DATABASE_URL (averisq_test_db), and a random JWT_SECRET_KEY
   .\venv\Scripts\alembic.exe upgrade head
   .\venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
   ```
2. **Frontend**:
   ```powershell
   cd frontend
   npm install
   Copy-Item .env.example .env.local
   npm run dev
   ```
   Open `http://127.0.0.1:5173`. Vite proxies `/api` (HTTP and WebSocket) to `http://127.0.0.1:8000`.

### 2.3 Manual Monitor Testing Note (SSRF Policy)

Because `validate_and_pin_url` blocks `127.0.0.1`, `localhost`, and private RFC1918/Docker IPs (`MONITOR_PRIVATE_TARGET_POLICY=block`), manual live monitor testing requires an external public HTTPS endpoint (there is no manual "run check now" API route; checks run on the scheduler's interval).

### 2.4 Running Tests & Static Checks

#### Backend (`averisq_test_db` Guard)
`backend/tests/conftest.py` disables all four background workers before importing `app.main` and refuses to run unless `TEST_DATABASE_URL` targets `averisq_test_db`.

```powershell
cd backend
.\venv\Scripts\pytest.exe --ignore=tests/test_retention_postgres.py --ignore=tests/test_oauth_races.py -q
.\venv\Scripts\python.exe -m compileall -q app tests
```

*(Note: `test_retention_postgres.py` and `test_oauth_races.py` manage scratch databases outside `averisq_test_db` and are excluded when running strictly under the `averisq_test_db` guard.)*

#### Frontend
```powershell
cd frontend
npm test -- --run
npm run build
```

---

## Part 3 — Troubleshooting

| Symptom | Likely Cause | Resolution |
|---|---|---|
| `Refusing to run tests against an unsafe database` | `TEST_DATABASE_URL` does not target `averisq_test_db`. | Point `TEST_DATABASE_URL` at `averisq_test_db`. |
| `Refusing to run Alembic against protected database 'sentinel_db'` | `DATABASE_URL` targets `sentinel_db`. | Target your development/Docker DB; never bypass unless performing an intentional reviewed migration. |
| `503 Rate limit service unavailable` | `rate_limit_counters` table missing or DB unreachable. | Verify PostgreSQL is running and migrations up to `e5c9a7b1d3f2` are applied. |
| WebSocket closes with `1008 Origin not allowed` | Frontend origin not in `ALLOWED_ORIGINS`. | Add the frontend origin to `ALLOWED_ORIGINS` in backend config. |
| `Post-check result processing worker shutdown timed out` | An in-flight check evaluation exceeded the 30s join timeout during shutdown. | Inspect logs for slow DB/evaluation queries; the daemon thread terminates when `run_once()` finishes or process exits. |
| Public status page shows old status briefly | Process-local cache (`~2T` staleness ceiling) or browser ETag revalidation. | Wait up to `2 * min(30, STATUS_PAGE_CACHE_TTL_SECONDS)` or verify invalidation on single-process backend. |
