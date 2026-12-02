import { notificationDebug } from '../utils/notificationDebug'

export const NOTIFICATION_WS_PATH = '/v1/notifications/ws'

export const NOTIFICATION_AUTH_MESSAGE = 'auth'
export const NOTIFICATION_AUTH_OK_MESSAGE = 'auth_ok'
export const NOTIFICATION_PING_MESSAGE = 'ping'
export const NOTIFICATION_PONG_MESSAGE = 'pong'
export const NOTIFICATION_CREATED_MESSAGE = 'notification.created'
export const NOTIFICATION_READ_MESSAGE = 'notification.read'
export const NOTIFICATIONS_READ_ALL_MESSAGE = 'notifications.read_all'
export const MONITOR_CHECK_CREATED_MESSAGE = 'monitor.check.created'
export const MONITOR_CREATED_MESSAGE = 'monitor.created'
export const MONITOR_UPDATED_MESSAGE = 'monitor.updated'
export const MONITOR_DELETED_MESSAGE = 'monitor.deleted'
export const MONITOR_HEALTH_CHANGED_MESSAGE = 'monitor.health.changed'
export const INCIDENT_OPENED_MESSAGE = 'incident.opened'
export const INCIDENT_RESOLVED_MESSAGE = 'incident.resolved'
export const INCIDENT_UPDATED_MESSAGE = 'incident.updated'
export const NOTIFICATION_UPDATED_MESSAGE = 'notification.updated'

export const REALTIME_EVENT_TYPES = Object.freeze([
  MONITOR_CHECK_CREATED_MESSAGE,
  MONITOR_CREATED_MESSAGE,
  MONITOR_UPDATED_MESSAGE,
  MONITOR_DELETED_MESSAGE,
  MONITOR_HEALTH_CHANGED_MESSAGE,
  INCIDENT_OPENED_MESSAGE,
  INCIDENT_RESOLVED_MESSAGE,
  INCIDENT_UPDATED_MESSAGE,
  NOTIFICATION_UPDATED_MESSAGE,
])

const REALTIME_EVENT_TYPE_SET = new Set(REALTIME_EVENT_TYPES)
const OPEN_READY_STATE = 1
const BASE_RECONNECT_DELAY_MS = 1000
const MAX_RECONNECT_DELAY_MS = 30000
const MAX_SEEN_NOTIFICATION_IDS = 500
const AUTH_TIMEOUT_CLOSE_CODE = 4408
const PERMANENT_AUTH_CLOSE_CODES = new Set([4400, 4401])

function websocketPath(basePath) {
  const clean = basePath.replace(/\/+$/, '')
  if (clean.endsWith(NOTIFICATION_WS_PATH)) return clean
  if (!clean) return `/api${NOTIFICATION_WS_PATH}`
  if (clean === '/api' || clean.endsWith('/api')) {
    return `${clean}${NOTIFICATION_WS_PATH}`
  }
  return `${clean}/api${NOTIFICATION_WS_PATH}`
}

export function buildNotificationWebSocketUrl() {
  const configured =
    import.meta.env.VITE_WS_BASE_URL ||
    import.meta.env.VITE_API_BASE_URL ||
    '/api'

  if (/^wss?:\/\//i.test(configured)) {
    const url = new URL(configured)
    url.pathname = websocketPath(url.pathname)
    url.search = ''
    url.hash = ''
    return url.toString()
  }

  if (/^https?:\/\//i.test(configured)) {
    const url = new URL(configured)
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    url.pathname = websocketPath(url.pathname)
    url.search = ''
    url.hash = ''
    return url.toString()
  }

  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const path = websocketPath(configured)
  return `${protocol}//${window.location.host}${path}`
}

