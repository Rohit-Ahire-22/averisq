import { useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'

import BrandMark from '../components/common/BrandMark'
import { DashboardIcon, IncidentsIcon, StatusPagesIcon, NotificationsIcon, SettingsIcon, LogoutIcon } from '../components/common/Icons'
import AccountMenu from '../components/common/AccountMenu'
import { useAuth } from '../context/AuthContext'
import { useUserFromToken } from '../hooks/useUserFromToken'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'

const NAV_LINKS = [
  { key: 'overview', label: 'Overview', href: '/dashboard', matchPrefixes: ['/dashboard', '/monitors'], icon: DashboardIcon },
  { key: 'incidents', label: 'Incidents', href: '/incidents', matchPrefixes: ['/incidents'], icon: IncidentsIcon },
  { key: 'status-pages', label: 'Status Pages', href: '/status-pages', matchPrefixes: ['/status-pages'], icon: StatusPagesIcon },
  { key: 'notifications', label: 'Notifications', href: '/notifications', matchPrefixes: ['/notifications'], icon: NotificationsIcon },
  { key: 'settings', label: 'Settings', href: '/settings', matchPrefixes: ['/settings'], icon: SettingsIcon },
]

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

function isLinkActive(pathname, link) {
  return link.matchPrefixes.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  )
}

function navLinkClass(active) {
  return `inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-sky-500 ${
    active
      ? 'bg-sky-500/12 text-sky-300 ring-1 ring-inset ring-sky-500/30'
      : 'text-slate-300 hover:bg-slate-800/80 hover:text-slate-50'
  }`
}

export default function DashboardLayout({ children }) {
  const { logout } = useAuth()
  const user = useUserFromToken()
  const { unreadCount, connectionStatus } = useNotificationRealtime()
  const location = useLocation()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const connectionTone =
    connectionStatus === 'connected'
      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
      : connectionStatus === 'reconnecting' || connectionStatus === 'connecting'
        ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
        : 'border-slate-700 bg-slate-900 text-slate-400'

  const dotTone =
    connectionStatus === 'connected'
      ? 'bg-emerald-400 shadow-[0_0_8px_1px_rgba(52,211,153,0.6)]'
      : connectionStatus === 'reconnecting' || connectionStatus === 'connecting'
        ? 'bg-amber-400'
        : 'bg-slate-500'

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:font-semibold focus:text-slate-950"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur-md">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="flex h-16 items-center justify-between gap-4">
            <div className="flex min-w-0 items-center gap-6">
              <BrandMark to="/dashboard" subtitle="Reliability workspace" />

              <nav aria-label="Primary" className="hidden min-w-0 items-center gap-1 md:flex">
                {NAV_LINKS.map((navLink) => {
                  const active = isLinkActive(location.pathname, navLink)
                  const Icon = navLink.icon
                  return (
                    <NavLink
                      key={navLink.key}
                      to={navLink.href}
                      className={navLinkClass(active)}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span className="hidden sm:inline">{navLink.label}</span>
                      {navLink.key === 'notifications' && unreadCount > 0 ? (
                        <span className="inline-flex min-w-[1.25rem] items-center justify-center rounded-full bg-sky-500/20 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-slate-100">
                          {unreadCount > 99 ? '99+' : unreadCount}
                        </span>
                      ) : null}
                    </NavLink>
                  )
                })}
              </nav>
            </div>

              <div className="flex items-center gap-2.5 sm:gap-3">
                <div
                  className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-medium ${connectionTone}`}
                >
                  <span aria-hidden="true" className={`h-1.5 w-1.5 rounded-full ${dotTone}`} />
                  <span>{CONNECTION_LABELS[connectionStatus] || 'Offline'}</span>
                </div>

                <AccountMenu user={user} />

                <button
                  type="button"
                  onClick={() => setMobileMenuOpen((open) => !open)}
                  aria-expanded={mobileMenuOpen}
                  aria-label="Toggle navigation menu"
                  className="inline-flex items-center justify-center rounded-lg border border-slate-700/90 bg-slate-900/70 p-2 text-slate-200 transition hover:bg-slate-800 md:hidden"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5" aria-hidden="true">
                    {mobileMenuOpen ? (
                      <path strokeLinecap="round" strokeLinejoin="round" d="M6 18 18 6M6 6l12 12" />
                    ) : (
                      <path strokeLinecap="round" strokeLinejoin="round" d="M4 7h16M4 12h16M4 17h16" />
                    )}
                  </svg>
                </button>
              </div>
          </div>

          {mobileMenuOpen ? (
            <div className="border-t border-slate-800/80 py-3 md:hidden">
              <nav aria-label="Mobile navigation" className="flex flex-col gap-1">
                {NAV_LINKS.map((navLink) => {
                  const active = isLinkActive(location.pathname, navLink)
                  const Icon = navLink.icon
                  return (
                    <NavLink
                      key={navLink.key}
                      to={navLink.href}
                      onClick={() => setMobileMenuOpen(false)}
                      className={navLinkClass(active)}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{navLink.label}</span>
                      {navLink.key === 'notifications' && unreadCount > 0 ? (
                        <span className="ml-auto inline-flex min-w-[1.25rem] items-center justify-center rounded-full bg-sky-500/20 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-slate-100">
                          {unreadCount > 99 ? '99+' : unreadCount}
                        </span>
                      ) : null}
                    </NavLink>
                  )
                })}
                <AccountMenu user={user} className="mt-2 sm:hidden" />
              </nav>
            </div>
          ) : null}
        </div>
      </header>

      <main id="main-content" className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
        {children}
      </main>
    </div>
  )
}
