import { Navigate, Route, Routes } from 'react-router-dom'

import { NotificationRealtimeProvider } from './context/NotificationRealtimeContext'
import { NotificationToastProvider } from './context/NotificationToastContext'
import { GuestRoute, ProtectedRoute } from './routes/ProtectedRoute'
import Dashboard from './pages/Dashboard'
import IncidentDetail from './pages/IncidentDetail'
import Incidents from './pages/Incidents'
import LandingPage from './pages/LandingPage'
import { Login } from './pages/Login'
import MonitorDetail from './pages/MonitorDetail'
import Notifications from './pages/Notifications'
import { OAuthCallback } from './pages/OAuthCallback'
import PublicStatusPage from './pages/PublicStatusPage'
import { Register } from './pages/Register'
import Settings from './pages/Settings'
import StatusPages from './pages/StatusPages'

export default function App() {
  return (
    <NotificationRealtimeProvider>
      <NotificationToastProvider>
        <Routes>
          <Route element={<GuestRoute />}>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
          </Route>
          <Route path="/oauth/callback" element={<OAuthCallback />} />
          <Route path="/" element={<LandingPage />} />
          <Route path="/status/:slug" element={<PublicStatusPage />} />

          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/monitors/:monitorId" element={<MonitorDetail />} />
            <Route path="/incidents" element={<Incidents />} />
            <Route path="/incidents/:incidentId" element={<IncidentDetail />} />
            <Route path="/notifications" element={<Notifications />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/status-pages" element={<StatusPages />} />
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </NotificationToastProvider>
    </NotificationRealtimeProvider>
  )
}
