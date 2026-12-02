import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode } from 'react'
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { getPublicStatusPage } from '../api/statusPages'
import { formatLocalTimestamp } from '../utils/formatters'
import PublicStatusPage from './PublicStatusPage'

vi.mock('../api/statusPages', () => ({
  createStatusPage: vi.fn(),
  deleteStatusPage: vi.fn(),
  getPublicStatusPage: vi.fn(),
  getStatusPage: vi.fn(),
  listStatusPages: vi.fn(),
  publishStatusPage: vi.fn(),
  unpublishStatusPage: vi.fn(),
  updateStatusPage: vi.fn(),
}))

const REFRESH_INTERVAL_MS = 30_000
const RealDateTimeFormat = Intl.DateTimeFormat

const publicPage = {
  name: 'Demo status',
  description: 'Live availability for public services',
  slug: 'demo',
  is_published: true,
  overall_status: 'degraded',
  last_updated_at: '2026-11-27T10:00:00Z',
  generated_at: '2026-11-27T10:01:00Z',
  last_check_at: '2026-11-27T09:59:00Z',
  is_stale: false,
  monitors: [
    {
      name: 'Payments API',
      health: 'degraded',
      last_check_at: '2026-11-27T09:58:00Z',
      last_successful_check_at: '2026-11-27T09:55:00Z',
      uptime_percentage: 99.5,
      insufficient_history: false,
      url: 'https://secret.example.com/health',
      monitor_id: 'monitor-sensitive-1',
      request_headers: { Authorization: 'Bearer secret-token' },
      request_body: 'secret request body',
    },
  ],
  incidents: [
    {
      monitor_name: 'Payments API',
      status: 'OPEN',
      opened_at: '2026-11-27T09:50:00Z',
      resolved_at: null,
      timeline: [
        {
          kind: 'opened',
          title: 'Incident opened',
          occurred_at: '2026-11-27T09:50:00Z',
          body: 'internal diagnostic body',
          email: 'owner@example.com',
        },
      ],
      incident_id: 'incident-sensitive-1',
      failure_reason: 'HTTP 500 diagnostics',
    },
    {
      monitor_name: 'Reports API',
      status: 'RESOLVED',
      opened_at: '2026-11-26T09:00:00Z',
      resolved_at: '2026-11-26T09:12:00Z',
      timeline: [
        {
          kind: 'resolved',
          title: 'Incident resolved',
          occurred_at: '2026-11-26T09:12:00Z',
        },
      ],
    },
  ],
  incident_total: 2,
  incident_limit: 10,
  incident_offset: 0,
}

const emptyPage = {
  name: 'Quiet status',
  description: '',
  slug: 'quiet',
  is_published: true,
  overall_status: 'no_monitors',
  last_updated_at: null,
  generated_at: '2026-11-27T10:01:00Z',
  last_check_at: null,
  is_stale: false,
  monitors: [],
  incidents: [],
  incident_total: 0,
  incident_limit: 10,
  incident_offset: 0,
}

function setDocumentHidden(hidden) {
  Object.defineProperty(document, 'hidden', {
    configurable: true,
    get: () => hidden,
  })
}

async function flushPromises() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
  })
}

async function advanceRefresh() {
  await act(async () => {
    vi.advanceTimersByTime(REFRESH_INTERVAL_MS)
    await Promise.resolve()
    await Promise.resolve()
  })
}

