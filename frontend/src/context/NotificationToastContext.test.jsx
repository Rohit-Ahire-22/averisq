import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { getUnreadCount } from '../api/notifications'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import { NotificationToastProvider } from '../context/NotificationToastContext'

vi.mock('../api/notifications', () => ({
  getUnreadCount: vi.fn(),
}))

const openedNotification = {
  id: 'n-1',
  event_type: 'INCIDENT_OPENED',
  incident_id: 'i-1',
  monitor_id: 'm-1',
  monitor_name: 'API Monitor',
  consecutive_failures: 3,
  failure_threshold: 3,
  failure_reason: 'HTTP 500',
  created_at: '2026-11-25T10:00:00Z',
}

const resolvedNotification = {
  id: 'n-2',
  event_type: 'INCIDENT_RESOLVED',
  incident_id: 'i-1',
  monitor_id: 'm-1',
  monitor_name: 'API Monitor',
  consecutive_successes: 2,
  recovery_threshold: 2,
  created_at: '2026-11-25T10:02:00Z',
}

const secondOpenedNotification = {
  ...openedNotification,
  id: 'n-3',
  incident_id: 'i-2',
  monitor_name: 'Secondary API',
}

function renderApp(route = '/dashboard') {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <NotificationToastProvider>
            <Routes>
              <Route path="/dashboard" element={<div>Dashboard page</div>} />
              <Route path="/incidents/:incidentId" element={<div>Incident page</div>} />
              <Route path="/login" element={<div>Login page</div>} />
              <Route path="/status/:slug" element={<div>Public status page</div>} />
            </Routes>
          </NotificationToastProvider>
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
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

async function emitNotification(notification) {
  await act(async () => {
    WebSocket.instances[0].emit('message', {
      data: JSON.stringify({
        type: 'notification.created',
        notification,
      }),
    })
  })
}

describe('NotificationToastProvider', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    getUnreadCount.mockResolvedValue({ data: { unread_count: 0 } })
  })

  it('shows a meaningful incident toast on a protected page and links to the incident', async () => {
    renderApp()
    await authenticateSocket()
    await emitNotification(openedNotification)

    expect(await screen.findByRole('status')).toHaveTextContent(
      'API Monitor is DOWN after 3 consecutive failed checks. Last failure: HTTP 500.',
    )
    expect(screen.getByRole('link', { name: 'View incident' })).toHaveAttribute(
      'href',
      '/incidents/i-1',
    )
  })

  it('shows a truthful recovery message for a resolved incident', async () => {
    renderApp()
    await authenticateSocket()
    await emitNotification(resolvedNotification)

    expect(await screen.findByRole('status')).toHaveTextContent(
      'API Monitor has recovered and is responding successfully again. It passed 2 consecutive successful checks.',
    )
    expect(screen.getByRole('link', { name: 'View incident' })).toHaveAttribute(
      'href',
      '/incidents/i-1',
    )
  })

  it('uses a red top-right toast with detailed incident information for opened events', async () => {
    renderApp()
    await authenticateSocket()
    await emitNotification(openedNotification)

    const status = await screen.findByRole('status')
    const viewport = screen.getByLabelText('Live notifications')

    expect(viewport).toHaveClass(
      'fixed',
      'top-4',
      'right-4',
      'z-40',
      'sm:top-6',
      'sm:right-6',
      'w-[min(26rem,calc(100vw-2rem))]',
      'pointer-events-none',
    )
    expect(status).toHaveClass(
      'border-rose-500/40',
      'from-rose-950/95',
      'motion-reduce:transition-none',
    )
    expect(status).toHaveAttribute('aria-live', 'polite')
    expect(status).toHaveAttribute('aria-atomic', 'true')
    expect(status).toHaveAttribute('aria-labelledby', 'notification-toast-title-1')
    expect(screen.getByText('Incident opened')).toHaveClass('text-rose-300')
    expect(
      screen.getByText(
        'API Monitor is DOWN after 3 consecutive failed checks. Last failure: HTTP 500.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('Last failure')).toBeInTheDocument()
    expect(screen.getByText('HTTP 500')).toBeInTheDocument()
    expect(screen.getByText('Failure threshold')).toBeInTheDocument()
    expect(screen.getByText('3 failed checks')).toBeInTheDocument()
    expect(screen.getByText('Consecutive failures')).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument()
    expect(screen.getByText(/Opened at/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Dismiss notification n-1' })).toHaveClass(
      'focus-visible:ring-2',
    )
  })

  it('uses a green toast with recovery details for resolved events', async () => {
    renderApp()
    await authenticateSocket()
    await emitNotification(resolvedNotification)

    const status = await screen.findByRole('status')

    expect(status).toHaveClass('border-emerald-500/40', 'from-emerald-950/95')
    expect(screen.getByText('Incident resolved')).toHaveClass('text-emerald-300')
    expect(
      screen.getByText(
        'API Monitor has recovered and is responding successfully again. It passed 2 consecutive successful checks.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('Recovery threshold')).toBeInTheDocument()
    expect(screen.getByText('2 successful checks')).toBeInTheDocument()
    expect(screen.getByText('Consecutive successes')).toBeInTheDocument()
    expect(screen.getByText('2')).toBeInTheDocument()
    expect(screen.getByText(/Resolved at/)).toBeInTheDocument()
  })

  it('omits empty optional details instead of showing undefined, null, or dashes', async () => {
    renderApp()
    await authenticateSocket()
    await emitNotification({
      id: 'n-sparse',
      event_type: 'INCIDENT_OPENED',
      incident_id: 'i-sparse',
      monitor_id: 'm-sparse',
      created_at: '2026-11-25T10:04:00Z',
    })

    const status = await screen.findByRole('status')

    expect(status).toHaveTextContent('A monitor is DOWN.')
    expect(status).not.toHaveTextContent(/undefined|null|NaN|—/)
    expect(status).not.toHaveTextContent('Last failure')
    expect(status).not.toHaveTextContent('Failure threshold')
    expect(status).not.toHaveTextContent('Consecutive failures')
    expect(status).toHaveTextContent('Opened at')
  })

  it('navigates to the incident and dismisses the toast when the action is clicked', async () => {
    const user = userEvent.setup()
    renderApp()
    await authenticateSocket()
    await emitNotification(openedNotification)

    await user.click(screen.getByRole('link', { name: 'View incident' }))

    expect(await screen.findByText('Incident page')).toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('shows multiple simultaneous events without cross-account duplication', async () => {
    renderApp()
    await authenticateSocket()

    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({
          type: 'notification.created',
          notification: openedNotification,
        }),
      })
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({
          type: 'notification.created',
          notification: secondOpenedNotification,
        }),
      })
    })

    expect(await screen.findAllByRole('status')).toHaveLength(2)
    expect(screen.getByText(/API Monitor is DOWN/)).toBeInTheDocument()
    expect(screen.getByText(/Secondary API is DOWN/)).toBeInTheDocument()
  })

  it('deduplicates a repeated live event and dismisses on demand', async () => {
    const user = userEvent.setup()
    renderApp()
    await authenticateSocket()
    await emitNotification(openedNotification)
    await emitNotification(openedNotification)
    await screen.findByRole('status')

    expect(screen.getAllByRole('status')).toHaveLength(1)
    await user.click(screen.getByRole('button', { name: 'Dismiss notification n-1' }))
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('does not connect or show toasts on a public route', () => {
    renderApp('/login')

    expect(WebSocket.instances).toHaveLength(0)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('does not connect or show toasts on a public status page', async () => {
    renderApp('/status/demo')

    expect(await screen.findByText('Public status page')).toBeInTheDocument()
    expect(WebSocket.instances).toHaveLength(0)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })
})