export class NotificationWebSocketClient {
  constructor({
    token,
    url = buildNotificationWebSocketUrl(),
    WebSocketImpl,
    onAuthenticated = () => {},
    onNotification = () => {},
    onNotificationRead = () => {},
    onNotificationsReadAll = () => {},
    onMonitorCheck = () => {},
    onRealtimeEvent = () => {},
    onAuthTimeout = () => {},
    onStatusChange = () => {},
    onPermanentAuthFailure = () => {},
    seenNotificationIds,
    seenEventKeys,
  }) {
    this.token = token
    this.url = url
    this.WebSocketImpl = WebSocketImpl || globalThis.WebSocket
    this.onAuthenticated = onAuthenticated
    this.onNotification = onNotification
    this.onNotificationRead = onNotificationRead
    this.onNotificationsReadAll = onNotificationsReadAll
    this.onMonitorCheck = onMonitorCheck
    this.onRealtimeEvent = onRealtimeEvent
    this.onAuthTimeout = onAuthTimeout
    this.onStatusChange = onStatusChange
    this.onPermanentAuthFailure = onPermanentAuthFailure

    this.socket = null
    this.reconnectTimer = null
    this.reconnectAttempt = 0
    this.stopped = false
    this.seenNotificationIds = seenNotificationIds || new Set()
    this.seenEventKeys = seenEventKeys || new Set()
    this.handlers = null
  }

  connect() {
    if (this.stopped || this.socket !== null) return

    this.onStatusChange('connecting')
    notificationDebug('ws_connect', {
      url: this.url,
      attempt: this.reconnectAttempt,
    })

    let socket
    try {
      socket = new this.WebSocketImpl(this.url)
    } catch {
      notificationDebug('ws_construct_error', { url: this.url })
      this.onStatusChange('error')
      this.scheduleReconnect()
      return
    }
    this.socket = socket

    this.handlers = {
      open: () => this.handleOpen(),
      message: (event) => this.handleMessage(event),
      close: (event) => this.handleClose(event),
      error: () => notificationDebug('ws_error', { readyState: socket.readyState }),
    }

    socket.addEventListener('open', this.handlers.open)
    socket.addEventListener('message', this.handlers.message)
    socket.addEventListener('close', this.handlers.close)
    socket.addEventListener('error', this.handlers.error)
  }

  handleOpen() {
    if (this.stopped || this.socket === null) return
    if (this.socket.readyState !== OPEN_READY_STATE) return

    notificationDebug('ws_open', { at: Date.now() })
    this.socket.send(
      JSON.stringify({ type: NOTIFICATION_AUTH_MESSAGE, token: this.token }),
    )
  }

  handleMessage(event) {
    let payload

    try {
      payload = JSON.parse(event.data)
    } catch {
      return
    }

    if (!payload || typeof payload !== 'object') return

    if (payload.type === NOTIFICATION_PING_MESSAGE) {
      const socket = this.socket
      if (!this.stopped && socket && socket.readyState === OPEN_READY_STATE) {
        try {
          socket.send(JSON.stringify({ type: NOTIFICATION_PONG_MESSAGE }))
        } catch {
          notificationDebug('ws_pong_failed', { at: Date.now() })
        }
      }
      return
    }

    if (payload.type === NOTIFICATION_AUTH_OK_MESSAGE) {
      this.reconnectAttempt = 0
      notificationDebug('ws_auth_ok', { at: Date.now() })
      this.onStatusChange('connected')
      this.onAuthenticated()
      return
    }

    if (REALTIME_EVENT_TYPE_SET.has(payload.type)) {
      this.handleRealtimeEvent(payload)
    }

    if (payload.type === NOTIFICATION_READ_MESSAGE) {
      const notification = payload.notification
      if (
        !notification ||
        typeof notification.id !== 'string' ||
        typeof notification.read_at !== 'string' ||
        typeof notification.unread_count !== 'number'
      ) {
        return
      }

      const key = `read:${notification.id}:${notification.read_at}`
      if (this.seenEventKeys.has(key)) return
      this.rememberEventKey(key)
      this.onNotificationRead(notification)
      return
    }

    if (payload.type === NOTIFICATIONS_READ_ALL_MESSAGE) {
      if (
        typeof payload.read_at !== 'string' ||
        typeof payload.unread_count !== 'number' ||
        !Array.isArray(payload.notification_ids) ||
        !payload.notification_ids.every((id) => typeof id === 'string')
      ) {
        return
      }

      const key = `read-all:${payload.read_at}:${payload.unread_count}`
      if (this.seenEventKeys.has(key)) return
      this.rememberEventKey(key)
      this.onNotificationsReadAll(payload)
      return
    }

    if (payload.type === MONITOR_CHECK_CREATED_MESSAGE) {
      const check = payload.data
      if (
        !check ||
        typeof check.event_id !== 'string' ||
        typeof check.monitor_id !== 'string' ||
        typeof check.checked_at !== 'string' ||
        typeof check.is_success !== 'boolean' ||
        typeof check.response_time_ms !== 'number'
      ) {
        return
      }

      const key = `check:${check.event_id}`
      if (this.seenEventKeys.has(key)) return
      this.rememberEventKey(key)
      this.onMonitorCheck(check)
      return
    }

    if (payload.type !== NOTIFICATION_CREATED_MESSAGE) return

    const notification = payload.notification
    if (
      !notification ||
      typeof notification.id !== 'string' ||
      typeof notification.event_type !== 'string' ||
      typeof notification.incident_id !== 'string' ||
      typeof notification.monitor_id !== 'string' ||
      typeof notification.created_at !== 'string'
    ) {
      return
    }

    notificationDebug('ws_event_received', {
      eventType: payload.type,
      notificationId: notification.id,
      eventCreatedAt: notification.created_at,
      receivedAt: Date.now(),
    })

    if (this.seenNotificationIds.has(notification.id)) {
      notificationDebug('ws_event_deduplicated', {
        notificationId: notification.id,
      })
      return
    }

    this.rememberNotification(notification.id)
    this.onNotification(notification)
  }