function setVisibility(hidden) {
  setDocumentHidden(hidden)
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

function requestSlug(index = 0) {
  return getPublicStatusPage.mock.calls[index][0]
}

function requestSignal(index = 0) {
  return getPublicStatusPage.mock.calls[index][1]?.signal
}

function stubBrowserTimeZone(timeZone) {
  const formatterCalls = []

  class FixedTimeZoneDateTimeFormat {
    constructor(locales, options = {}) {
      formatterCalls.push({ locales, options })
      this.formatter = new RealDateTimeFormat('en-US', { ...options, timeZone })
    }

    format(value) {
      return this.formatter.format(value)
    }

    resolvedOptions() {
      return this.formatter.resolvedOptions()
    }
  }

  vi.stubGlobal('Intl', { ...Intl, DateTimeFormat: FixedTimeZoneDateTimeFormat })
  return formatterCalls
}

function renderPage(route = '/status/demo', { strict = false } = {}) {
  const tree = (
    <MemoryRouter initialEntries={[route]}>
      <Routes>
        <Route path="/status/:slug" element={<PublicStatusPage />} />
      </Routes>
    </MemoryRouter>
  )

  return render(strict ? <StrictMode>{tree}</StrictMode> : tree)
}

function NavigationPage() {
  const navigate = useNavigate()

  return (
    <>
      <button type="button" onClick={() => navigate('/status/other')}>
        Go to other status page
      </button>
      <Routes>
        <Route path="/status/:slug" element={<PublicStatusPage />} />
      </Routes>
    </>
  )
}

describe('PublicStatusPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    setDocumentHidden(false)
    getPublicStatusPage.mockResolvedValue({ data: publicPage })
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    setDocumentHidden(false)
  })

  it('renders branding, status details, and safe monitor information', async () => {
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
    expect(screen.getByText('Live availability for public services')).toBeInTheDocument()
    expect(screen.getByLabelText('Overall status: Degraded')).toHaveTextContent('Degraded')
    expect(requestSlug()).toBe('demo')
    expect(requestSignal()).toBeInstanceOf(AbortSignal)
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main-content')
    expect(screen.getByText('Averisq')).toBeInTheDocument()
    expect(screen.getAllByText('Payments API').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Degraded').length).toBeGreaterThan(0)
    expect(screen.getByText('99.5%')).toBeInTheDocument()
  })

  it('formats UTC timestamps in browser-local time with a short timezone abbreviation', () => {
    const formatterCalls = stubBrowserTimeZone('America/New_York')

    expect(formatLocalTimestamp('2026-11-28T01:00:00Z')).toBe('Nov 27, 2026, 8:00:00 PM EST')
    expect(formatterCalls[0].locales).toBeUndefined()
    expect(formatterCalls[0].options).not.toHaveProperty('timeZone')
    expect(formatterCalls[0].options.timeZoneName).toBe('short')
  })

  it('falls back to a local formatter without timezone names when unsupported', () => {
    class NoTimeZoneNameDateTimeFormat {
      constructor(locales, options = {}) {
        if (options.timeZoneName) throw new RangeError('Unsupported timeZoneName')
        this.formatter = new RealDateTimeFormat('en-US', {
          ...options,
          timeZone: 'America/New_York',
        })
      }

      format(value) {
        return this.formatter.format(value)
      }
    }
    vi.stubGlobal('Intl', { ...Intl, DateTimeFormat: NoTimeZoneNameDateTimeFormat })

    expect(formatLocalTimestamp('2026-11-28T01:00:00Z')).toBe('Nov 27, 2026, 8:00:00 PM')
  })

  it('returns fallbacks for missing and invalid timestamps without constructing a formatter', () => {
    const formatterCalls = stubBrowserTimeZone('America/New_York')

    expect(formatLocalTimestamp(null, 'Not available')).toBe('Not available')
    expect(formatLocalTimestamp(undefined, 'No date')).toBe('No date')
    expect(formatLocalTimestamp('', 'Not available')).toBe('Not available')
    expect(formatLocalTimestamp('not-a-date', 'Not available')).toBe('Not available')
    expect(formatLocalTimestamp({}, 'Not available')).toBe('Not available')
    expect(formatterCalls).toHaveLength(0)
  })

  it('renders every public status timestamp in browser-local time', async () => {
    stubBrowserTimeZone('America/New_York')
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
    expect(screen.getByText(/Page configuration updated/)).toHaveTextContent(
      'Page configuration updated Nov 27, 2026, 5:00:00 AM EST',
    )
    expect(screen.getByText(/Last monitoring check/)).toHaveTextContent(
      'Last monitoring check Nov 27, 2026, 4:59:00 AM EST',
    )
    expect(screen.getByText(/Monitoring checks/)).toHaveTextContent(
      'Monitoring checks Nov 27, 2026, 4:58:00 AM EST',
    )
    expect(screen.getByText(/Status snapshot generated/)).toHaveTextContent(
      'Status snapshot generated Nov 27, 2026, 5:01:00 AM EST',
    )
    expect(screen.getByText('Nov 27, 2026, 4:58:00 AM EST')).toBeInTheDocument()
    expect(screen.getByText('Nov 27, 2026, 4:55:00 AM EST')).toBeInTheDocument()
    expect(screen.getAllByText('Nov 27, 2026, 4:50:00 AM EST')).toHaveLength(2)
    expect(screen.getByText('Nov 26, 2026, 4:00:00 AM EST')).toBeInTheDocument()
    expect(screen.getAllByText('Nov 26, 2026, 4:12:00 AM EST')).toHaveLength(2)
    expect(screen.queryByText(/UTC/)).not.toBeInTheDocument()
  })

  it('renders invalid public status timestamps as fallbacks', async () => {
    const invalidPage = {
      ...publicPage,
      name: 'Invalid timestamps',
      slug: 'invalid',
      last_updated_at: 'not-a-date',
      generated_at: 'not-a-date',
      last_check_at: 'not-a-date',
      is_stale: false,
      monitors: [
        {
          ...publicPage.monitors[0],
          last_check_at: 'not-a-date',
          last_successful_check_at: 'not-a-date',
        },
      ],
      incidents: [
        {
          ...publicPage.incidents[0],
          opened_at: 'not-a-date',
          resolved_at: 'not-a-date',
          timeline: [{ ...publicPage.incidents[0].timeline[0], occurred_at: 'not-a-date' }],
        },
      ],
    }
    getPublicStatusPage.mockResolvedValue({ data: invalidPage })
    renderPage('/status/invalid')

    expect(await screen.findByRole('heading', { name: 'Invalid timestamps' })).toBeInTheDocument()
    expect(screen.getAllByText('Not available').length).toBeGreaterThan(0)
    expect(screen.getByText(/Monitoring checks/)).toHaveTextContent('No check history yet')
    expect(screen.queryByText(/2026/)).not.toBeInTheDocument()
  })

  it('renders incident status, timestamps, affected monitors, and timeline titles only', async () => {
    renderPage()

    expect(await screen.findByText('Incident opened')).toBeInTheDocument()
    expect(screen.getByText('Incident resolved')).toBeInTheDocument()
    expect(screen.getAllByText('Open').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Resolved').length).toBeGreaterThan(0)
    expect(screen.getByText('Reports API')).toBeInTheDocument()
    expect(screen.getAllByText(/2026/).length).toBeGreaterThan(0)
    expect(screen.getByText('Still open')).toBeInTheDocument()
  })

  it('shows empty states when no monitors or incidents are selected', async () => {
    getPublicStatusPage.mockResolvedValue({ data: emptyPage })
    renderPage('/status/quiet')

    expect(await screen.findByRole('heading', { name: 'No monitors selected' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'No incidents' })).toBeInTheDocument()
    expect(screen.getByLabelText('Overall status: No monitors')).toBeInTheDocument()
    expect(screen.queryByText(/Uptime/)).not.toBeInTheDocument()
  })

  it('does not render monitor URLs, identifiers, headers, bodies, emails, or diagnostics', async () => {
    renderPage()

    await screen.findByRole('heading', { name: 'Demo status' })
    const text = document.body.textContent

    for (const secret of [
      'https://secret.example.com/health',
      'monitor-sensitive-1',
      'secret-token',
      'secret request body',
      'incident-sensitive-1',
      'owner@example.com',
      'internal diagnostic body',
      'HTTP 500 diagnostics',
    ]) {
      expect(text).not.toContain(secret)
    }
  })

  it('shows a loading panel while the public page is requested', async () => {
    let resolveRequest
    getPublicStatusPage.mockImplementation(
      () => new Promise((resolve) => { resolveRequest = resolve }),
    )
    renderPage()

    expect(await screen.findByRole('status')).toHaveTextContent('Loading status page...')
    await act(async () => {
      resolveRequest({ data: publicPage })
    })
    expect(await screen.findByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
  })

  it('shows an API error with retry and recovers', async () => {
    const user = userEvent.setup()
    getPublicStatusPage
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Status service unavailable' } },
      })
      .mockResolvedValue({ data: publicPage })
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Status service unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(2)
  })

  it('shows a calm unavailable message for a missing status page', async () => {
    getPublicStatusPage.mockRejectedValue({
      response: { status: 404, data: { detail: 'Status page not found' } },
    })
    renderPage('/status/missing')

    expect(
      await screen.findByRole('heading', { name: 'This status page is unavailable.' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    await waitFor(() => expect(requestSlug()).toBe('missing'))
  })

  it('sends the current ETag and keeps content on a 304 response', async () => {
    vi.useFakeTimers()
    getPublicStatusPage
      .mockResolvedValueOnce({ data: publicPage, headers: { etag: '"v1"' } })
      .mockRejectedValueOnce({ response: { status: 304, headers: {} } })
      .mockResolvedValueOnce({
        data: { ...publicPage, name: 'Fresh status' },
        headers: { etag: '"v2"' },
      })

    renderPage()
    await flushPromises()
    expect(screen.getByRole('heading', { name: 'Demo status' })).toBeInTheDocument()

    await advanceRefresh()
    expect(screen.getByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
    expect(screen.queryByText(/Information may be outdated/i)).not.toBeInTheDocument()
    expect(getPublicStatusPage.mock.calls[1][1].etag).toBe('"v1"')

    await advanceRefresh()
    expect(screen.getByRole('heading', { name: 'Fresh status' })).toBeInTheDocument()
  })

  it('refreshes every 30 seconds while the document is visible', async () => {
    vi.useFakeTimers()
    renderPage()
    await flushPromises()

    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)
    await advanceRefresh()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(2)
    await advanceRefresh()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(3)
  })

  it('does not poll while hidden and resumes after the document becomes visible', async () => {
    vi.useFakeTimers()
    renderPage()
    await flushPromises()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)

    setVisibility(true)
    await advanceRefresh()
    await advanceRefresh()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)

    setVisibility(false)
    await flushPromises()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(2)

    await advanceRefresh()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(3)
  })

  it('clears the polling timer when the component unmounts', async () => {
    vi.useFakeTimers()
    const setIntervalSpy = vi.spyOn(window, 'setInterval')
    const clearIntervalSpy = vi.spyOn(window, 'clearInterval')
    const { unmount } = renderPage()
    await flushPromises()

    expect(setIntervalSpy).toHaveBeenCalledWith(expect.any(Function), REFRESH_INTERVAL_MS)
    unmount()
    expect(clearIntervalSpy).toHaveBeenCalled()
    await advanceRefresh()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)
  })

  it('does not start overlapping requests from scheduled refreshes', async () => {
    vi.useFakeTimers()
    getPublicStatusPage.mockReturnValue(new Promise(() => {}))
    renderPage()
    await flushPromises()

    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)
    await advanceRefresh()
    await advanceRefresh()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)
    expect(requestSignal().aborted).toBe(false)
  })

  it('cancels an outstanding request and ignores its stale response when the slug changes', async () => {
    vi.useFakeTimers()
    const clearIntervalSpy = vi.spyOn(window, 'clearInterval')
    let resolveDemoRequest

    getPublicStatusPage.mockImplementation((slug) => {
      if (slug === 'demo') {
        return new Promise((resolve) => { resolveDemoRequest = resolve })
      }
      return Promise.resolve({ data: { ...publicPage, name: 'Other status', slug: 'other' } })
    })

    render(
      <MemoryRouter initialEntries={['/status/demo']}>
        <NavigationPage />
      </MemoryRouter>,
    )
    await flushPromises()

    const demoSignal = requestSignal()
    fireEvent.click(screen.getByRole('button', { name: /go to other status page/i }))
    await flushPromises()

    expect(demoSignal.aborted).toBe(true)
    expect(clearIntervalSpy).toHaveBeenCalled()
    expect(requestSlug(1)).toBe('other')
    expect(screen.getByRole('heading', { name: 'Other status' })).toBeInTheDocument()

    await act(async () => {
      resolveDemoRequest({ data: { ...publicPage, name: 'Stale status' } })
    })
    expect(screen.queryByText('Stale status')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Other status' })).toBeInTheDocument()
  })

  it('retains loaded data on background failure and clears the stale warning after recovery', async () => {
    vi.useFakeTimers()
    getPublicStatusPage
      .mockResolvedValueOnce({ data: publicPage })
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Refresh unavailable' } },
      })
      .mockResolvedValue({ data: { ...publicPage, name: 'Fresh status' } })

    renderPage()
    await flushPromises()
    expect(screen.getByRole('heading', { name: 'Demo status' })).toBeInTheDocument()

    await advanceRefresh()
    expect(screen.getByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
    expect(screen.getByText(/Information may be outdated/i)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    await advanceRefresh()
    expect(screen.getByRole('heading', { name: 'Fresh status' })).toBeInTheDocument()
    expect(screen.queryByText(/Information may be outdated/i)).not.toBeInTheDocument()
  })

  it('shows a freshness warning when monitoring checks are reported stale and clears it after recovery', async () => {
    vi.useFakeTimers()
    getPublicStatusPage
      .mockResolvedValueOnce({
        data: { ...publicPage, name: 'Stale status', is_stale: true },
        headers: { etag: '"stale"' },
      })
      .mockResolvedValueOnce({
        data: { ...publicPage, name: 'Fresh status', is_stale: false },
        headers: { etag: '"fresh"' },
      })

    renderPage()
    await flushPromises()
    expect(screen.getByRole('heading', { name: 'Stale status' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(
      'Monitoring data may be out of date; checks are running behind schedule.',
    )

    await advanceRefresh()
    expect(screen.getByRole('heading', { name: 'Fresh status' })).toBeInTheDocument()
    expect(
      screen.queryByText(/Monitoring data may be out of date/i),
    ).not.toBeInTheDocument()
  })

  it('performs one refresh when a visibility change and the polling timer fire together', async () => {
    vi.useFakeTimers()
    renderPage()
    await flushPromises()
    expect(getPublicStatusPage).toHaveBeenCalledTimes(1)

    await act(async () => {
      setDocumentHidden(false)
      document.dispatchEvent(new Event('visibilitychange'))
      vi.advanceTimersByTime(REFRESH_INTERVAL_MS)
      await Promise.resolve()
      await Promise.resolve()
    })

    expect(getPublicStatusPage).toHaveBeenCalledTimes(2)
    expect(requestSignal(1).aborted).toBe(false)
  })

  it('keeps backend stale messaging when a background refresh also fails', async () => {
    vi.useFakeTimers()
    getPublicStatusPage
      .mockResolvedValueOnce({
        data: { ...publicPage, is_stale: true },
        headers: { etag: '"stale"' },
      })
      .mockRejectedValueOnce({
        response: { status: 500, data: { detail: 'Refresh unavailable' } },
      })

    renderPage()
    await flushPromises()
    expect(screen.getByRole('status')).toHaveTextContent(
      'Monitoring data may be out of date; checks are running behind schedule.',
    )

    await advanceRefresh()
    expect(screen.getByRole('status')).toHaveTextContent(
      'Monitoring data may be out of date; checks are running behind schedule.',
    )
    expect(
      screen.queryByText(/Information may be outdated/i),
    ).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
  })

  it('ignores unrelated clearInterval calls when accounting for polling timers', async () => {
    vi.useFakeTimers()
    const realSetInterval = window.setInterval.bind(window)
    const realClearInterval = window.clearInterval.bind(window)
    const pollingHandles = []

    vi.spyOn(window, 'setInterval').mockImplementation((callback, delay) => {
      const handle = realSetInterval(callback, delay)
      if (delay === REFRESH_INTERVAL_MS) pollingHandles.push(handle)
      return handle
    })
    const clearIntervalSpy = vi
      .spyOn(window, 'clearInterval')
      .mockImplementation((handle) => realClearInterval(handle))

    renderPage('/status/demo', { strict: true })
    await flushPromises()

    window.clearInterval(987654)

    const pollingClears = clearIntervalSpy.mock.calls.filter(([handle]) =>
      pollingHandles.includes(handle),
    )
    const activePollingHandles = pollingHandles.filter(
      (handle) => !pollingClears.some(([cleared]) => cleared === handle),
    )

    expect(pollingHandles.length).toBeGreaterThan(0)
    expect(activePollingHandles).toHaveLength(1)
    expect(clearIntervalSpy).toHaveBeenCalledWith(987654)
  })

  it('labels configuration and monitoring timestamps separately and handles missing check history', async () => {
    const noHistoryPage = {
      ...publicPage,
      name: 'No history',
      slug: 'nohistory',
      last_check_at: null,
      monitoredCount: 1,
      monitors: [
        {
          name: 'Quiet API',
          health: 'no_data',
          last_check_at: null,
          last_successful_check_at: null,
          uptime_percentage: null,
          insufficient_history: true,
        },
      ],
      incidents: [],
      incident_total: 0,
    }
    getPublicStatusPage.mockResolvedValue({ data: noHistoryPage })
    renderPage('/status/nohistory')

    expect(await screen.findByRole('heading', { name: 'No history' })).toBeInTheDocument()
    expect(screen.queryByText(/^Last updated/)).not.toBeInTheDocument()
    expect(screen.getByText(/Page configuration updated/)).toHaveTextContent('2026')
    expect(screen.getByText(/Last monitoring check/)).toHaveTextContent('No check history yet')
    expect(screen.getByText(/Monitoring checks/)).toHaveTextContent('No check history yet')
    expect(screen.getByText(/Status snapshot generated/)).toHaveTextContent('2026')
    expect(screen.getAllByText('No check history yet').length).toBeGreaterThan(0)
    expect(screen.getByText('No successful check yet')).toBeInTheDocument()
  })

  it('summarizes multiple monitors with different check times without inventing a check time', async () => {
    const mixedPage = {
      ...publicPage,
      monitors: [
        { ...publicPage.monitors[0], name: 'Early API', last_check_at: '2026-11-27T09:00:00Z' },
        { ...publicPage.monitors[0], name: 'Later API', last_check_at: '2026-11-27T09:58:00Z' },
        {
          ...publicPage.monitors[0],
          name: 'Quiet API',
          last_check_at: null,
          last_successful_check_at: null,
          insufficient_history: true,
        },
      ],
    }
    getPublicStatusPage.mockResolvedValue({ data: mixedPage })
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Demo status' })).toBeInTheDocument()
    expect(screen.getByText(/Monitoring checks/)).toHaveTextContent(/Newest .* oldest/)
    expect(screen.getAllByText('No check history yet').length).toBeGreaterThan(0)
  })

  it('does not leak polling timers or un-aborted requests under StrictMode', async () => {
    vi.useFakeTimers()
    const setIntervalSpy = vi.spyOn(window, 'setInterval')
    const clearIntervalSpy = vi.spyOn(window, 'clearInterval')
    renderPage('/status/demo', { strict: true })
    await flushPromises()

    const intervalStarts = setIntervalSpy.mock.calls.filter(([, delay]) => delay === REFRESH_INTERVAL_MS)
    expect(intervalStarts.length - clearIntervalSpy.mock.calls.length).toBe(1)

    const signals = getPublicStatusPage.mock.calls
      .map(([, options]) => options?.signal)
      .filter(Boolean)
    expect(signals.length).toBeGreaterThan(0)
    expect(signals.slice(0, -1).every((signal) => signal.aborted)).toBe(true)
  })
})
