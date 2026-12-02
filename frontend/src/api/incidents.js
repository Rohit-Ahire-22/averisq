import api from './axios'

function cleanParams(params) {
  return Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== ''),
  )
}

export function listIncidents({ limit = 10, offset = 0, status } = {}) {
  return api.get('/v1/incidents/', {
    params: cleanParams({ limit, offset, status }),
  })
}

export function getIncident(incidentId) {
  return api.get(`/v1/incidents/${encodeURIComponent(incidentId)}`)
}

export function getIncidentTimeline(incidentId) {
  return api.get(`/v1/incidents/${encodeURIComponent(incidentId)}/timeline`)
}

export function getMonitorIncidents(monitorId, { limit = 10, offset = 0, status } = {}) {
  return api.get(`/v1/monitors/${encodeURIComponent(monitorId)}/incidents`, {
    params: cleanParams({ limit, offset, status }),
  })
}
