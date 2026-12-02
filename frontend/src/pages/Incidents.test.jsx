import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { listIncidents } from '../api/incidents'
import { listMonitors } from '../api/monitors'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import Incidents from './Incidents'

vi.mock('../api/incidents', () => ({
  listIncidents: vi.fn(),
}))
vi.mock('../api/monitors', () => ({ listMonitors: vi.fn() }))

const incident = {
  id: 'inc-1',
  monitor_id: 'mon-1',
  status: 'OPEN',
  opened_at: '2026-11-24T10:00:00Z',
  resolved_at: null,
  failure_reason: 'Timeout',
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/incidents']}>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <Incidents />
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('Incidents page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    listIncidents.mockResolvedValue({ data: { items: [incident], total: 1, limit: 10, offset: 0 } })
    listMonitors.mockResolvedValue({ data: { items: [{ id: 'mon-1', name: 'Primary API' }] } })
  })

  it('loads and displays incidents', async () => {
    renderPage()
    expect(await screen.findByRole('heading', { name: 'Incidents' })).toBeInTheDocument()
    expect(screen.getByLabelText('Incident status: Open')).toBeInTheDocument()
    expect(screen.getByText('Timeout')).toBeInTheDocument()
    expect(listIncidents).toHaveBeenCalledWith({ limit: 10, offset: 0, status: undefined })
  })

  it('shows loading state', async () => {
    let resolve
    listIncidents.mockImplementationOnce(() => new Promise((r) => { resolve = r }))
    renderPage()
    expect(screen.getByRole('status')).toHaveTextContent('Loading incidents...')
    await act(async () => { resolve({ data: { items: [], total: 0, limit: 10, offset: 0 } }) })
  })

  it('shows empty state', async () => {
    listIncidents.mockResolvedValue({ data: { items: [], total: 0, limit: 10, offset: 0 } })
    renderPage()
    expect(await screen.findByText('No incidents found')).toBeInTheDocument()
  })

  it('shows error and retries', async () => {
    listIncidents.mockRejectedValueOnce({ response: { status: 500, data: { detail: 'Backend unavailable' } } })
      .mockResolvedValueOnce({ data: { items: [incident], total: 1, limit: 10, offset: 0 } })
    const user = userEvent.setup()
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Timeout')).toBeInTheDocument()
  })

  it('applies status filter', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('Timeout')
    await user.selectOptions(screen.getByRole('combobox'), 'OPEN')
    await waitFor(() => expect(listIncidents).toHaveBeenLastCalledWith({ limit: 10, offset: 0, status: 'OPEN' }))
  })

  it('refreshes the incident list when an incident event arrives', async () => {
    renderPage()
    await screen.findByText('Timeout')
    await waitFor(() => expect(WebSocket.instances).toHaveLength(1))

    const initialCalls = listIncidents.mock.calls.length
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
        failure_reason: 'Timeout',
        check_id: 'check-1',
      },
    })

    await act(async () => {
      WebSocket.instances[0].emit('message', { data: message })
    })

    await waitFor(
      () => expect(listIncidents.mock.calls.length).toBe(initialCalls + 1),
      { timeout: 2000 },
    )
  })

})
