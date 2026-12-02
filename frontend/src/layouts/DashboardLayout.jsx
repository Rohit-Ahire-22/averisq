import { Link, NavLink, useLocation } from 'react-router-dom'

import { useAuth } from '../context/AuthContext'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'

const CONNECTION_LABELS = {
  idle: 'Offline',
  connecting: 'Connecting',
  connected: 'Live',
  disconnected: 'Disconnected',
  reconnecting: 'Reconnecting',
  unauthorized: 'Session expired',
  closed: 'Offline',
  error: 'Connection error',
}

function navLinkClass({ isActive }) {
  return `rounded-lg px-3 py-2 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-sky-500 ${
    isActive
      ? 'bg-sky-500/10 text-sky-300'
      : 'text-slate-300 hover:bg-slate-800 hover:text-slate-100'
  }`
}

export default function DashboardLayout({ children }) {
  const { logout } = useAuth()
  const { unreadCount, connectionStatus } = useNotificationRealtime()
  const location = useLocation()

  return (
    <div className="min-h-screen bg-slate-950">
      <header className="border-b border-slate-800 bg-slate-950/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <div className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-center">
            <Link to="/dashboard" className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-500 font-bold text-slate-950">
                A
              </div>
              <div>
                <p className="font-semibold tracking-tight text-slate-100">Averisq</p>
                <p className="text-xs text-slate-500">Reliability dashboard</p>
              </div>
            </Link>

            <nav aria-label="Primary" className="flex min-w-0 flex-wrap items-center gap-2">
              <NavLink to="/" end className={navLinkClass}>
                Home
              </NavLink>
              <NavLink
                to="/dashboard"
                className={({ isActive }) =>
                  navLinkClass({
                    isActive: isActive || location.pathname.startsWith('/monitors/'),
                  })
                }
              >
                Monitors
              </NavLink>
              <NavLink to="/incidents" className={navLinkClass}>
                Incidents
              </NavLink>
              <NavLink to="/status-pages" className={navLinkClass}>
                Status pages
              </NavLink>
              <NavLink to="/settings" className={navLinkClass}>
                Settings
              </NavLink>
              <NavLink
                to="/notifications"
                className={navLinkClass}
                aria-label="Notifications"
              >
                <svg
                  aria-hidden="true"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  className="h-4 w-4"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M15 17h5l-1.4-1.4A2 2 0 0 1 18 14.2V11a6 6 0 1 0-12 0v3.2a2 2 0 0 1-.6 1.4L4 17h5m6 0a3 3 0 1 1-6 0"
                  />
                </svg>
                <span className="sr-only sm:not-sr-only sm:ml-1">Notifications</span>
                {unreadCount > 0 ? (
                  <span
                    aria-hidden="true"
                    className="inline-flex min-w-5 items-center justify-center rounded-full bg-sky-500 px-1.5 py-0.5 text-[10px] font-semibold text-slate-950"
                  >
                    {unreadCount}
                  </span>
                ) : null}
              </NavLink>
            </nav>
          </div>

          <div className="flex flex-wrap items-center gap-3 lg:justify-end">
            <span
              aria-live="polite"
              className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-medium ${
                connectionStatus === 'connected'
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                  : 'border-slate-700 bg-slate-900 text-slate-400'
              }`}
            >
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 rounded-full ${
                  connectionStatus === 'connected'
                    ? 'bg-emerald-400'
                    : connectionStatus === 'reconnecting' || connectionStatus === 'connecting'
                      ? 'bg-amber-400'
                      : 'bg-slate-500'
                }`}
              />
              {CONNECTION_LABELS[connectionStatus] || 'Offline'}
            </span>
            <button
              type="button"
              onClick={logout}
              className="rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
            >
              Log out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">{children}</main>
    </div>
  )
}
