import api from './axios'

function cleanParams(params) {
  return Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== ''),
  )
}

export function listNotifications({
  limit = 10,
  offset = 0,
  eventType,
  monitorId,
  incidentId,
} = {}) {
  return api.get('/v1/notifications/', {
    params: cleanParams({
      limit,
      offset,
      event_type: eventType,
      monitor_id: monitorId,
      incident_id: incidentId,
    }),
  })
}

export function getNotification(notificationId) {
  return api.get(`/v1/notifications/${encodeURIComponent(notificationId)}`)
}

export function getUnreadCount() {
  return api.get('/v1/notifications/unread-count')
}

export function markNotificationAsRead(notificationId) {
  return api.post(`/v1/notifications/${encodeURIComponent(notificationId)}/read`)
}

export function markAllNotificationsAsRead() {
  return api.post('/v1/notifications/read-all')
}
