import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  NotificationWebSocketClient,
  buildNotificationWebSocketUrl,
} from './notificationsWebSocket'

const readMessage = {
  type: 'notification.read',
  notification: {
    id: 'n-1',
    read_at: '2026-11-25T10:05:00Z',
    unread_count: 0,
  },
}

const readAllMessage = {
  type: 'notifications.read_all',
  notification_ids: ['n-1', 'n-2'],
  read_at: '2026-11-25T10:06:00Z',
  unread_count: 0,
}

class TestSocket {
  constructor(url) {
    this.url = url
    this.readyState = 1
    this.sent = []
    this.handlers = new Map()
    this.closed = false
    TestSocket.instances.push(this)
  }

  addEventListener(type, handler) {
    this.handlers.set(type, handler)
  }

  removeEventListener(type, handler) {
    if (this.handlers.get(type) === handler) this.handlers.delete(type)
  }

  send(payload) {
    this.sent.push(payload)
  }

  emit(type, event = {}) {
    this.handlers.get(type)?.(event)
  }

  close() {
    this.readyState = 3
    this.closed = true
  }
}

TestSocket.instances = []

function flush() {
  return Promise.resolve()
}

function makeClient(overrides = {}) {
  return new NotificationWebSocketClient({
    token: 'token',
    url: 'ws://test/v1/notifications/ws',
    WebSocketImpl: TestSocket,
    ...overrides,
  })
}

const notification = {
  id: 'n-1',
  event_type: 'INCIDENT_OPENED',
  incident_id: 'i-1',
  monitor_id: 'm-1',
  created_at: '2026-11-25T10:00:00Z',
}

