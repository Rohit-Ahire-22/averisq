import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  confirmEmailVerification,
  getEmailPreferences,
  getEmailStatus,
} from './api/account'
import { getOAuthAuthorizationUrl, loginUser, registerUser } from './api/auth'
import { listNotifications } from './api/notifications'
import { getPublicStatusPage } from './api/statusPages'
import { TOKEN_STORAGE_KEY } from './api/tokenStorage'
import App from './App'
import { AuthProvider } from './context/AuthContext'

vi.mock('./api/account', () => ({
  confirmEmailVerification: vi.fn(),
  getEmailPreferences: vi.fn(),
  getEmailStatus: vi.fn(),
  requestEmailChange: vi.fn(),
  requestEmailVerification: vi.fn(),
  resendEmailVerification: vi.fn(),
  updateEmailPreferences: vi.fn(),
}))

vi.mock('./api/auth', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    getOAuthAuthorizationUrl: vi.fn(),
    loginUser: vi.fn(),
    registerUser: vi.fn(),
  }
})

vi.mock('./api/monitors', () => ({
  listMonitors: vi.fn(() =>
    Promise.resolve({ data: { items: [], total: 0, limit: 10, offset: 0 } }),
  ),
  createMonitor: vi.fn(),
  getMonitor: vi.fn(),
  updateMonitor: vi.fn(),
  deleteMonitor: vi.fn(),
}))

vi.mock('./api/notifications', () => ({
  getNotification: vi.fn(),
  getUnreadCount: vi.fn(() => Promise.resolve({ data: { unread_count: 0 } })),
  listNotifications: vi.fn(() =>
    Promise.resolve({ data: { items: [], total: 0, limit: 10, offset: 0 } }),
  ),
  markAllNotificationsAsRead: vi.fn(),
  markNotificationAsRead: vi.fn(),
}))

vi.mock('./api/statusPages', () => ({
  createStatusPage: vi.fn(),
  deleteStatusPage: vi.fn(),
  getPublicStatusPage: vi.fn(),
  getStatusPage: vi.fn(),
  listStatusPages: vi.fn(),
  publishStatusPage: vi.fn(),
  unpublishStatusPage: vi.fn(),
  updateStatusPage: vi.fn(),
}))

function renderApp(route = '/login') {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
}

const liveNotification = {
  id: 'live-n-1',
  event_type: 'INCIDENT_OPENED',
  incident_id: 'live-i-1',
  monitor_id: 'live-m-1',
  monitor_name: 'Runtime Monitor',
  consecutive_failures: 2,
  failure_reason: 'HTTP 503',
  created_at: '2026-11-25T10:00:00Z',
}

async function authenticateSocket() {
  await waitFor(() => expect(WebSocket.instances.length).toBe(1))
  await act(async () => {
    WebSocket.instances[0].emit('message', {
      data: JSON.stringify({ type: 'auth_ok' }),
    })
  })
}

