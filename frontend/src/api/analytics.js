import api from './axios'

export function getDashboardAnalytics(range = '24h') {
  return api.get('/v1/analytics/dashboard', {
    params: { range },
  })
}

export function getMonitorAnalytics(monitorId, range = '24h') {
  return api.get(`/v1/analytics/monitors/${encodeURIComponent(monitorId)}`, {
    params: { range },
  })
}

export function getRecentChecks(limit = 50, monitorId) {
  return api.get('/v1/analytics/recent-checks', {
    params: monitorId ? { limit, monitor_id: monitorId } : { limit },
  })
}
