import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useNavigate } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { getMonitorAnalytics } from '../api/analytics'
import { getMonitorIncidents } from '../api/incidents'
import {
  getMonitorResultDetail,
  getMonitorResults,
  getMonitorStatistics,
} from '../api/monitorResults'
import { getMonitor, listMonitors, setMonitorStatus } from '../api/monitors'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import App from '../App'
import { AuthProvider } from '../context/AuthContext'
import { formatTimestamp } from '../utils/formatters'

vi.mock('../api/analytics', () => ({
  getDashboardAnalytics: vi.fn(),
  getMonitorAnalytics: vi.fn(),
  getRecentChecks: vi.fn(),
}))

vi.mock('../api/monitors', () => ({
  listMonitors: vi.fn(),
  createMonitor: vi.fn(),
  getMonitor: vi.fn(),
  updateMonitor: vi.fn(),
  setMonitorStatus: vi.fn(),
  deleteMonitor: vi.fn(),
}))

vi.mock('../api/monitorResults', () => ({
  getMonitorResultDetail: vi.fn(),
  getMonitorResults: vi.fn(),
  getMonitorStatistics: vi.fn(),
}))

vi.mock('../api/incidents', () => ({
  getMonitorIncidents: vi.fn(),
}))

const monitorId = '11111111-1111-1111-1111-111111111111'
const secondMonitorId = '22222222-2222-2222-2222-222222222222'

const monitor = {
  id: monitorId,
  name: 'Primary API',
  url: 'https://api.example.com/health',
  interval: 60,
  status: 'active',
  method: 'GET',
  timeout_seconds: 10,
  failure_threshold: 5,
  recovery_threshold: 4,
}

const secondMonitor = {
  id: secondMonitorId,
  name: 'Secondary API',
  url: 'https://api.example.org/status',
  interval: 120,
  status: 'active',
  failure_threshold: 3,
  recovery_threshold: 2,
}

const statistics = {
  total_checks: 3,
  successful_checks: 2,
  failed_checks: 1,
  success_rate_percentage: 66.67,
  average_response_time_ms: 125.5,
}

const emptyStatistics = {
  total_checks: 0,
  successful_checks: 0,
  failed_checks: 0,
  success_rate_percentage: 0.0,
  average_response_time_ms: null,
}

const monitorAnalytics = {
  range: '24h',
  from: '2026-01-01T00:00:00.000Z',
  to: '2026-01-02T00:00:00.000Z',
  bucket_minutes: 5,
  generated_at: '2026-01-02T00:00:00.000Z',
  definitions: {},
  kpis: {
    total_monitors: 1,
    enabled_monitors: 1,
    healthy_monitors: 0,
    degraded_monitors: 1,
    unhealthy_monitors: 0,
    monitors_without_data: 0,
    paused_monitors: 0,
    unknown_health_monitors: 0,
    total_checks: 4,
    successful_checks: 3,
    failed_checks: 1,
    success_rate_percentage: 75,
    failure_rate_percentage: 25,
    uptime_percentage: 50,
    coverage_percentage: 100,
    average_response_time_ms: 125.5,
    p50_response_time_ms: 120,
    p95_response_time_ms: 180,
    last_check_at: '2026-01-02T00:00:00.000Z',
    insufficient_history: false,
  },
  monitor: {
    monitor_id: monitorId,
    name: 'Primary API',
    endpoint: '/health',
    status: 'active',
    health: 'degraded',
    open_incidents: 0,
    total_checks: 4,
    successful_checks: 3,
    failed_checks: 1,
    success_rate_percentage: 75,
    failure_rate_percentage: 25,
    uptime_percentage: 50,
    average_response_time_ms: 125.5,
    p50_response_time_ms: 120,
    p95_response_time_ms: 180,
    min_response_time_ms: 100,
    max_response_time_ms: 180,
    last_check_at: '2026-01-02T00:00:00.000Z',
    last_successful_check_at: '2026-01-02T00:00:00.000Z',
    last_failed_check_at: '2026-01-01T23:55:00.000Z',
    consecutive_successes: 1,
    consecutive_failures: 0,
    failure_threshold: 5,
    recovery_threshold: 4,
    recovery_progress_percentage: 25,
    insufficient_history: false,
    recovery_in_progress: true,
  },
  series: [],
  recent_checks: [],
  recent_activity: [],
}

