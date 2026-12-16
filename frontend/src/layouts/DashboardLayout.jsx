import { Link, NavLink, useLocation } from 'react-router-dom'

import { useAuth } from '../context/AuthContext'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'

const NAV_LINKS = [
  { key: 'overview', label: 'Overview', href: '/dashboard' },
  { key: 'monitors', label: 'Monitors', href: '/monitors' },
  { key: 'incidents', label: 'Incidents', href: '/incidents' },
  { key: 'status-pages', label: 'Status Pages', href: '/status-pages' },
  { key: 'settings', label: 'Settings', href: '/settings' },
  { key: 'notifications', label: 'Notifications', href: '/notifications' },
]

function navLinkClass({ isActive, href }) {
  const isActiveLink =
    isActive ||
    (href && location.pathname.startsWith(href)) ||
    (href === '/dashboard' && location.pathname === '/dashboard')

  return `rounded-lg px-3 py-2 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-sky-500 ${
    isActiveLink
      ? 'bg-sky-500/10 text-sky-300 border-b-2 border-sky-500'
      : 'text-slate-300 hover:bg-slate-800 hover:text-slate-100'
  }`
}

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

export default function DashboardLayout({ children }) {
  const { logout } = useAuth()
  const { unreadCount, connectionStatus } = useNotificationRealtime()
  const location = useLocation()

  return (
    <div className="min-h-screen bg-slate-950">
      <header className="border-b border-slate-800 bg-slate-950/95 backdrop-blur-md shadow-sm">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <div className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-center">
            <Link to="/dashboard" className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-500 font-bold text-slate-950">
                A
              </div>
              <div>
                <p className="font-semibold tracking-tight text-slate-100">Averisq</p>
                <p className="text-xs text-slate-400">Reliability dashboard</p>
              </div>
            </Link>

            <nav aria-label="Primary" className="flex min-w-0 flex-wrap items-center gap-2">
              {NAV_LINKS.map((navLink) => {
                const isActive =
                  location.pathname === navLink.href ||
                  (navLink.href === '/dashboard' && location.pathname === '/dashboard')
                return (
                  <NavLink
                    key={navLink.key}
                    to={navLink.href}
                    className={navLinkClass({ isActive, href: navLink.href })}
                  >
                    {navLink.label}
                  </NavLink>
                )
              })}
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <div className="relative">
              <div
                className={`relative inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-medium ${
                  connectionStatus === 'connected'
                    ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                    : connectionStatus === 'reconnecting' || connectionStatus === 'connecting'
                      ? 'border-amber-500/40 bg-amber-500/10 text-amber-300'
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
              </div>
            </div>

            <button
              type="button"
              onClick={logout}
              className="rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:ring-offset-2 focus:ring-offset-slate-950"
            >
              Log out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">{children}</main>
    </div>
  )
}