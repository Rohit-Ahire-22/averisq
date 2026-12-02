import { act, render, screen, waitFor } from '@testing-library/react'
import { useEffect, useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AUTH_UNAUTHORIZED_EVENT } from '../api/axios'
import { getUnreadCount } from '../api/notifications'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from './AuthContext'
import {
  NotificationRealtimeProvider,
  useNotificationRealtime,
} from './NotificationRealtimeContext'

vi.mock('../api/notifications', () => ({
  getUnreadCount: vi.fn(),
  markAllNotificationsAsRead: vi.fn(),
  markNotificationAsRead: vi.fn(),
}))

function Consumer() {
  const { unreadCount, syncVersion, connectionStatus, subscribe } =
    useNotificationRealtime()
  const [checkIds, setCheckIds] = useState([])
  const [domainEvents, setDomainEvents] = useState([])

  useEffect(
    () =>
      subscribe((event) => {
        if (event?.type === 'monitor-check') {
          setCheckIds((current) => [...current, event.check.event_id])
        }
        if (
          event?.type === 'monitor-config' ||
          event?.type === 'monitor-health' ||
          event?.type === 'incident-changed' ||
          event?.type === 'notification-updated'
        ) {
          setDomainEvents((current) => [...current, event.type])
        }
      }),
    [subscribe],
  )

  return (
    <div>
      <span data-testid="unread">{unreadCount}</span>
      <span data-testid="sync">{syncVersion}</span>
      <span data-testid="status">{connectionStatus}</span>
      <span data-testid="checks">{checkIds.join(',')}</span>
      <span data-testid="domain-events">{domainEvents.join(',')}</span>
    </div>
  )
}

class FakeBroadcastChannel {
  constructor(name) {
    this.name = name
    this.onmessage = null
    this.closed = false
    FakeBroadcastChannel.instances.push(this)
  }

  postMessage(message) {
    FakeBroadcastChannel.messages.push(message)
  }

  close() {
    this.closed = true
  }
}

FakeBroadcastChannel.instances = []
FakeBroadcastChannel.messages = []
globalThis.BroadcastChannel = FakeBroadcastChannel