describe('notification websocket client', () => {
  beforeEach(() => {
    vi.useRealTimers()
    TestSocket.instances.length = 0
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllEnvs()
  })

  it('builds a websocket URL for the notification endpoint', () => {
    const url = buildNotificationWebSocketUrl()
    expect(url).toMatch(/^wss?:\/\//)
    expect(url).toContain('/v1/notifications/ws')
    expect(url).not.toContain('token')
  })

  it('normalizes explicit ws and wss base URLs', () => {
    vi.stubEnv('VITE_WS_BASE_URL', 'wss://api.example.com/api')
    expect(buildNotificationWebSocketUrl()).toBe(
      'wss://api.example.com/api/v1/notifications/ws',
    )

    vi.stubEnv('VITE_WS_BASE_URL', 'ws://127.0.0.1:8000')
    expect(buildNotificationWebSocketUrl()).toBe(
      'ws://127.0.0.1:8000/api/v1/notifications/ws',
    )
  })

  it('adds the API prefix to an absolute HTTP base URL', () => {
    vi.stubEnv('VITE_WS_BASE_URL', '')
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.com')
    expect(buildNotificationWebSocketUrl()).toBe(
      'wss://api.example.com/api/v1/notifications/ws',
    )
  })

  it('sends the JWT as the first message and reports authentication', async () => {
    const onAuthenticated = vi.fn()
    const onStatusChange = vi.fn()
    const client = makeClient({ onAuthenticated, onStatusChange })

    client.connect()
    await flush()
    TestSocket.instances[0].emit('open')
    TestSocket.instances[0].emit('message', {
      data: JSON.stringify({ type: 'auth_ok' }),
    })

    expect(JSON.parse(TestSocket.instances[0].sent[0])).toEqual({
      type: 'auth',
      token: 'token',
    })
    expect(onStatusChange).toHaveBeenCalledWith('connected')
    expect(onAuthenticated).toHaveBeenCalledOnce()

    client.close()
  })

  it('ignores malformed and invalid notification messages', () => {
    const onNotification = vi.fn()
    const client = makeClient({ onNotification })

    client.connect()
    const socket = TestSocket.instances[0]
    socket.emit('message', { data: 'not-json' })
    socket.emit('message', { data: JSON.stringify({ type: 'unknown' }) })
    socket.emit('message', {
      data: JSON.stringify({
        type: 'notification.created',
        notification: { ...notification, id: 5 },
      }),
    })

    expect(onNotification).not.toHaveBeenCalled()
    client.close()
  })

  it('delivers each valid notification once', () => {
    const onNotification = vi.fn()
    const client = makeClient({ onNotification })

    client.connect()
    const socket = TestSocket.instances[0]
    const payload = JSON.stringify({ type: 'notification.created', notification })
    socket.emit('message', { data: payload })
    socket.emit('message', { data: payload })

    expect(onNotification).toHaveBeenCalledOnce()
    expect(onNotification).toHaveBeenCalledWith(notification)
    client.close()
  })

  it('reconnects with bounded exponential backoff after transient close', async () => {
    vi.useFakeTimers()
    const client = makeClient()

    client.connect()
    const first = TestSocket.instances[0]
    first.emit('close', { code: 1006 })
    expect(client.reconnectAttempt).toBe(1)

    vi.advanceTimersByTime(999)
    expect(TestSocket.instances).toHaveLength(1)
    vi.advanceTimersByTime(1)
    expect(TestSocket.instances).toHaveLength(2)

    const second = TestSocket.instances[1]
    await flush()
    second.emit('open')
    second.emit('close', { code: 1006 })
    expect(client.reconnectAttempt).toBe(2)

    vi.advanceTimersByTime(1999)
    expect(TestSocket.instances).toHaveLength(2)
    vi.advanceTimersByTime(1)
    expect(TestSocket.instances).toHaveLength(3)

    client.close()
  })

  it('delivers the first notification after reconnecting from a transient close', () => {
    vi.useFakeTimers()
    const onAuthenticated = vi.fn()
    const onNotification = vi.fn()
    const client = makeClient({ onAuthenticated, onNotification })

    client.connect()
    TestSocket.instances[0].emit('close', { code: 1006 })
    vi.advanceTimersByTime(1000)

    const reconnected = TestSocket.instances[1]
    reconnected.emit('open')
    reconnected.emit('message', { data: JSON.stringify({ type: 'auth_ok' }) })
    reconnected.emit('message', {
      data: JSON.stringify({ type: 'notification.created', notification }),
    })

    expect(onAuthenticated).toHaveBeenCalledOnce()
    expect(onNotification).toHaveBeenCalledOnce()
    expect(onNotification).toHaveBeenCalledWith(notification)
    client.close()
  })

  it('does not reconnect after a permanent auth close', () => {
    vi.useFakeTimers()
    const onPermanentAuthFailure = vi.fn()
    const onStatusChange = vi.fn()
    const client = makeClient({ onPermanentAuthFailure, onStatusChange })

    client.connect()
    TestSocket.instances[0].emit('close', { code: 4401 })

    expect(onPermanentAuthFailure).toHaveBeenCalledOnce()
    expect(onStatusChange).toHaveBeenCalledWith('unauthorized')
    expect(client.reconnectTimer).toBeNull()
    expect(TestSocket.instances[0].closed).toBe(false)

    vi.advanceTimersByTime(60000)
    expect(TestSocket.instances).toHaveLength(1)
  })

  it('clears reconnect timers when closed', () => {
    vi.useFakeTimers()
    const client = makeClient()

    client.connect()
    TestSocket.instances[0].emit('close', { code: 1006 })
    expect(client.reconnectTimer).not.toBeNull()

    client.close()
    expect(client.reconnectTimer).toBeNull()

    vi.advanceTimersByTime(60000)
    expect(TestSocket.instances).toHaveLength(1)
  })

  it('delivers read-state events once and ignores invalid ones', () => {
    const onNotificationRead = vi.fn()
    const onNotificationsReadAll = vi.fn()
    const client = makeClient({ onNotificationRead, onNotificationsReadAll })

    client.connect()
    const socket = TestSocket.instances[0]
    socket.emit('message', { data: JSON.stringify(readMessage) })
    socket.emit('message', { data: JSON.stringify(readMessage) })
    socket.emit('message', { data: JSON.stringify(readAllMessage) })
    socket.emit('message', { data: JSON.stringify(readAllMessage) })
    socket.emit('message', {
      data: JSON.stringify({ ...readMessage, notification: { id: 'n-3' } }),
    })

    expect(onNotificationRead).toHaveBeenCalledOnce()
    expect(onNotificationRead).toHaveBeenCalledWith(readMessage.notification)
    expect(onNotificationsReadAll).toHaveBeenCalledOnce()
    expect(onNotificationsReadAll).toHaveBeenCalledWith(readAllMessage)
    client.close()
  })

  it('treats an authentication timeout as recoverable and refreshes via REST', async () => {
    vi.useFakeTimers()
    const onAuthTimeout = vi.fn()
    const onPermanentAuthFailure = vi.fn()
    const client = makeClient({ onAuthTimeout, onPermanentAuthFailure })

    client.connect()
    TestSocket.instances[0].emit('close', { code: 4408 })

    expect(onAuthTimeout).toHaveBeenCalledOnce()
    expect(onPermanentAuthFailure).not.toHaveBeenCalled()
    expect(client.reconnectTimer).not.toBeNull()

    vi.advanceTimersByTime(1000)
    expect(TestSocket.instances).toHaveLength(2)
    client.close()
  })

  it('dispatches realtime domain events once by event id', () => {
    const onRealtimeEvent = vi.fn()
    const client = makeClient({ onRealtimeEvent })

    client.connect()
    const socket = TestSocket.instances[0]
    const message = JSON.stringify({
      type: 'monitor.health.changed',
      data: {
        event_id: 'event-1',
        occurred_at: '2026-11-25T12:00:00Z',
        schema_version: 1,
        monitor_id: 'monitor-1',
        monitor_name: 'Primary API',
        health: 'unhealthy',
        reason: 'incident',
        open_incidents: 1,
      },
    })

    socket.emit('message', { data: message })
    socket.emit('message', { data: message })

    expect(onRealtimeEvent).toHaveBeenCalledOnce()
    expect(onRealtimeEvent).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'monitor.health.changed',
        eventId: 'event-1',
        schemaVersion: 1,
      }),
    )
    client.close()
  })

  it('ignores malformed realtime domain events', () => {
    const onRealtimeEvent = vi.fn()
    const client = makeClient({ onRealtimeEvent })

    client.connect()
    TestSocket.instances[0].emit('message', {
      data: JSON.stringify({
        type: 'incident.opened',
        data: { monitor_id: 'monitor-1' },
      }),
    })

    expect(onRealtimeEvent).not.toHaveBeenCalled()
    client.close()
  })

  it('responds to a backend ping with the pong message', () => {
    const client = makeClient()

    client.connect()
    const socket = TestSocket.instances[0]
    socket.emit('open')
    socket.emit('message', { data: JSON.stringify({ type: 'ping' }) })

    expect(socket.sent.map((payload) => JSON.parse(payload))).toEqual([
      { type: 'auth', token: 'token' },
      { type: 'pong' },
    ])
    client.close()
  })

  it('does not respond to ping when the socket is closing or closed', () => {
    const client = makeClient()

    client.connect()
    const socket = TestSocket.instances[0]
    socket.emit('open')
    const sentAfterAuth = socket.sent.length

    socket.readyState = 2
    socket.emit('message', { data: JSON.stringify({ type: 'ping' }) })
    expect(socket.sent).toHaveLength(sentAfterAuth)

    socket.readyState = 3
    socket.emit('message', { data: JSON.stringify({ type: 'ping' }) })
    expect(socket.sent).toHaveLength(sentAfterAuth)

    client.close()
  })

  it('does not pong for unknown messages and still handles notifications', () => {
    const onNotification = vi.fn()
    const client = makeClient({ onNotification })

    client.connect()
    const socket = TestSocket.instances[0]
    socket.emit('open')
    const sentAfterAuth = socket.sent.length

    socket.emit('message', { data: JSON.stringify({ type: 'unknown' }) })
    socket.emit('message', { data: 'not-json' })
    expect(socket.sent).toHaveLength(sentAfterAuth)

    socket.emit('message', {
      data: JSON.stringify({ type: 'notification.created', notification }),
    })
    expect(onNotification).toHaveBeenCalledWith(notification)

    client.close()
  })
})
