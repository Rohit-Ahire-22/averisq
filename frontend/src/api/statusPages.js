import api from './axios'

export function listStatusPages({ limit = 10, offset = 0 } = {}) {
  return api.get('/v1/status-pages/', {
    params: { limit, offset },
  })
}

export function createStatusPage(values) {
  return api.post('/v1/status-pages/', values)
}

export function getStatusPage(id) {
  return api.get(`/v1/status-pages/${encodeURIComponent(id)}`)
}

export function updateStatusPage(id, values) {
  return api.patch(`/v1/status-pages/${encodeURIComponent(id)}`, values)
}

export function deleteStatusPage(id) {
  return api.delete(`/v1/status-pages/${encodeURIComponent(id)}`)
}

export function publishStatusPage(id) {
  return api.post(`/v1/status-pages/${encodeURIComponent(id)}/publish`)
}

export function unpublishStatusPage(id) {
  return api.post(`/v1/status-pages/${encodeURIComponent(id)}/unpublish`)
}

export function getPublicStatusPage(
  slug,
  { incidentLimit = 10, incidentOffset = 0, etag, signal } = {},
) {
  return api.get(`/v1/status-pages/public/${encodeURIComponent(slug)}`, {
    params: { incident_limit: incidentLimit, incident_offset: incidentOffset },
    headers: etag ? { 'If-None-Match': etag } : undefined,
    signal,
  })
}
