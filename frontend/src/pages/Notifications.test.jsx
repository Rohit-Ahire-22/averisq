import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  getNotification,
  getUnreadCount,
  listNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
} from '../api/notifications'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import Notifications from './Notifications'

vi.mock('../api/notifications', () => ({
  getNotification: vi.fn(),
  getUnreadCount: vi.fn(),
  listNotifications: vi.fn(),
  markAllNotificationsAsRead: vi.fn(),
  markNotificationAsRead: vi.fn(),
}))

const notification = {
  id: 'n-1',
  monitor_id: 'm-1',
  incident_id: 'i-1',
  event_type: 'INCIDENT_OPENED',
  created_at: '2026-11-24T10:00:00Z',
  monitor_name: 'Primary API',
  failure_reason: 'HTTP 500',
  read_at: null,
  is_read: false,
}

const readNotification = {
  ...notification,
  read_at: '2026-11-24T10:05:00Z',
  is_read: true,
}

const detail = {
  ...notification,
  deliveries: [
    {
      id: 'd-1',
      provider: 'dry-run',
      status: 'DELIVERED',
      attempt_count: 1,
      created_at: '2026-11-24T10:00:01Z',
      updated_at: '2026-11-24T10:00:02Z',
      delivered_at: '2026-11-24T10:00:02Z',
      next_retry_at: null,
      last_error: null,
      provider_reference: 'dry-run:n-1',
    },
  ],
}