function makeResult(overrides = {}) {
  return {
    id: 'result-1',
    monitor_id: monitorId,
    status_code: 200,
    response_time_ms: 321,
    is_success: true,
    error_message: null,
    checked_at: '2026-01-01T12:00:00.000Z',
    ...overrides,
  }
}

function resultsResponse(items, overrides = {}) {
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

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })

  return { promise, resolve, reject }
}

function NavigateButton({ to, children }) {
  const navigate = useNavigate()

  return (
    <button type="button" onClick={() => navigate(to)}>
      {children}
    </button>
  )
}

function renderApp(route = `/monitors/${monitorId}`, extra = null) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        {extra}
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('Averisq monitor detail, statistics, and history', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'detail-token')

    listMonitors.mockResolvedValue({
      data: { items: [monitor], total: 1, limit: 10, offset: 0 },
    })
    getMonitor.mockImplementation((id) =>
      Promise.resolve({ data: id === secondMonitorId ? secondMonitor : monitor }),
    )
    getMonitorStatistics.mockResolvedValue({ data: statistics })
    getMonitorResults.mockResolvedValue(resultsResponse([]))
    getMonitorResultDetail.mockResolvedValue({
      data: {
        ...makeResult({ is_success: false, status_code: null }),
        monitor_name: monitor.name,
        monitor_url: monitor.url,
        error_category: 'unknown',
      },
    })
    setMonitorStatus.mockResolvedValue({ data: monitor })
    getMonitorIncidents.mockResolvedValue({ data: { items: [], total: 0, limit: 5, offset: 0 } })
    getMonitorAnalytics.mockResolvedValue({ data: monitorAnalytics })
  })

  it('loads monitor details and displays backend fields including thresholds', async () => {
    renderApp()

    expect(
      await screen.findByRole('heading', { name: 'Primary API' }),
    ).toBeInTheDocument()
    expect(screen.getByText(monitor.url)).toBeInTheDocument()
    expect(screen.getByText('60 seconds')).toBeInTheDocument()
    expect(screen.getByText(monitorId)).toBeInTheDocument()
    expect(screen.getByText('active')).toBeInTheDocument()
    expect(screen.getByText('5 consecutive failures')).toBeInTheDocument()
    expect(screen.getByText('4 consecutive successes')).toBeInTheDocument()
    expect(screen.getByLabelText('Protocol: HTTPS')).toHaveTextContent('HTTPS')
    expect(screen.getByLabelText('Method: GET')).toHaveTextContent('GET')
    expect(getMonitor).toHaveBeenCalledWith(monitorId)
  }, 10000)

  it('loads monitor-scoped analytics with the selected range', async () => {
    renderApp()

    expect(
      await screen.findByRole('heading', { name: 'Monitor health analytics' }),
    ).toBeInTheDocument()
    expect(screen.getByText('Degraded')).toBeInTheDocument()
    expect(getMonitorAnalytics).toHaveBeenCalledWith(monitorId, '24h')
  }, 10000)

  it('navigates back to the dashboard', async () => {
    const user = userEvent.setup()
    renderApp()

    await screen.findByRole('heading', { name: 'Primary API' })
    await user.click(screen.getByRole('link', { name: /back to dashboard/i }))

    expect(
      await screen.findByRole('heading', { name: 'Monitors' }),
    ).toBeInTheDocument()
  })

  it('shows a not-found state for a missing monitor', async () => {
    getMonitor.mockRejectedValue({
      response: { status: 404, data: { detail: 'Monitor not found' } },
    })

    renderApp()

    expect(
      await screen.findByRole('heading', { name: 'Monitor not found' }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: /back to dashboard/i }),
    ).toBeInTheDocument()
  })

  it('shows a not-found state when a history request returns 404', async () => {
    getMonitorResults.mockRejectedValue({
      response: { status: 404, data: { detail: 'Monitor not found' } },
    })

    renderApp()

    expect(
      await screen.findByRole('heading', { name: 'Monitor not found' }),
    ).toBeInTheDocument()
  })

  it('keeps detail routes protected for unauthenticated users', async () => {
    localStorage.clear()

    renderApp()

    expect(
      await screen.findByRole('heading', { name: 'Sign in' }),
    ).toBeInTheDocument()
    expect(getMonitor).not.toHaveBeenCalled()
    expect(getMonitorStatistics).not.toHaveBeenCalled()
    expect(getMonitorResults).not.toHaveBeenCalled()
  })

  it('opens monitor details from the dashboard View Details action', async () => {
    const user = userEvent.setup()
    renderApp('/dashboard')

    await user.click(
      await screen.findByRole('link', { name: 'View details for Primary API' }),
    )

    expect(
      await screen.findByRole('heading', { name: 'Monitor details' }),
    ).toBeInTheDocument()
    expect(getMonitor).toHaveBeenCalledWith(monitorId)
  })

  it('displays statistics values from the backend', async () => {
    renderApp()

    expect(await screen.findByText('66.67%')).toBeInTheDocument()
    expect(screen.getAllByText('125.5 ms').length).toBeGreaterThan(0)
    expect(screen.getByText('Backend-calculated percentage')).toBeInTheDocument()
  })

  it('pauses and resumes monitoring from the detail page', async () => {
    const user = userEvent.setup()
    getMonitor
      .mockResolvedValueOnce({ data: monitor })
      .mockResolvedValueOnce({ data: { ...monitor, status: 'paused' } })
      .mockResolvedValueOnce({ data: { ...monitor, status: 'active' } })
    setMonitorStatus.mockResolvedValue({ data: { ...monitor, status: 'paused' } })

    renderApp()

    await user.click(await screen.findByRole('button', { name: 'Pause monitoring' }))

    await waitFor(() =>
      expect(setMonitorStatus).toHaveBeenCalledWith(monitorId, 'paused'),
    )
    expect(
      await screen.findByRole('button', { name: 'Resume monitoring' }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Resume monitoring' }))

    await waitFor(() =>
      expect(setMonitorStatus).toHaveBeenLastCalledWith(monitorId, 'active'),
    )
    expect(
      await screen.findByRole('button', { name: 'Pause monitoring' }),
    ).toBeInTheDocument()
  }, 10000)

  it('opens persisted check metadata from monitoring history', async () => {
    const user = userEvent.setup()
    getMonitorResults.mockResolvedValue(resultsResponse([makeResult()]))

    renderApp()

    await user.click(await screen.findByRole('button', { name: 'View check details' }))

    expect(
      await screen.findByRole('heading', { name: 'Check details' }),
    ).toBeInTheDocument()
    expect(getMonitorResultDetail).toHaveBeenCalledWith(monitorId, 'result-1')
    expect(await screen.findByText('Unknown failure')).toBeInTheDocument()
    expect(
      screen.getByText(/Response bodies and headers are not persisted/),
    ).toBeInTheDocument()
  }, 10000)

  it('filters monitoring history by outcome', async () => {
    const user = userEvent.setup()

    renderApp()

    await user.selectOptions(await screen.findByLabelText('Outcome'), 'failed')

    await waitFor(() =>
      expect(getMonitorResults).toHaveBeenLastCalledWith(monitorId, {
        limit: 10,
        offset: 0,
        isSuccess: false,
      }),
    )
  }, 10000)

  it('handles zero-result statistics and null average latency', async () => {
    getMonitorStatistics.mockResolvedValue({ data: emptyStatistics })

    renderApp()

    expect(await screen.findByText('0%')).toBeInTheDocument()
    expect(screen.getByText('Unavailable')).toBeInTheDocument()
    expect(screen.getByText('No results yet')).toBeInTheDocument()
  })

  it('shows a statistics loading state', async () => {
    const pending = deferred()
    getMonitorStatistics.mockImplementationOnce(() => pending.promise)

    renderApp()

    expect(screen.getByText('Loading statistics...')).toBeInTheDocument()

    await waitFor(() => expect(pending.resolve).toBeTypeOf('function'))
    await act(async () => {
      pending.resolve({ data: statistics })
    })

    expect(await screen.findByText('66.67%')).toBeInTheDocument()
  })

  it('shows statistics errors and retries', async () => {
    const user = userEvent.setup()
    getMonitorStatistics
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Statistics unavailable' } },
      })
      .mockResolvedValue({ data: statistics })

    renderApp()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Statistics unavailable',
    )

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('66.67%')).toBeInTheDocument()
    expect(getMonitorStatistics).toHaveBeenCalledTimes(2)
  })

  it('renders result timestamps, state, status codes, latency, and errors', async () => {
    const checkedAt = '2026-01-01T12:00:00.000Z'
    getMonitorResults.mockResolvedValue(
      resultsResponse([
        makeResult({ id: 'success-1', checked_at: checkedAt }),
        makeResult({
          id: 'failure-1',
          is_success: false,
          status_code: null,
          response_time_ms: 450,
          error_message: 'Connection failed',
          checked_at: '2026-01-01T12:01:00.000Z',
        }),
      ]),
    )

    renderApp()

    expect(
      await screen.findByText(formatTimestamp(checkedAt)),
    ).toBeInTheDocument()
    expect(screen.getByText('Success')).toBeInTheDocument()
    expect(screen.getAllByText('Failed').length).toBeGreaterThan(0)
    expect(screen.getByLabelText('Successful check')).toBeInTheDocument()
    expect(screen.getByLabelText('Failed check')).toBeInTheDocument()
    expect(screen.getByText('200')).toBeInTheDocument()
    expect(screen.getByText('321 ms')).toBeInTheDocument()
    expect(screen.getByText('Connection failed')).toBeInTheDocument()
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(2)
  })

  it('handles missing and null optional result fields', async () => {
    getMonitorResults.mockResolvedValue(
      resultsResponse([
        makeResult({ status_code: null, error_message: null }),
      ]),
    )

    renderApp()

    expect(await screen.findByText('Success')).toBeInTheDocument()
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(2)
  })

  it('shows an empty history state', async () => {
    renderApp()

    expect(await screen.findByText('No results yet')).toBeInTheDocument()
  })

  it('shows a history loading state', async () => {
    const pending = deferred()
    getMonitorResults.mockImplementationOnce(() => pending.promise)

    renderApp()

    expect(
      screen.getByText('Loading monitoring history...'),
    ).toBeInTheDocument()

    await waitFor(() => expect(pending.resolve).toBeTypeOf('function'))
    await act(async () => {
      pending.resolve(resultsResponse([makeResult()]))
    })

    expect(await screen.findByText('Success')).toBeInTheDocument()
  })

  it('shows history errors and retries', async () => {
    const user = userEvent.setup()
    getMonitorResults
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'History unavailable' } },
      })
      .mockResolvedValue(resultsResponse([makeResult()]))

    renderApp()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'History unavailable',
    )

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('Success')).toBeInTheDocument()
    expect(getMonitorResults).toHaveBeenCalledTimes(2)
  })

  it('disables Previous on the first page and enables Next when more results exist', async () => {
    getMonitorResults.mockResolvedValue(
      resultsResponse([makeResult()], { total: 12 }),
    )

    renderApp()

    await screen.findByText('Success')
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled()
    expect(screen.getByText('Showing 1-10 of 12 results')).toBeInTheDocument()
  })

  it('requests the next offset and disables Next on the last page', async () => {
    const user = userEvent.setup()
    getMonitorResults
      .mockResolvedValueOnce(resultsResponse([makeResult({ id: 'page-1' })], { total: 12 }))
      .mockResolvedValueOnce(
        resultsResponse([makeResult({ id: 'page-2' })], {
          total: 12,
          offset: 10,
        }),
      )

    renderApp()

    await user.click(await screen.findByRole('button', { name: 'Next' }))

    await waitFor(() =>
      expect(getMonitorResults).toHaveBeenLastCalledWith(monitorId, {
        limit: 10,
        offset: 10,
      }),
    )
    expect(screen.getByRole('button', { name: 'Previous' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
  })

  it('requests the previous offset when Previous is clicked', async () => {
    const user = userEvent.setup()
    getMonitorResults
      .mockResolvedValueOnce(resultsResponse([makeResult()], { total: 12 }))
      .mockResolvedValueOnce(
        resultsResponse([makeResult()], { total: 12, offset: 10 }),
      )
      .mockResolvedValueOnce(resultsResponse([makeResult()], { total: 12 }))

    renderApp()

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    await waitFor(() =>
      expect(getMonitorResults).toHaveBeenLastCalledWith(monitorId, {
        limit: 10,
        offset: 10,
      }),
    )

    await user.click(screen.getByRole('button', { name: 'Previous' }))

    await waitFor(() =>
      expect(getMonitorResults).toHaveBeenLastCalledWith(monitorId, {
        limit: 10,
        offset: 0,
      }),
    )
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
  })

  it('ignores rapid repeated Next clicks while a request is in flight', async () => {
    const pending = deferred()
    getMonitorResults.mockResolvedValue(
      resultsResponse([makeResult()], { total: 12 }),
    )

    renderApp()
    const nextButton = await screen.findByRole('button', { name: 'Next' })

    getMonitorResults.mockImplementationOnce(() => pending.promise)

    act(() => {
      nextButton.dispatchEvent(new MouseEvent('click', { bubbles: true }))
      nextButton.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    })

    const nextPageCalls = getMonitorResults.mock.calls.filter(
      ([, options]) => options?.offset === 10,
    )
    expect(nextPageCalls).toHaveLength(1)

    await act(async () => {
      pending.resolve(
        resultsResponse([makeResult({ id: 'page-2' })], {
          total: 12,
          offset: 10,
        }),
      )
    })
  })

  it('resets history pagination when changing monitors', async () => {
    const user = userEvent.setup()
    getMonitorResults.mockImplementation((id, { offset }) =>
      Promise.resolve(
        resultsResponse(
          [makeResult({ id: `${id}-${offset}`, monitor_id: id })],
          { total: id === monitorId ? 12 : 1, offset },
        ),
      ),
    )

    renderApp(
      `/monitors/${monitorId}`,
      <NavigateButton to={`/monitors/${secondMonitorId}`}>
        Switch monitor
      </NavigateButton>,
    )

    await user.click(await screen.findByRole('button', { name: 'Next' }))
    await waitFor(() =>
      expect(getMonitorResults).toHaveBeenLastCalledWith(monitorId, {
        limit: 10,
        offset: 10,
      }),
    )

    await user.click(screen.getByRole('button', { name: 'Switch monitor' }))

    expect(
      await screen.findByRole('heading', { name: 'Secondary API' }),
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(getMonitorResults).toHaveBeenLastCalledWith(secondMonitorId, {
        limit: 10,
        offset: 0,
      }),
    )
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
  })

  it('shows malformed API responses as errors instead of blank panels', async () => {
    getMonitorStatistics.mockResolvedValue({ data: {} })

    renderApp()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Unexpected statistics response.',
    )
    expect(screen.getByRole('heading', { name: 'Primary API' })).toBeInTheDocument()
  })

  it('refreshes incidents and statistics when an incident event arrives', async () => {
    renderApp()

    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))
    await waitFor(() =>
      expect(getMonitorIncidents).toHaveBeenCalledWith(monitorId, {
        limit: 5,
        offset: 0,
      }),
    )

    const incidentCalls = getMonitorIncidents.mock.calls.length
    const statisticsCalls = getMonitorStatistics.mock.calls.length
    const message = JSON.stringify({
      type: 'incident.opened',
      data: {
        event_id: 'incident-event-1',
        occurred_at: '2026-11-25T12:00:00Z',
        schema_version: 1,
        incident_id: 'incident-1',
        monitor_id: monitorId,
        monitor_name: 'Primary API',
        status: 'OPEN',
        opened_at: '2026-11-25T12:00:00Z',
        resolved_at: null,
        failure_reason: 'HTTP 500',
        check_id: 'check-1',
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(
      () =>
        expect(getMonitorIncidents.mock.calls.length).toBe(incidentCalls + 1),
      { timeout: 2000 },
    )
    await waitFor(
      () =>
        expect(getMonitorStatistics.mock.calls.length).toBe(statisticsCalls + 1),
      { timeout: 2000 },
    )
  })
})