function renderProvider(route = '/dashboard') {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <Consumer />
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('NotificationRealtimeProvider', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    FakeBroadcastChannel.instances.length = 0
    FakeBroadcastChannel.messages.length = 0
    getUnreadCount.mockResolvedValue({ data: { unread_count: 0 } })
  })

  it('applies the unread count and emits sync after authentication', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({ type: 'auth_ok' }),
      })
    })

    await waitFor(() => expect(screen.getByTestId('sync')).toHaveTextContent('1'))
    expect(getUnreadCount).toHaveBeenCalledTimes(2)
    expect(screen.getByTestId('status')).toHaveTextContent('connected')
  })

  it('ignores a stale unread count when the token changes during the request', async () => {
    let resolveCount
    getUnreadCount.mockImplementationOnce(
      () => new Promise((resolve) => { resolveCount = resolve }),
    )
    localStorage.setItem(TOKEN_STORAGE_KEY, 'old-token')
    renderProvider()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({ type: 'auth_ok' }),
      })
    })

    localStorage.clear()
    await act(async () => {
      resolveCount({ data: { unread_count: 7 } })
    })

    expect(screen.getByTestId('unread')).toHaveTextContent('0')
  })

  it('dispatches the unauthorized event on permanent auth failure', async () => {
    const handler = vi.fn()
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handler)
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await act(async () => {
      WebSocket.instances[0].emit('close', { code: 4401 })
    })

    await waitFor(() => expect(handler).toHaveBeenCalledOnce())
    expect(screen.getByTestId('status')).toHaveTextContent('idle')
    window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handler)
  })

  it('does not connect on public paths', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider('/register')

    expect(WebSocket.instances).toHaveLength(0)
  })

  it('does not connect on a public status page', () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider('/status/demo')

    expect(WebSocket.instances).toHaveLength(0)
    expect(getUnreadCount).not.toHaveBeenCalled()
  })

  it('seeds the unread badge from REST before authentication completes', async () => {
    getUnreadCount.mockResolvedValue({ data: { unread_count: 4 } })
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(screen.getByTestId('unread')).toHaveTextContent('4'))
    expect(getUnreadCount).toHaveBeenCalledOnce()
  })

  it('applies server read-state events without waiting for another REST refresh', async () => {
    getUnreadCount.mockResolvedValue({ data: { unread_count: 3 } })
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({ type: 'auth_ok' }),
      })
    })
    await waitFor(() => expect(screen.getByTestId('unread')).toHaveTextContent('3'))

    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({
          type: 'notification.read',
          notification: {
            id: 'n-1',
            read_at: '2026-11-25T10:05:00Z',
            unread_count: 0,
          },
        }),
      })
    })

    expect(screen.getByTestId('unread')).toHaveTextContent('0')
    expect(FakeBroadcastChannel.messages).toEqual([
      expect.objectContaining({
        type: 'notification.read',
        notificationId: 'n-1',
        unreadCount: 0,
      }),
    ])
  })

  it('ignores a stale REST unread response after a newer response arrives', async () => {
    let resolveFirst
    getUnreadCount
      .mockImplementationOnce(() => new Promise((resolve) => { resolveFirst = resolve }))
      .mockResolvedValueOnce({ data: { unread_count: 2 } })
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(getUnreadCount).toHaveBeenCalledOnce())
    await act(async () => {
      window.dispatchEvent(new Event('focus'))
    })
    await waitFor(() => expect(screen.getByTestId('unread')).toHaveTextContent('2'))

    await act(async () => {
      resolveFirst({ data: { unread_count: 5 } })
    })
    expect(screen.getByTestId('unread')).toHaveTextContent('2')
  })

  it('applies cross-tab read events only for the same account', async () => {
    getUnreadCount.mockResolvedValue({ data: { unread_count: 2 } })
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(screen.getByTestId('unread')).toHaveTextContent('2'))
    const channel = FakeBroadcastChannel.instances[0]

    await act(async () => {
      channel.onmessage({
        data: {
          type: 'notification.read',
          notificationId: 'n-1',
          readAt: '2026-11-25T10:05:00Z',
          unreadCount: 0,
          accountKey: 'different-account',
        },
      })
    })
    expect(screen.getByTestId('unread')).toHaveTextContent('2')

    await act(async () => {
      channel.onmessage({
        data: {
          type: 'notifications.read_all',
          notificationIds: ['n-1', 'n-2'],
          readAt: '2026-11-25T10:06:00Z',
          unreadCount: 7,
          accountKey: null,
        },
      })
    })
    expect(screen.getByTestId('unread')).toHaveTextContent('7')
  })

  it('emits deduplicated monitor check events to analytics subscribers', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))

    const message = JSON.stringify({
      type: 'monitor.check.created',
      data: {
        event_id: 'check-1',
        monitor_id: 'monitor-1',
        monitor_name: 'Primary API',
        checked_at: '2026-11-25T12:00:00Z',
        is_success: true,
        status_code: 200,
        response_time_ms: 120,
        error_message: null,
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
      WebSocket.instances[0].emit('message', { data: message })
    })

    expect(screen.getByTestId('checks')).toHaveTextContent('check-1')
    expect(screen.getByTestId('checks').textContent).toBe('check-1')
  })

  it('dispatches deduplicated realtime domain events', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    renderProvider()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))

    const healthMessage = JSON.stringify({
      type: 'monitor.health.changed',
      data: {
        event_id: 'health-1',
        occurred_at: '2026-11-25T12:00:00Z',
        schema_version: 1,
        monitor_id: 'monitor-1',
        monitor_name: 'Primary API',
        health: 'unhealthy',
        reason: 'incident',
        incident_id: 'incident-1',
        open_incidents: 1,
      },
    })
    const incidentMessage = JSON.stringify({
      type: 'incident.resolved',
      data: {
        event_id: 'incident-1',
        occurred_at: '2026-11-25T12:05:00Z',
        schema_version: 1,
        incident_id: 'incident-1',
        monitor_id: 'monitor-1',
        monitor_name: 'Primary API',
        status: 'RESOLVED',
        opened_at: '2026-11-25T12:00:00Z',
        resolved_at: '2026-11-25T12:05:00Z',
        failure_reason: null,
        check_id: 'check-2',
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: healthMessage })
      WebSocket.instances[0].emit('message', { data: healthMessage })
      WebSocket.instances[0].emit('message', { data: incidentMessage })
    })

    expect(screen.getByTestId('domain-events').textContent).toBe(
      'monitor-health,incident-changed',
    )
  })
})