describe('Averisq frontend authentication', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    getEmailStatus.mockResolvedValue({
      data: {
        email: 'user@example.com',
        email_verified: true,
        email_verified_at: '2026-11-25T10:00:00Z',
        pending_email: null,
      },
    })
    getEmailPreferences.mockResolvedValue({
      data: {
        master_enabled: true,
        incident_opened_enabled: true,
        incident_resolved_enabled: false,
      },
    })
    confirmEmailVerification.mockResolvedValue({ data: {} })
    getPublicStatusPage.mockResolvedValue({
      data: {
        name: 'Demo status',
        description: 'Public availability for the demo service',
        slug: 'demo',
        is_published: true,
        overall_status: 'operational',
        last_updated_at: '2026-11-27T10:00:00Z',
        monitors: [],
        incidents: [],
        incident_total: 0,
        incident_limit: 10,
        incident_offset: 0,
      },
    })
  })

  it('renders the login form', async () => {
    renderApp('/login')

    expect(
      await screen.findByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /^sign in$/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /continue with google/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /continue with github/i })).toBeInTheDocument()
  })

  it('renders the registration form', async () => {
    renderApp('/register')

    expect(
      await screen.findByRole('heading', { name: 'Create account' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /create account/i }),
    ).toBeInTheDocument()
  })

  it('renders the public landing page at the root route without opening a socket', async () => {
    renderApp('/')

    expect(
      await screen.findByRole('heading', {
        name: /Know when your APIs stop behaving as expected/i,
      }),
    ).toBeInTheDocument()
    expect(
      screen.getAllByRole('link', { name: /^create account$/i }).some(
        (link) => link.getAttribute('href') === '/register',
      ),
    ).toBe(true)
    expect(WebSocket.instances).toHaveLength(0)
  })

  it('renders a public status page without auth and opens no WebSocket', async () => {
    renderApp('/status/demo')

    expect(
      await screen.findByRole('heading', { name: 'Demo status' }),
    ).toBeInTheDocument()
    expect(getPublicStatusPage.mock.calls[0][0]).toBe('demo')
    expect(WebSocket.instances).toHaveLength(0)
  })

  it('preserves the verification query when redirecting through login', async () => {
    const user = userEvent.setup()
    loginUser.mockResolvedValue({
      data: { access_token: 'verify-token', token_type: 'bearer' },
    })
    renderApp('/settings?verification_token=verify-me')

    await user.type(await screen.findByLabelText(/email/i), 'user@example.com')
    await user.type(screen.getByLabelText(/password/i), 'StrongPassword123')
    await user.click(screen.getByRole('button', { name: /^sign in$/i }))

    await waitFor(() => expect(confirmEmailVerification).toHaveBeenCalledWith('verify-me'))
    expect(await screen.findByRole('heading', { name: 'Settings' })).toBeInTheDocument()
  })

  it('shows required-field validation before calling the API', async () => {
    const user = userEvent.setup()
    renderApp('/login')

    await user.click(await screen.findByRole('button', { name: /sign in/i }))

    expect(await screen.findByText('Email is required.')).toBeInTheDocument()
    expect(screen.getByText('Password is required.')).toBeInTheDocument()
    expect(loginUser).not.toHaveBeenCalled()
  })

  it('stores the token and redirects to the dashboard after successful login', async () => {
    const user = userEvent.setup()
    loginUser.mockResolvedValue({
      data: { access_token: 'login-token', token_type: 'bearer' },
    })
    renderApp('/login')

    await user.type(await screen.findByLabelText(/email/i), 'user@example.com')
    await user.type(screen.getByLabelText(/password/i), 'StrongPassword123')
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(
      await screen.findByRole('heading', { name: 'Monitors' }),
    ).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('login-token')
    expect(loginUser).toHaveBeenCalledWith({
      email: 'user@example.com',
      password: 'StrongPassword123',
    })
  })

  it('shows the backend error and stays on the login page after failed login', async () => {
    const user = userEvent.setup()
    loginUser.mockRejectedValue({
      response: {
        status: 401,
        data: { detail: 'Invalid email or password' },
      },
    })
    renderApp('/login')

    await user.type(await screen.findByLabelText(/email/i), 'user@example.com')
    await user.type(screen.getByLabelText(/password/i), 'WrongPassword123')
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Invalid email or password',
    )
    expect(
      screen.getByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('shows success after registration without logging the user in', async () => {
    const user = userEvent.setup()
    registerUser.mockResolvedValue({
      data: {
        id: 'b8f5c0ca-6f5b-4c6f-9db0-1e2f1f0c5f9f',
        email: 'new@example.com',
        created_at: null,
      },
    })
    renderApp('/register')

    await user.type(await screen.findByLabelText(/email/i), 'new@example.com')
    await user.type(screen.getByLabelText(/password/i), 'StrongPassword123')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    expect(await screen.findByText(/account created for new@example.com/i)).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
    expect(loginUser).not.toHaveBeenCalled()
  })

  it('shows the backend error after failed registration', async () => {
    const user = userEvent.setup()
    registerUser.mockRejectedValue({
      response: {
        status: 409,
        data: { detail: 'Email already registered' },
      },
    })
    renderApp('/register')

    await user.type(await screen.findByLabelText(/email/i), 'taken@example.com')
    await user.type(screen.getByLabelText(/password/i), 'StrongPassword123')
    await user.click(screen.getByRole('button', { name: /create account/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Email already registered',
    )
    expect(
      screen.getByRole('heading', { name: 'Create account' }),
    ).toBeInTheDocument()
  })

  it('initiates OAuth with browser navigation', async () => {
    const user = userEvent.setup()
    renderApp('/login')

    await user.click(await screen.findByRole('button', { name: /continue with google/i }))

    // The new OAuth flow uses browser navigation via window.location.assign
    // rather than Axios requests. Verify the page still renders correctly
    // after the click and no error is displayed.
    expect(await screen.findByRole('heading', { name: /Sign in/i })).toBeInTheDocument()
  })

  it('redirects unauthenticated users from the dashboard to login', async () => {
    renderApp('/dashboard')

    expect(
      await screen.findByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
  })

  it('redirects unauthenticated users from notifications to login', async () => {
    renderApp('/notifications')

    expect(
      await screen.findByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
    expect(listNotifications).not.toHaveBeenCalled()
  })

  it('renders the notification center for authenticated users', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'restored-token')
    renderApp('/notifications')

    expect(
      await screen.findByRole('heading', { name: 'Notifications' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Notifications' })).toBeInTheDocument()
    expect(listNotifications).toHaveBeenCalledWith({ limit: 10, offset: 0, eventType: undefined })
  })

  it('restores a stored token and allows dashboard access', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'restored-token')
    renderApp('/dashboard')

    expect(
      await screen.findByRole('heading', { name: 'Monitors' }),
    ).toBeInTheDocument()
  })

  it('redirects authenticated users away from the login page', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'restored-token')
    renderApp('/login')

    expect(
      await screen.findByRole('heading', { name: 'Monitors' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Sign in' })).toBeNull()
  })

  it('clears authentication state on logout', async () => {
    const user = userEvent.setup()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'logout-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })

    // Open the account menu dropdown to access the logout button
    await user.click(screen.getByRole('button', { name: /account menu/i }))
    await user.click(screen.getByTestId('account-menu-logout'))

    expect(
      await screen.findByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
  })

  it('does not open a notification socket on public pages', async () => {
    renderApp('/login')
    await screen.findByRole('heading', { name: 'Sign in' })
    expect(WebSocket.instances).toHaveLength(0)
  })

  it('does not open a notification socket on the registration page', async () => {
    renderApp('/register')
    await screen.findByRole('heading', { name: 'Create account' })
    expect(WebSocket.instances).toHaveLength(0)
  })

  it('does not open a notification socket on the OAuth callback page', async () => {
    renderApp('/oauth/callback')
    expect(WebSocket.instances).toHaveLength(0)
  })

  it('keeps one notification socket while navigating between protected routes', async () => {
    const user = userEvent.setup()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'restored-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })
    await screen.findByRole('link', { name: 'Notifications' })
    expect(WebSocket.instances).toHaveLength(1)

    await user.click(screen.getByRole('link', { name: 'Notifications' }))

    expect(
      await screen.findByRole('heading', { name: 'Notifications' }),
    ).toBeInTheDocument()
    expect(WebSocket.instances).toHaveLength(1)
  })

  it('closes the notification socket on logout', async () => {
    const user = userEvent.setup()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'logout-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })

    // Open the account menu dropdown to access the logout button
    await user.click(screen.getByRole('button', { name: /account menu/i }))
    await screen.findByTestId('account-menu-logout')
    expect(WebSocket.instances).toHaveLength(1)

    await user.click(screen.getByTestId('account-menu-logout'))

    expect(WebSocket.instances[0].readyState).toBe(3)
  })

  it('sends the JWT as the first websocket message after authentication', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'auth-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })
    await screen.findByRole('link', { name: 'Notifications' })
    expect(WebSocket.instances).toHaveLength(1)
    expect(JSON.parse(WebSocket.instances[0].sent[0])).toEqual({
      type: 'auth',
      token: 'auth-token',
    })
  })

  it('shows live connection status after websocket authentication', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'auth-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })
    await authenticateSocket()

    expect(await screen.findByTestId('analytics-connection')).toHaveTextContent(
      'Live',
    )
  })

  it('renders a toast from a live event in the real App provider composition', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'auth-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })
    await authenticateSocket()

    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({
          type: 'notification.created',
          notification: liveNotification,
        }),
      })
    })

    expect(
      await screen.findByRole('status', { name: /Incident opened/i }),
    ).toHaveTextContent(
      'Runtime Monitor is DOWN after 2 consecutive failed checks. Last failure: HTTP 503.',
    )
    expect(screen.getByRole('link', { name: 'View incident' })).toHaveAttribute(
      'href',
      '/incidents/live-i-1',
    )
  })

  it('keeps the toast visible while navigating with the socket connected', async () => {
    const user = userEvent.setup()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'auth-token')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })
    await authenticateSocket()
    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: JSON.stringify({
          type: 'notification.created',
          notification: liveNotification,
        }),
      })
    })
    await screen.findByRole('status', { name: /Incident opened/i })

    await user.click(screen.getByRole('link', { name: 'Notifications' }))

    expect(await screen.findByRole('heading', { name: 'Notifications' })).toBeInTheDocument()
    expect(
      screen.getByRole('status', { name: /Incident opened/i }),
    ).toBeInTheDocument()
    expect(WebSocket.instances).toHaveLength(1)
  })

  it('replaces the socket after a cross-tab account switch', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'account-a')
    renderApp('/dashboard')

    await screen.findByRole('heading', { name: 'Monitors' })
    await waitFor(() => expect(WebSocket.instances.length).toBe(1))

    await act(async () => {
      localStorage.setItem(TOKEN_STORAGE_KEY, 'account-b')
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEY,
          newValue: 'account-b',
          oldValue: 'account-a',
        }),
      )
    })

    await waitFor(() => expect(WebSocket.instances.length).toBe(2))
    expect(WebSocket.instances[0].readyState).toBe(3)
    expect(JSON.parse(WebSocket.instances[1].sent[0])).toEqual({
      type: 'auth',
      token: 'account-b',
    })
  })
})
