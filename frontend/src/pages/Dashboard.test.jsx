import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { getDashboardAnalytics, getRecentChecks } from '../api/analytics'
import {
  createMonitor,
  deleteMonitor,
  getMonitor,
  listMonitors,
  updateMonitor,
} from '../api/monitors'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import App from '../App'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import Dashboard from './Dashboard'

vi.mock('../api/analytics', () => ({
  getDashboardAnalytics: vi.fn(),
  getRecentChecks: vi.fn(),
}))

vi.mock('../api/monitors', () => ({
  listMonitors: vi.fn(),
  createMonitor: vi.fn(),
  getMonitor: vi.fn(),
  updateMonitor: vi.fn(),
  deleteMonitor: vi.fn(),
}))

function analyticsResponse() {
  return {
    data: {
      range: '24h',
      from: '2026-01-01T12:00:00.000Z',
      to: '2026-01-02T12:00:00.000Z',
      bucket_minutes: 5,
      generated_at: '2026-01-02T12:00:00.000Z',
      definitions: {},
      kpis: {
        total_monitors: 0,
        enabled_monitors: 0,
        healthy_monitors: 0,
        degraded_monitors: 0,
        unhealthy_monitors: 0,
        monitors_without_data: 0,
        total_checks: 0,
        successful_checks: 0,
        failed_checks: 0,
        success_rate_percentage: null,
        uptime_percentage: null,
        coverage_percentage: 0,
        average_response_time_ms: null,
        p95_response_time_ms: null,
        last_check_at: null,
        insufficient_history: true,
      },
      monitors: [],
      series: [],
    },
  }
}

function kpiValue(label) {
  const definition = screen.getByText(label).closest('dl')
  return definition?.querySelector('dd')?.textContent
}

function checkMessage(eventId, overrides = {}) {
  return JSON.stringify({
    type: 'monitor.check.created',
    data: {
      event_id: eventId,
      monitor_id: monitor.id,
      monitor_name: monitor.name,
      checked_at: '2026-11-25T12:00:00Z',
      is_success: true,
      status_code: 200,
      response_time_ms: 120,
      error_message: null,
      ...overrides,
    },
  })
}

function recentCheck(overrides = {}) {
  return {
    check_id: 'check-1',
    monitor_id: monitor.id,
    monitor_name: monitor.name,
    checked_at: '2026-11-25T12:00:00Z',
    response_time_ms: 120,
    is_success: true,
    status_code: 200,
    ...overrides,
  }
}

const monitor = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Primary API',
  url: 'https://api.example.com/health',
  interval: 60,
  status: 'active',
  method: 'GET',
  failure_threshold: 3,
  recovery_threshold: 2,
}

const secondMonitor = {
  id: '22222222-2222-2222-2222-222222222222',
  name: 'Secondary API',
  url: 'https://api.example.org/status',
  interval: 120,
  status: 'active',
  method: 'POST',
  failure_threshold: 3,
  recovery_threshold: 2,
}

