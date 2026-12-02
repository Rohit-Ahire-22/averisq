# Frontend Guide

The Averisq frontend (`frontend/`) is a React 19 single-page application built with Vite 8, Tailwind CSS 4, React Router 7, and Axios 1.

---

## 1. Directory Structure

```text
frontend/src/
├── api/            # Axios client, tokenStorage, auth, account, monitors, monitorResults, analytics, incidents, notifications, statusPages, notificationsWebSocket
├── components/     # Reusable UI components grouped by domain (analytics, common, incidents, monitors, notifications)
├── context/        # AuthContext, NotificationRealtimeContext, NotificationToastContext
├── layouts/        # AuthLayout, DashboardLayout
├── pages/          # Route page components (LandingPage, Login, Register, OAuthCallback, Dashboard, MonitorDetail, Incidents, IncidentDetail, Notifications, Settings, StatusPages, PublicStatusPage)
├── routes/         # ProtectedRoute & GuestRoute
├── test/           # Vitest setup
├── utils/          # formatters, limits, redirects, notificationFormatters, notificationDebug
├── App.jsx         # Route definitions & top-level providers
└── main.jsx        # React root & BrowserRouter + AuthProvider
```

---

## 2. Routing (`src/App.jsx`, `src/routes/ProtectedRoute.jsx`)

| Path | Guard | Page Component | Purpose |
|---|---|---|---|
| `/` | Public | `LandingPage` | Product overview without opening an authenticated WebSocket. |
| `/login` | `GuestRoute` | `Login` | Email/password login and Google/GitHub OAuth entry points. |
| `/register` | `GuestRoute` | `Register` | Account registration (`POST /api/v1/auth/register`). |
| `/oauth/callback` | Public | `OAuthCallback` | Exchanges one-time `code` (`POST /api/v1/auth/oauth/exchange`) and stores JWT. |
| `/status/:slug` | Public | `PublicStatusPage` | Public read-only status page with browser-local timestamps and stale indicator. |
| `/dashboard` | `ProtectedRoute` | `Dashboard` | Monitor list, monitor create/edit/delete, dashboard analytics (`24h`/`7d`/`30d`), recent checks feed. |
| `/monitors/:monitorId` | `ProtectedRoute` | `MonitorDetail` | Single-monitor stats, analytics, check history with filters/pagination, monitor incidents. |
| `/incidents` | `ProtectedRoute` | `Incidents` | Owner-scoped incident list with status filters (`OPEN`/`RESOLVED`). |
| `/incidents/:incidentId` | `ProtectedRoute` | `IncidentDetail` | Incident details and persisted/derived event timeline. |
| `/notifications` | `ProtectedRoute` | `Notifications` | Notification feed, filters, read-all/mark-read actions, and per-delivery history. |
| `/settings` | `ProtectedRoute` | `Settings` | Email verification status/requests, email change, and incident email alert preferences. |
| `/status-pages` | `ProtectedRoute` | `StatusPages` | Create, edit, publish/unpublish, preview, and copy URLs for status pages. |

Unmatched routes redirect to `/dashboard`.

---

## 3. Authentication & API Client (`src/api/axios.js`, `src/context/AuthContext.jsx`)

- **Token Storage**: `tokenStorage.js` stores the JWT in `localStorage` under `averisq_access_token`.
- **Request Interceptor**: Attaches `Authorization: Bearer <token>` on outgoing Axios requests.
- **Response Interceptor**: On HTTP `401`, clears the stored token and dispatches `averisq:unauthorized`, causing `AuthContext` to log the user out and `ProtectedRoute` to redirect to `/login` (preserving the target path via `utils/redirects.js`).
- **Error Formatting**: `getApiErrorMessage` and `getApiFieldErrors` map FastAPI string errors, Pydantic `422` validation arrays, and `429` `Retry-After` headers onto user-friendly messages and form fields.

---

## 4. Real-Time WebSocket Integration

- `NotificationRealtimeContext.jsx` instantiates one `NotificationWebSocketClient` (`src/api/notificationsWebSocket.js`) when authenticated.
- **Connection Lifecycle**:
  - Builds URL from `VITE_WS_BASE_URL` or `VITE_API_BASE_URL` (default `/api/v1/notifications/ws`).
  - Sends `{"type": "auth", "token": "..."}` on `open`, waits for `auth_ok`, and replies `pong` to server `ping` heartbeats.
  - Reconnects with exponential backoff (`1s` → `30s`) on transient drops; stops reconnecting on permanent auth close codes (`4400`, `4401`).
  - Deduplicates events using bounded `Set`s (`MAX_SEEN_NOTIFICATION_IDS = 500`).
- **Page Subscriptions & Live Updates**:
  - `Dashboard.jsx` coalesces rapid `monitor.check.created` and `monitor.*` events into silent refreshes of analytics and recent checks, ignoring stale out-of-order responses and keeping the existing snapshot visible if a silent refresh fails.
  - `MonitorDetail.jsx`, `Incidents.jsx`, `IncidentDetail.jsx`, and `Notifications.jsx` subscribe to relevant realtime events to refresh without full page reloads.
  - `NotificationToastContext.jsx` renders live incident toasts on protected routes with direct links to `/incidents/:incidentId`.

---

## 5. UI States & Constraints

- **Loading / Empty / Error**: Every data-driven page displays explicit loading indicators, empty-state guidance, and error banners with retry actions.
- **Validation Mirrors**: `MonitorForm` and `StatusPages` validate bounds locally (`utils/limits.js`) before API submission and map server `422` field errors back to inputs.
- **Completeness & Staleness**: `AnalyticsSection` surfaces `data_complete=false` and `insufficient_history` flags returned by the backend without fabricating estimates; `PublicStatusPage` displays `is_stale` and `last_updated_at` in browser-local time.
