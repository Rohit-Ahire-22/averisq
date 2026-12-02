import { Navigate, Outlet, useLocation, useSearchParams } from 'react-router-dom'

import { useAuth } from '../context/AuthContext'
import { safeRedirectPath } from '../utils/redirects'

function SessionLoading() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-6">
      <p
        role="status"
        className="rounded-lg border border-slate-800 bg-slate-900 px-4 py-3 text-sm text-slate-300"
      >
        Restoring your session...
      </p>
    </main>
  )
}

export function ProtectedRoute() {
  const { isAuthenticated, isRestoring } = useAuth()
  const location = useLocation()

  if (isRestoring) {
    return <SessionLoading />
  }

  if (!isAuthenticated) {
    const from = `${location.pathname}${location.search}${location.hash}`
    return (
      <Navigate
        to={`/login?redirect_to=${encodeURIComponent(from)}`}
        replace
        state={{ from: location }}
      />
    )
  }

  return <Outlet />
}

export function GuestRoute() {
  const { isAuthenticated, isRestoring } = useAuth()
  const [searchParams] = useSearchParams()

  if (isRestoring) {
    return <SessionLoading />
  }

  if (isAuthenticated) {
    return <Navigate to={safeRedirectPath(searchParams.get('redirect_to'))} replace />
  }

  return <Outlet />
}