const advancedMonitor = {
  ...monitor,
  method: 'POST',
  timeout_seconds: 7,
  expected_status_code: 204,
  request_headers: { 'X-Environment': 'production' },
  has_request_body: true,
  status: 'active',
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

function renderDashboard() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <Dashboard />
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('Averisq monitor management dashboard', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'dashboard-token')

    listMonitors.mockResolvedValue(listResponse([]))
    getDashboardAnalytics.mockResolvedValue(analyticsResponse())
    getRecentChecks.mockResolvedValue({ data: { generated_at: '2026-01-02T12:00:00.000Z', checks: [] } })
    createMonitor.mockResolvedValue({ data: monitor })
    getMonitor.mockResolvedValue({ data: monitor })
    updateMonitor.mockResolvedValue({ data: monitor })
    deleteMonitor.mockResolvedValue({})
  })

  it('loads and displays monitors owned by the authenticated user', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))

    renderDashboard()

    expect(await screen.findByText('Primary API')).toBeInTheDocument()
    expect(screen.getByText(monitor.url)).toBeInTheDocument()
    expect(screen.getByText('60 seconds')).toBeInTheDocument()
    expect(screen.getByText('active')).toBeInTheDocument()
    expect(screen.getByLabelText('Protocol: HTTPS')).toHaveTextContent('HTTPS')
    expect(screen.getByLabelText('Method: GET')).toHaveTextContent('GET')
    expect(listMonitors).toHaveBeenCalledWith({ limit: 10, offset: 0 })
  })

  it('shows a loading state while the first request is pending', async () => {
    let resolveList
    listMonitors.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveList = resolve
        }),
    )

    renderDashboard()

    expect(screen.getByRole('status', { name: 'monitors' })).toHaveTextContent(
      'Loading monitors...',
    )

    await waitFor(() => expect(resolveList).toBeTypeOf('function'))
    await act(async () => {
      resolveList(listResponse([monitor]))
    })

    expect(await screen.findByText('Primary API')).toBeInTheDocument()
  })

  it('shows an empty state when the user has no monitors', async () => {
    renderDashboard()

    expect(await screen.findByText('No monitors yet')).toBeInTheDocument()
  })

  it('shows backend list errors and allows retry', async () => {
    listMonitors
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Backend unavailable' } },
      })
      .mockResolvedValue(listResponse([monitor]))

    const user = userEvent.setup()
    renderDashboard()

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable')

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('Primary API')).toBeInTheDocument()
    expect(listMonitors).toHaveBeenCalledTimes(2)
  })

  it('requests the next page with the backend offset', async () => {
    listMonitors
      .mockResolvedValueOnce(listResponse([monitor], { total: 12 }))
      .mockResolvedValueOnce(
        listResponse([secondMonitor], { total: 12, offset: 10 }),
      )

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Next' }))

    await waitFor(() =>
      expect(listMonitors).toHaveBeenLastCalledWith({ limit: 10, offset: 10 }),
    )
    expect(await screen.findByText('Secondary API')).toBeInTheDocument()
  })

  it('opens the create form with backend-supported fields and default thresholds', async () => {
    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'New monitor' }))

    expect(
      await screen.findByRole('heading', { name: 'Create monitor' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toBeInTheDocument()
    expect(screen.getByLabelText('URL')).toBeInTheDocument()
    expect(screen.getByLabelText('Check interval (seconds)')).toBeInTheDocument()
    expect(screen.getByLabelText('Consecutive failures to trigger incident')).toHaveValue(3)
    expect(screen.getByLabelText('Consecutive successes to resolve incident')).toHaveValue(2)
  })

  it('validates required create fields before calling the API', async () => {
    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'New monitor' }))
    await user.clear(await screen.findByLabelText('Check interval (seconds)'))
    await user.click(await screen.findByRole('button', { name: 'Create monitor' }))

    expect(await screen.findByText('Name is required.')).toBeInTheDocument()
    expect(screen.getByText('URL is required.')).toBeInTheDocument()
    expect(screen.getByText('Check interval is required.')).toBeInTheDocument()
    expect(createMonitor).not.toHaveBeenCalled()
  })

  it('validates URL and interval format before calling the API', async () => {
    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'New monitor' }))
    await user.type(await screen.findByLabelText('Name'), 'Primary API')
    await user.type(screen.getByLabelText('URL'), 'not-a-url')
    await user.clear(screen.getByLabelText('Check interval (seconds)'))
    await user.type(screen.getByLabelText('Check interval (seconds)'), '5')
    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(await screen.findByText(/valid URL/)).toBeInTheDocument()
    expect(screen.getByText('Check interval must be between 60 and 3600 seconds.')).toBeInTheDocument()
    expect(createMonitor).not.toHaveBeenCalled()
  })

  it('creates a monitor with thresholds and refreshes the list', async () => {
    listMonitors
      .mockResolvedValueOnce(listResponse([]))
      .mockResolvedValueOnce(listResponse([monitor], { total: 1 }))

    const user = userEvent.setup()
    renderDashboard()

    await screen.findByText('No monitors yet')
    await user.click(screen.getByRole('button', { name: 'New monitor' }))
    await user.type(await screen.findByLabelText('Name'), 'Primary API')
    await user.type(screen.getByLabelText('URL'), monitor.url)
    await user.clear(screen.getByLabelText('Check interval (seconds)'))
    await user.type(screen.getByLabelText('Check interval (seconds)'), '60')
    await user.clear(screen.getByLabelText('Consecutive failures to trigger incident'))
    await user.type(screen.getByLabelText('Consecutive failures to trigger incident'), '5')
    await user.clear(screen.getByLabelText('Consecutive successes to resolve incident'))
    await user.type(screen.getByLabelText('Consecutive successes to resolve incident'), '4')
    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    await waitFor(() =>
      expect(createMonitor).toHaveBeenCalledWith({
        name: 'Primary API',
        url: monitor.url,
        interval: 60,
        failure_threshold: 5,
        recovery_threshold: 4,
      }),
    )
    expect(await screen.findByText('Primary API')).toBeInTheDocument()
    expect(screen.getByText('Monitor created.')).toBeInTheDocument()
    expect(listMonitors).toHaveBeenCalledTimes(2)
  }, 10000)

  it('creates a monitor with advanced request configuration', async () => {
    listMonitors
      .mockResolvedValueOnce(listResponse([]))
      .mockResolvedValueOnce(listResponse([monitor], { total: 1 }))

    const user = userEvent.setup()
    renderDashboard()

    await screen.findByText('No monitors yet')
    await user.click(screen.getByRole('button', { name: 'New monitor' }))
    await user.type(await screen.findByLabelText('Name'), 'Primary API')
    await user.type(screen.getByLabelText('URL'), monitor.url)
    await user.selectOptions(screen.getByLabelText('HTTP method'), 'POST')
    await user.clear(screen.getByLabelText('Timeout (seconds)'))
    await user.type(screen.getByLabelText('Timeout (seconds)'), '15')
    await user.type(screen.getByLabelText('Expected status code (optional)'), '204')
    const headersInput = screen.getByLabelText('Custom request headers (JSON)')
    await user.clear(headersInput)
    fireEvent.change(headersInput, { target: { value: '{"X-Environment":"production"}' } })
    fireEvent.change(screen.getByLabelText('Request body (optional)'), {
      target: { value: '{"probe":true}' },
    })
    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    await waitFor(() =>
      expect(createMonitor).toHaveBeenCalledWith({
        name: 'Primary API',
        url: monitor.url,
        interval: 60,
        failure_threshold: 3,
        recovery_threshold: 2,
        method: 'POST',
        timeout_seconds: 15,
        expected_status_code: 204,
        request_headers: { 'X-Environment': 'production' },
        request_body: '{"probe":true}',
      }),
    )
    expect(updateMonitor).not.toHaveBeenCalled()
  }, 10000)

  it('keeps the form open and maps backend field errors after failed create', async () => {
    createMonitor.mockRejectedValue({
      response: {
        status: 422,
        data: {
          detail: [{ loc: ['body', 'name'], msg: 'field required' }],
        },
      },
    })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'New monitor' }))
    await user.type(await screen.findByLabelText('Name'), 'Primary API')
    await user.type(screen.getByLabelText('URL'), monitor.url)
    await user.clear(screen.getByLabelText('Check interval (seconds)'))
    await user.type(screen.getByLabelText('Check interval (seconds)'), '60')
    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(await screen.findByText('field required')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('Primary API')
  }, 10000)

  it('loads existing values when editing a monitor', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))

    expect(
      await screen.findByRole('heading', { name: 'Edit monitor' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('Primary API')
    expect(screen.getByLabelText('URL')).toHaveValue(monitor.url)
    expect(screen.getByLabelText('Check interval (seconds)')).toHaveValue(60)
    expect(screen.getByLabelText('Consecutive failures to trigger incident')).toHaveValue(3)
    expect(screen.getByLabelText('Consecutive successes to resolve incident')).toHaveValue(2)
    expect(getMonitor).toHaveBeenCalledWith(monitor.id)
  })

  it('updates a monitor with PATCH and preserves thresholds when unchanged', async () => {
    const updated = { ...monitor, name: 'Renamed API' }
    listMonitors
      .mockResolvedValueOnce(listResponse([monitor]))
      .mockResolvedValueOnce(listResponse([updated], { total: 1 }))
    updateMonitor.mockResolvedValue({ data: updated })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))
    const nameInput = await screen.findByLabelText('Name')
    await user.clear(nameInput)
    await user.type(nameInput, 'Renamed API')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() =>
      expect(updateMonitor).toHaveBeenCalledWith(monitor.id, {
        name: 'Renamed API',
        url: monitor.url,
        interval: 60,
        failure_threshold: 3,
        recovery_threshold: 2,
      }),
    )
    expect(createMonitor).not.toHaveBeenCalled()
    expect(await screen.findByText('Renamed API')).toBeInTheDocument()
    expect(screen.getByText('Monitor updated.')).toBeInTheDocument()
  })

  it('editing only the name does not overwrite unrelated advanced settings', async () => {
    listMonitors.mockResolvedValue(listResponse([advancedMonitor]))
    getMonitor.mockResolvedValue({ data: advancedMonitor })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))
    const nameInput = await screen.findByLabelText('Name')
    await user.clear(nameInput)
    await user.type(nameInput, 'Renamed API')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() =>
      expect(updateMonitor).toHaveBeenCalledWith(advancedMonitor.id, {
        name: 'Renamed API',
        url: advancedMonitor.url,
        interval: 60,
        failure_threshold: 3,
        recovery_threshold: 2,
      }),
    )
    expect(createMonitor).not.toHaveBeenCalled()
  })

  it('editing only status sends the intended status change', async () => {
    listMonitors.mockResolvedValue(listResponse([advancedMonitor]))
    getMonitor.mockResolvedValue({ data: advancedMonitor })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))
    expect(await screen.findByLabelText('Monitor state')).toHaveValue('active')
    await user.selectOptions(screen.getByLabelText('Monitor state'), 'paused')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() =>
      expect(updateMonitor).toHaveBeenCalledWith(advancedMonitor.id, {
        name: advancedMonitor.name,
        url: advancedMonitor.url,
        interval: 60,
        failure_threshold: 3,
        recovery_threshold: 2,
        status: 'paused',
      }),
    )
    expect(createMonitor).not.toHaveBeenCalled()
  })

  it('validates edited values before calling the API', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))
    const intervalInput = await screen.findByLabelText('Check interval (seconds)')
    await user.clear(intervalInput)
    await user.type(intervalInput, '5')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(await screen.findByText('Check interval must be between 60 and 3600 seconds.')).toBeInTheDocument()
    expect(updateMonitor).not.toHaveBeenCalled()
  })

  it('validates threshold values before calling the API', async () => {
    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'New monitor' }))
    await user.type(await screen.findByLabelText('Name'), 'Primary API')
    await user.type(screen.getByLabelText('URL'), monitor.url)
    await user.clear(screen.getByLabelText('Consecutive failures to trigger incident'))
    await user.type(screen.getByLabelText('Consecutive failures to trigger incident'), '0')
    await user.clear(screen.getByLabelText('Consecutive successes to resolve incident'))
    await user.type(screen.getByLabelText('Consecutive successes to resolve incident'), '101')
    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(await screen.findByText('Failure threshold must be between 1 and 100.')).toBeInTheDocument()
    expect(screen.getByText('Recovery threshold must be between 1 and 100.')).toBeInTheDocument()
    expect(createMonitor).not.toHaveBeenCalled()
  })

  it('updates threshold values and sends them in payload', async () => {
    const updated = { ...monitor, failure_threshold: 4, recovery_threshold: 3 }
    listMonitors
      .mockResolvedValueOnce(listResponse([monitor]))
      .mockResolvedValueOnce(listResponse([updated], { total: 1 }))
    updateMonitor.mockResolvedValue({ data: updated })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))
    await user.clear(await screen.findByLabelText('Consecutive failures to trigger incident'))
    await user.type(screen.getByLabelText('Consecutive failures to trigger incident'), '4')
    await user.clear(screen.getByLabelText('Consecutive successes to resolve incident'))
    await user.type(screen.getByLabelText('Consecutive successes to resolve incident'), '3')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() =>
      expect(updateMonitor).toHaveBeenCalledWith(monitor.id, {
        name: monitor.name,
        url: monitor.url,
        interval: monitor.interval,
        failure_threshold: 4,
        recovery_threshold: 3,
      }),
    )
  })

  it('shows backend errors after failed update without closing the form', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))
    updateMonitor.mockRejectedValue({
      response: {
        status: 409,
        data: { detail: 'Monitor URL conflict' },
      },
    })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))
    await user.click(await screen.findByRole('button', { name: 'Save changes' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Monitor URL conflict')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('shows a retrieval error when editing a monitor no longer exists', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))
    getMonitor.mockRejectedValue({
      response: { status: 404, data: { detail: 'Monitor not found' } },
    })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Edit Primary API' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Monitor not found. Refresh the list.',
    )
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('requires confirmation before deleting a monitor', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Delete Primary API' }))
    expect(
      await screen.findByRole('heading', { name: 'Delete monitor' }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(deleteMonitor).not.toHaveBeenCalled()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('deletes a monitor and refreshes the list', async () => {
    listMonitors
      .mockResolvedValueOnce(listResponse([monitor]))
      .mockResolvedValueOnce(listResponse([]))

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Delete Primary API' }))
    await user.click(await screen.findByRole('button', { name: 'Delete monitor' }))

    await waitFor(() => expect(deleteMonitor).toHaveBeenCalledWith(monitor.id))
    expect(await screen.findByText('No monitors yet')).toBeInTheDocument()
    expect(screen.getByText('Monitor deleted.')).toBeInTheDocument()
  })

  it('shows backend errors after failed delete', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))
    deleteMonitor.mockRejectedValue({
      response: { status: 500, data: { detail: 'Delete failed' } },
    })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Delete Primary API' }))
    await user.click(await screen.findByRole('button', { name: 'Delete monitor' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Delete failed')
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('refreshes the list after deleting a monitor that no longer exists', async () => {
    listMonitors.mockResolvedValue(listResponse([monitor]))
    deleteMonitor.mockRejectedValue({
      response: { status: 404, data: { detail: 'Monitor not found' } },
    })

    const user = userEvent.setup()
    renderDashboard()

    await user.click(await screen.findByRole('button', { name: 'Delete Primary API' }))
    await user.click(await screen.findByRole('button', { name: 'Delete monitor' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Monitor not found. Refresh the list.',
    )
    expect(listMonitors).toHaveBeenCalledTimes(2)
  })

  it('does not load monitor data for unauthenticated users', async () => {
    localStorage.clear()

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>,
    )

    expect(
      await screen.findByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
    expect(listMonitors).not.toHaveBeenCalled()
  })

  it('loads analytics and requests a different time range', async () => {
    const user = userEvent.setup()
    renderDashboard()

    await waitFor(() =>
      expect(getDashboardAnalytics).toHaveBeenCalledWith('24h'),
    )
    expect(await screen.findByText('API health overview')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Analytics time range'), '7d')

    await waitFor(() =>
      expect(getDashboardAnalytics).toHaveBeenLastCalledWith('7d'),
    )
  })

  it('silently refreshes analytics once per monitor check event', async () => {
    renderDashboard()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await waitFor(() =>
      expect(getDashboardAnalytics).toHaveBeenCalledWith('24h'),
    )

    const initialCalls = getDashboardAnalytics.mock.calls.length
    const message = JSON.stringify({
      type: 'monitor.check.created',
      data: {
        event_id: 'check-1',
        monitor_id: '11111111-1111-1111-1111-111111111111',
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

    await waitFor(
      () => expect(getDashboardAnalytics.mock.calls.length).toBe(initialCalls + 1),
      { timeout: 2000 },
    )
    expect(screen.queryByRole('status', { name: 'analytics' })).toBeNull()
  })

  it('silently refreshes monitors and analytics on monitor configuration events', async () => {
    renderDashboard()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await waitFor(() =>
      expect(getDashboardAnalytics).toHaveBeenCalledWith('24h'),
    )
    await waitFor(() => expect(listMonitors).toHaveBeenCalled())

    const initialAnalyticsCalls = getDashboardAnalytics.mock.calls.length
    const initialMonitorCalls = listMonitors.mock.calls.length
    const message = JSON.stringify({
      type: 'monitor.created',
      data: {
        event_id: 'monitor-event-1',
        occurred_at: '2026-11-25T12:00:00Z',
        schema_version: 1,
        monitor_id: monitor.id,
        monitor_name: monitor.name,
        status: 'active',
        interval: 60,
        failure_threshold: 3,
        recovery_threshold: 2,
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(
      () =>
        expect(listMonitors.mock.calls.length).toBe(initialMonitorCalls + 1),
      { timeout: 2000 },
    )
    await waitFor(
      () =>
        expect(getDashboardAnalytics.mock.calls.length).toBe(
          initialAnalyticsCalls + 1,
        ),
      { timeout: 2000 },
    )
  })

  it('refreshes the recent-check feed and renders persisted checks after a check event', async () => {
    getRecentChecks
      .mockResolvedValueOnce({
        data: { generated_at: '2026-01-02T12:00:00.000Z', checks: [] },
      })
      .mockResolvedValueOnce({
        data: {
          generated_at: '2026-11-25T12:00:00.000Z',
          checks: [recentCheck()],
        },
      })

    renderDashboard()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await waitFor(() => expect(getRecentChecks).toHaveBeenCalledTimes(1))

    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: checkMessage('check-1'),
      })
    })

    await waitFor(() => expect(getRecentChecks).toHaveBeenCalledTimes(2), {
      timeout: 2000,
    })
    expect(
      await screen.findByRole('img', {
        name: 'Recent check activity with 1 checks',
      }),
    ).toBeInTheDocument()
  })

  it('coalesces rapid distinct check events into one analytics and feed refresh', async () => {
    renderDashboard()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalled())
    const initialAnalyticsCalls = getDashboardAnalytics.mock.calls.length
    const initialRecentCalls = getRecentChecks.mock.calls.length

    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: checkMessage('check-rapid-1'),
      })
      WebSocket.instances[0].emit('message', {
        data: checkMessage('check-rapid-2'),
      })
      WebSocket.instances[0].emit('message', {
        data: checkMessage('check-rapid-3'),
      })
    })

    await waitFor(
      () =>
        expect(getDashboardAnalytics.mock.calls.length).toBe(
          initialAnalyticsCalls + 1,
        ),
      { timeout: 2000 },
    )
    await waitFor(
      () => expect(getRecentChecks.mock.calls.length).toBe(initialRecentCalls + 1),
      { timeout: 2000 },
    )
  })

  it('restores the selected analytics range after remounting', async () => {
    const user = userEvent.setup()
    const { unmount } = renderDashboard()

    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalledWith('24h'))
    await user.selectOptions(screen.getByLabelText('Analytics time range'), '30d')

    await waitFor(() =>
      expect(localStorage.getItem('averisq_analytics_range')).toBe('30d'),
    )
    expect(screen.getByLabelText('Analytics time range')).toHaveValue('30d')

    unmount()
    getDashboardAnalytics.mockClear()
    renderDashboard()

    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalledWith('30d'))
    expect(screen.getByLabelText('Analytics time range')).toHaveValue('30d')
  })

  it('keeps persisted analytics visible when a silent refresh fails', async () => {
    getDashboardAnalytics
      .mockResolvedValueOnce(analyticsResponse())
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Analytics refresh failed.' } },
      })
    getRecentChecks
      .mockResolvedValueOnce({
        data: { generated_at: '2026-01-02T12:00:00.000Z', checks: [] },
      })
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Feed refresh failed.' } },
      })

    renderDashboard()

    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('API health overview')).toBeInTheDocument()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: checkMessage('check-refresh-failure'),
      })
    })

    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalledTimes(2), {
      timeout: 2000,
    })
    expect((await screen.findAllByText(/refresh failed/i)).length).toBeGreaterThan(0)
    expect(screen.getByText('API health overview')).toBeInTheDocument()
  })

  it('ignores a stale analytics response after a newer snapshot is displayed', async () => {
    const newer = analyticsResponse()
    newer.data.generated_at = '2026-11-25T12:00:00.000Z'
    newer.data.kpis.total_checks = 2
    const stale = analyticsResponse()
    stale.data.generated_at = '2026-01-01T12:00:00.000Z'
    stale.data.kpis.total_checks = 99

    getDashboardAnalytics.mockResolvedValueOnce(newer).mockResolvedValueOnce(stale)

    renderDashboard()

    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('API health overview')).toBeInTheDocument()
    expect(kpiValue('Total checks')).toBe('2')

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await act(async () => {
      WebSocket.instances[0].emit('message', {
        data: checkMessage('check-stale-response'),
      })
    })

    await waitFor(() => expect(getDashboardAnalytics).toHaveBeenCalledTimes(2), {
      timeout: 2000,
    })
    await waitFor(() => expect(getRecentChecks).toHaveBeenCalledTimes(2), {
      timeout: 2000,
    })
    expect(kpiValue('Total checks')).toBe('2')
  })
})