  handleRealtimeEvent(payload) {
    const data = payload.data
    if (
      !data ||
      typeof data !== 'object' ||
      typeof data.event_id !== 'string' ||
      typeof data.occurred_at !== 'string' ||
      typeof data.schema_version !== 'number'
    ) {
      return
    }

    const key = `realtime:${data.event_id}`
    if (this.seenEventKeys.has(key)) return
    this.rememberEventKey(key)
    this.onRealtimeEvent({
      type: payload.type,
      eventId: data.event_id,
      occurredAt: data.occurred_at,
      schemaVersion: data.schema_version,
      data,
    })
  }

  rememberNotification(notificationId) {
    this.seenNotificationIds.add(notificationId)

    while (this.seenNotificationIds.size > MAX_SEEN_NOTIFICATION_IDS) {
      const oldest = this.seenNotificationIds.values().next().value
      this.seenNotificationIds.delete(oldest)
    }
  }

  rememberEventKey(key) {
    this.seenEventKeys.add(key)

    while (this.seenEventKeys.size > MAX_SEEN_NOTIFICATION_IDS) {
      const oldest = this.seenEventKeys.values().next().value
      this.seenEventKeys.delete(oldest)
    }
  }

  handleClose(event) {
    if (this.stopped) return

    this.detachSocket()
    this.socket = null

    const code = typeof event?.code === 'number' ? event.code : 1006
    notificationDebug('ws_close', { code, at: Date.now() })
    if (PERMANENT_AUTH_CLOSE_CODES.has(code)) {
      this.stopped = true
      this.onStatusChange('unauthorized')
      this.onPermanentAuthFailure()
      return
    }

    if (code === AUTH_TIMEOUT_CLOSE_CODE) this.onAuthTimeout()

    this.onStatusChange('disconnected')
    this.scheduleReconnect()
  }

  scheduleReconnect() {
    if (this.stopped || this.reconnectTimer !== null) return

    const delay = Math.min(
      BASE_RECONNECT_DELAY_MS * 2 ** this.reconnectAttempt,
      MAX_RECONNECT_DELAY_MS,
    )
    this.reconnectAttempt += 1
    notificationDebug('ws_reconnect_scheduled', {
      delay,
      attempt: this.reconnectAttempt,
    })
    this.onStatusChange('reconnecting')

    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null
      if (this.stopped) return
      this.connect()
    }, delay)
  }

  detachSocket(socket = this.socket) {
    if (!socket || !this.handlers) return

    socket.removeEventListener('open', this.handlers.open)
    socket.removeEventListener('message', this.handlers.message)
    socket.removeEventListener('close', this.handlers.close)
    socket.removeEventListener('error', this.handlers.error)
    this.handlers = null
  }

  close({ notify = true } = {}) {
    this.stopped = true

    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }

    const socket = this.socket
    this.socket = null
    if (socket) {
      this.detachSocket(socket)
      try {
        socket.close()
      } catch {
        if (notify) this.onStatusChange('closed')
        return
      }
    }
    if (notify) this.onStatusChange('closed')
  }
}
