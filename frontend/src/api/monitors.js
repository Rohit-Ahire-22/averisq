import api from './axios'

export function listMonitors({ limit = 10, offset = 0 } = {}) {
  return api.get('/v1/monitors/', {
    params: { limit, offset },
  })
}

export function createMonitor(values) {
  return api.post('/v1/monitors/', values)
}

export function getMonitor(monitorId) {
  return api.get(`/v1/monitors/${encodeURIComponent(monitorId)}`)
}

export function updateMonitor(monitorId, values) {
  return api.patch(`/v1/monitors/${encodeURIComponent(monitorId)}`, values)
}

export function setMonitorStatus(monitorId, status) {
  return updateMonitor(monitorId, { status })
}

export function deleteMonitor(monitorId) {
  return api.delete(`/v1/monitors/${encodeURIComponent(monitorId)}`)
}