function listResponse(items, overrides = {}) {
  return {
    data: {
      items,
      total: items.length,
      limit: 10,
      offset: 0,
      ...overrides,
    },
  }
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/notifications']}>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <Notifications />
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

function getUnreadSummary() {
  return screen.getByText(
    (_, element) => element?.tagName === 'P' && element.textContent === '1 unread',
  )
}

function findUnreadSummary() {
  return screen.findByText(
    (_, element) => element?.tagName === 'P' && element.textContent === '1 unread',
  )
}

async function authenticateSocket() {
  await waitFor(() => expect(WebSocket.instances.length).toBe(1))
  await act(async () => {
    WebSocket.instances[0].emit('message', {
      data: JSON.stringify({ type: 'auth_ok' }),
    })
  })
}

describe('Notifications page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    listNotifications.mockResolvedValue(listResponse([notification]))
    getNotification.mockResolvedValue({ data: detail })
    getUnreadCount.mockResolvedValue({ data: { unread_count: 1 } })
    markNotificationAsRead.mockResolvedValue({ data: readNotification })
    markAllNotificationsAsRead.mockResolvedValue({ data: { updated_count: 1 } })
  })

  it('loads and displays notifications from the backend contract', async () => {
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Notifications' })).toBeInTheDocument()
    await screen.findByText('HTTP 500')
    expect(screen.getByLabelText('Notification event: Incident opened')).toBeInTheDocument()
    expect(screen.getByLabelText('Unread notification')).toBeInTheDocument()
    expect(screen.getByText('Primary API')).toBeInTheDocument()
    expect(listNotifications).toHaveBeenCalledWith({ limit: 10, offset: 0, eventType: undefined })
  })

  it('shows loading state', async () => {
    let resolve
    listNotifications.mockImplementationOnce(() => new Promise((r) => { resolve = r }))
    renderPage()

    expect(screen.getByRole('status')).toHaveTextContent('Loading notifications...')
    await act(async () => {
      resolve(listResponse([]))
    })
  })

  it('shows empty state', async () => {
    listNotifications.mockResolvedValue(listResponse([]))
    renderPage()

    expect(await screen.findByText('No notifications found')).toBeInTheDocument()
  })

  it('shows error and retries', async () => {
    listNotifications
      .mockRejectedValueOnce({ response: { status: 500, data: { detail: 'Backend unavailable' } } })
      .mockResolvedValueOnce(listResponse([notification]))
    const user = userEvent.setup()
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('HTTP 500')).toBeInTheDocument()
  })

  it('applies event type filter', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')

    await user.selectOptions(screen.getByRole('combobox'), 'INCIDENT_RESOLVED')
    await waitFor(() => {
      expect(listNotifications).toHaveBeenLastCalledWith({
        limit: 10,
        offset: 0,
        eventType: 'INCIDENT_RESOLVED',
      })
    })
  })

  it('paginates notifications', async () => {
    listNotifications.mockResolvedValue(
      listResponse([notification], { total: 11 }),
    )
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')

    await user.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(listNotifications).toHaveBeenLastCalledWith({
        limit: 10,
        offset: 10,
        eventType: undefined,
      })
    })
  })

  it('loads delivery history when notification details are opened', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')

    await user.click(screen.getByRole('button', { name: 'View notification details n-1' }))

    expect(await screen.findByText('Delivery history')).toBeInTheDocument()
    expect(screen.getByLabelText('Delivery status: Delivered')).toBeInTheDocument()
    expect(screen.getByText('Provider: dry-run')).toBeInTheDocument()
    expect(getNotification).toHaveBeenCalledWith('n-1')
  })

  it('shows a contract error for an unexpected list response', async () => {
    listNotifications.mockResolvedValue({ data: { items: 'bad', total: 0, limit: 10, offset: 0 } })
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Unexpected notifications response.')
  })

  it('marks one notification as read and refreshes the unread count', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')
    await authenticateSocket()
    expect(await findUnreadSummary()).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Mark notification n-1 as read' }))

    expect(await screen.findByLabelText('Read notification')).toBeInTheDocument()
    expect(markNotificationAsRead).toHaveBeenCalledWith('n-1')
    expect(screen.queryByLabelText('Unread notification')).not.toBeInTheDocument()
  })

  it('applies a read event broadcast by another tab', async () => {
    renderPage()
    await screen.findByText('HTTP 500')
    await authenticateSocket()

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

    expect(await screen.findByLabelText('Read notification')).toBeInTheDocument()
    expect(screen.queryByLabelText('Unread notification')).not.toBeInTheDocument()
  })

  it('keeps unread state and shows an error when mark-one fails', async () => {
    markNotificationAsRead.mockRejectedValueOnce({
      response: { status: 500, data: { detail: 'Mark read failed' } },
    })
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')

    await user.click(screen.getByRole('button', { name: 'Mark notification n-1 as read' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Mark read failed')
    expect(screen.getByLabelText('Unread notification')).toBeInTheDocument()
  })

  it('marks all notifications as read and refreshes the list', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')
    await authenticateSocket()
    expect(await findUnreadSummary()).toBeInTheDocument()

    listNotifications.mockResolvedValue(listResponse([readNotification]))
    await user.click(screen.getByRole('button', { name: 'Mark all as read' }))

    expect(await screen.findByLabelText('Read notification')).toBeInTheDocument()
    expect(markAllNotificationsAsRead).toHaveBeenCalledOnce()
    expect(getUnreadSummary()).toBeInTheDocument()
  })

  it('shows an error when mark-all fails', async () => {
    markAllNotificationsAsRead.mockRejectedValueOnce({
      response: { status: 503, data: { detail: 'Service unavailable' } },
    })
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('HTTP 500')
    await authenticateSocket()

    await user.click(await screen.findByRole('button', { name: 'Mark all as read' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Service unavailable')
    expect(screen.getByLabelText('Unread notification')).toBeInTheDocument()
  })

  it('refreshes history once for duplicate live notification signals', async () => {
    renderPage()
    await screen.findByText('HTTP 500')
    await authenticateSocket()
    await waitFor(() => expect(listNotifications).toHaveBeenCalledTimes(2))

    const message = JSON.stringify({
      type: 'notification.created',
      notification: {
        id: 'n-2',
        event_type: 'INCIDENT_RESOLVED',
        incident_id: 'i-2',
        monitor_id: 'm-1',
        created_at: '2026-11-25T10:00:00Z',
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(() => expect(listNotifications).toHaveBeenCalledTimes(3))
    expect(listNotifications).toHaveBeenLastCalledWith({
      limit: 10,
      offset: 0,
      eventType: undefined,
    })
  })

  it('refreshes history when delivery status changes', async () => {
    renderPage()
    await screen.findByText('HTTP 500')
    await authenticateSocket()
    await waitFor(() => expect(listNotifications).toHaveBeenCalledTimes(2))

    const message = JSON.stringify({
      type: 'notification.updated',
      data: {
        event_id: 'delivery-event-1',
        occurred_at: '2026-11-25T10:05:00Z',
        schema_version: 1,
        notification_id: 'n-1',
        delivery_id: 'd-1',
        status: 'DELIVERED',
        attempt_count: 1,
        max_attempts: 5,
        delivered_at: '2026-11-25T10:05:00Z',
        next_retry_at: null,
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(() => expect(listNotifications).toHaveBeenCalledTimes(3))
  })
})
