import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { getIncident, getIncidentTimeline } from '../api/incidents'
import { getMonitor } from '../api/monitors'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import IncidentDetail from './IncidentDetail'

vi.mock('../api/incidents', () => ({
  getIncident: vi.fn(),
  getIncidentTimeline: vi.fn(),
}))
vi.mock('../api/monitors', () => ({ getMonitor: vi.fn() }))

const incident = {
  id: 'inc-1',
  monitor_id: 'mon-1',
  status: 'OPEN',
  opened_at: '2026-11-24T10:00:00Z',
  resolved_at: null,
  failure_reason: 'Connection timeout',
}

function timelineResponse(events = []) {
  return {
    data: {
      incident_id: 'inc-1',
      events,
      result_count: events.filter((event) => event.result_id).length,
      truncated: false,
    },
  }
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/incidents/inc-1']}>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <Routes>
            <Route path="/incidents/:incidentId" element={<IncidentDetail />} />
          </Routes>
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('IncidentDetail page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    getIncident.mockResolvedValue({ data: incident })
    getMonitor.mockResolvedValue({ data: { id: 'mon-1', name: 'Primary API' } })
    getIncidentTimeline.mockResolvedValue(timelineResponse([]))
  })

  it('renders incident details', async () => {
    renderPage()
    expect(await screen.findByRole('heading', { name: 'Incident details' })).toBeInTheDocument()
    expect(screen.getByLabelText('Incident status: Open')).toBeInTheDocument()
    expect(screen.getByText('Connection timeout')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Primary API' })).toHaveAttribute('href', '/monitors/mon-1')
    expect(getIncident).toHaveBeenCalledWith('inc-1')
  })

  it('renders 404 state for missing incident', async () => {
    getIncident.mockRejectedValue({ response: { status: 404, data: { detail: 'Incident not found' } } })
    renderPage()
    expect(await screen.findByRole('heading', { name: 'Incident not found' })).toBeInTheDocument()
  })

  it('shows error and retries', async () => {
    getIncident.mockRejectedValueOnce({ response: { status: 500, data: { detail: 'Boom' } } }).mockResolvedValueOnce({ data: incident })
    const user = userEvent.setup()
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Boom')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Connection timeout')).toBeInTheDocument()
  })

  it('renders resolved timeline state', async () => {
    getIncident.mockResolvedValue({ data: { ...incident, status: 'RESOLVED', resolved_at: '2026-11-24T11:00:00Z' } })
    getIncidentTimeline.mockResolvedValue(timelineResponse([
      {
        kind: 'incident_resolved',
        source: 'persisted',
        occurred_at: '2026-11-24T11:00:00Z',
        title: 'Incident resolved',
        description: 'Backend lifecycle record',
      },
    ]))
    renderPage()
    expect(await screen.findByText('Incident resolved')).toBeInTheDocument()
    expect(getIncidentTimeline).toHaveBeenCalledWith('inc-1')
  })

  it('shows derived check context in the investigation timeline', async () => {
    getIncidentTimeline.mockResolvedValue(timelineResponse([
      {
        kind: 'failed_check',
        source: 'derived',
        occurred_at: '2026-11-24T10:00:00Z',
        title: 'Failed check',
        description: 'HTTP 500',
        status_code: 500,
        result_id: 'check-1',
      },
    ]))
    renderPage()
    expect(await screen.findByText('Failed check')).toBeInTheDocument()
    expect(screen.getByText('Derived from persisted checks')).toBeInTheDocument()
    expect(screen.getByText('Status 500')).toBeInTheDocument()
  })

  it('refreshes the timeline when a related monitor check arrives', async () => {
    renderPage()
    await screen.findByRole('heading', { name: 'Incident details' })
    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))

    const initialCalls = getIncidentTimeline.mock.calls.length
    const message = JSON.stringify({
      type: 'monitor.check.created',
      data: {
        event_id: 'check-event-1',
        monitor_id: 'mon-1',
        monitor_name: 'Primary API',
        checked_at: '2026-11-25T12:00:00Z',
        is_success: false,
        status_code: 500,
        response_time_ms: 120,
        error_message: 'HTTP 500',
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(
      () => expect(getIncidentTimeline.mock.calls.length).toBe(initialCalls + 1),
      { timeout: 2000 },
    )
  }, 10000)

  it('reloads the incident when its lifecycle event arrives', async () => {
    renderPage()
    await screen.findByRole('heading', { name: 'Incident details' })
    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))

    const initialCalls = getIncident.mock.calls.length
    const message = JSON.stringify({
      type: 'incident.resolved',
      data: {
        event_id: 'incident-event-1',
        occurred_at: '2026-11-25T12:00:00Z',
        schema_version: 1,
        incident_id: 'inc-1',
        monitor_id: 'mon-1',
        monitor_name: 'Primary API',
        status: 'RESOLVED',
        opened_at: '2026-11-24T10:00:00Z',
        resolved_at: '2026-11-25T12:00:00Z',
        failure_reason: 'Connection timeout',
        check_id: 'check-1',
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(
      () => expect(getIncident.mock.calls.length).toBe(initialCalls + 1),
      { timeout: 2000 },
    )
  })

})
