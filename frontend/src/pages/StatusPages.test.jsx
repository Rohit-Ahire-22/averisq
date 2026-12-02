import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { listMonitors } from '../api/monitors'
import { getUnreadCount } from '../api/notifications'
import {
  createStatusPage,
  getPublicStatusPage,
  listStatusPages,
  publishStatusPage,
  unpublishStatusPage,
  updateStatusPage,
} from '../api/statusPages'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import StatusPages from './StatusPages'

vi.mock('../api/monitors', () => ({
  createMonitor: vi.fn(),
  deleteMonitor: vi.fn(),
  getMonitor: vi.fn(),
  listMonitors: vi.fn(),
  updateMonitor: vi.fn(),
}))

vi.mock('../api/notifications', () => ({
  getUnreadCount: vi.fn(),
}))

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

const monitorItems = [
  {
    id: 'monitor-1',
    name: 'Payments API',
    url: 'https://secret.example.com/health',
    request_headers: { Authorization: 'Bearer secret-token' },
  },
  {
    id: 'monitor-2',
    name: 'Reports API',
    url: 'https://secret.example.com/reports',
  },
]

const draftPage = {
  id: 'page-1',
  name: 'Draft status',
  description: 'Internal draft status page',
  slug: 'draft-status',
  is_published: false,
  public_path: '/status/draft-status',
  selected_monitors: [
    {
      monitor_id: 'monitor-1',
      name: 'Payments API',
      health: 'healthy',
      last_check_at: null,
      uptime_percentage: null,
    },
  ],
  created_at: '2026-11-26T10:00:00Z',
  updated_at: '2026-11-27T10:00:00Z',
}

const publishedPage = {
  ...draftPage,
  id: 'page-2',
  name: 'Public status',
  description: 'Public availability page',
  slug: 'public-status',
  is_published: true,
  public_path: '/status/public-status',
}

function pagesResponse(items = [draftPage]) {
  return { data: { items, total: items.length, limit: 100, offset: 0 } }
}

function monitorsResponse() {
  return { data: { items: monitorItems, total: monitorItems.length, limit: 100, offset: 0 } }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <StatusPages />
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('StatusPages', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    getUnreadCount.mockResolvedValue({ data: { unread_count: 0 } })
    listStatusPages.mockResolvedValue(pagesResponse())
    listMonitors.mockResolvedValue(monitorsResponse())
    createStatusPage.mockResolvedValue({ data: draftPage })
    updateStatusPage.mockResolvedValue({ data: draftPage })
    publishStatusPage.mockResolvedValue({ data: {} })
    unpublishStatusPage.mockResolvedValue({ data: {} })
    Object.defineProperty(navigator, 'clipboard', {
      value: undefined,
      configurable: true,
    })
  })

  afterEach(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: undefined,
      configurable: true,
    })
  })

  it('loads status pages and selectable monitors without showing monitor URLs', async () => {
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Status pages' })).toBeInTheDocument()
    expect(await screen.findByText('Draft status')).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Payments API' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Reports API' })).toBeInTheDocument()
    expect(listStatusPages).toHaveBeenCalledWith({ limit: 100, offset: 0 })
    expect(listMonitors).toHaveBeenCalledWith({ limit: 100 })
    expect(document.body.textContent).not.toContain('https://secret.example.com/health')
    expect(document.body.textContent).not.toContain('Bearer secret-token')
  })

  it('shows an empty state when no status pages exist', async () => {
    listStatusPages.mockResolvedValue(pagesResponse([]))
    renderPage()

    expect(await screen.findByRole('heading', { name: 'No status pages yet' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Create status page' })).toBeInTheDocument()
  })

  it('creates a status page from the form values', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('Draft status')

    await user.type(screen.getByLabelText('Name'), 'Payments status')
    await user.type(screen.getByLabelText('Description'), 'Payment services')
    await user.type(screen.getByLabelText('Slug'), 'payments-status')
    await user.click(screen.getByRole('checkbox', { name: 'Payments API' }))
    await user.click(screen.getByRole('checkbox', { name: 'Publish this status page' }))
    await user.click(screen.getByRole('button', { name: 'Create status page' }))

    await waitFor(() => {
      expect(createStatusPage).toHaveBeenCalledWith({
        name: 'Payments status',
        description: 'Payment services',
        slug: 'payments-status',
        is_published: true,
        monitor_ids: ['monitor-1'],
      })
    })
    expect(await screen.findByText('Status page created.')).toBeInTheDocument()
    expect(updateStatusPage).not.toHaveBeenCalled()
  })

  it('loads a page into the form for editing and saves changes with PATCH', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('Draft status')

    await user.click(screen.getByRole('button', { name: 'Edit' }))

    expect(screen.getByLabelText('Name')).toHaveValue('Draft status')
    expect(screen.getByLabelText('Description')).toHaveValue('Internal draft status page')
    expect(screen.getByLabelText('Slug')).toHaveValue('draft-status')
    expect(screen.getByRole('checkbox', { name: 'Payments API' })).toBeChecked()
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeInTheDocument()

    await user.clear(screen.getByLabelText('Name'))
    await user.type(screen.getByLabelText('Name'), 'Renamed status')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() => {
      expect(updateStatusPage).toHaveBeenCalledWith('page-1', {
        name: 'Renamed status',
        description: 'Internal draft status page',
        slug: 'draft-status',
        is_published: false,
        monitor_ids: ['monitor-1'],
      })
    })
    expect(await screen.findByText('Status page updated.')).toBeInTheDocument()
    expect(createStatusPage).not.toHaveBeenCalled()
  })

  it('selects and deselects monitors in the draft', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('Draft status')

    const payments = screen.getByRole('checkbox', { name: 'Payments API' })
    const reports = screen.getByRole('checkbox', { name: 'Reports API' })
    expect(payments).not.toBeChecked()
    expect(reports).not.toBeChecked()

    await user.click(payments)
    await user.click(reports)
    expect(payments).toBeChecked()
    expect(reports).toBeChecked()

    await user.click(payments)
    expect(payments).not.toBeChecked()
    expect(reports).toBeChecked()
  })

  it('publishes and unpublishes a status page and refreshes the list', async () => {
    const user = userEvent.setup()
    listStatusPages
      .mockResolvedValueOnce(pagesResponse([publishedPage]))
      .mockResolvedValue(pagesResponse())
    renderPage()
    await screen.findByText('Public status')

    await user.click(screen.getByRole('button', { name: 'Unpublish' }))
    await waitFor(() => expect(unpublishStatusPage).toHaveBeenCalledWith('page-2'))
    expect(await screen.findByText('Status page unpublished.')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Publish' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Publish' }))
    await waitFor(() => expect(publishStatusPage).toHaveBeenCalledWith('page-1'))
    expect(await screen.findByText('Status page published.')).toBeInTheDocument()
  })

  it('copies the public URL built from the origin and public path', async () => {
    const user = userEvent.setup()
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    renderPage()
    await screen.findByText('Draft status')

    await user.click(screen.getByRole('button', { name: 'Copy public URL' }))

    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/status/draft-status`)
    })
    expect(await screen.findByText('Public URL copied.')).toBeInTheDocument()
  })

  it('reports a missing clipboard without breaking the page', async () => {
    const user = userEvent.setup()
    Object.defineProperty(window.navigator, 'clipboard', {
      value: undefined,
      configurable: true,
    })
    expect(navigator.clipboard).toBeUndefined()
    renderPage()
    await screen.findByText('Draft status')

    await user.click(screen.getByRole('button', { name: 'Copy public URL' }))

    expect(await screen.findByText('Clipboard is not available in this browser.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Status pages' })).toBeInTheDocument()
  })

  it('previews the local draft without calling the public status page API', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('Draft status')

    await user.type(screen.getByLabelText('Name'), 'New public status')
    await user.type(screen.getByLabelText('Description'), 'Preview description')
    await user.type(screen.getByLabelText('Slug'), 'new-public-status')
    await user.click(screen.getByRole('checkbox', { name: 'Reports API' }))
    await user.click(screen.getByRole('checkbox', { name: 'Publish this status page' }))
    await user.click(screen.getByRole('button', { name: 'Preview' }))

    const previewHeading = screen.getByRole('heading', { name: 'New public status' })
    const preview = previewHeading.closest('section')
    expect(within(preview).getByText('Preview description')).toBeInTheDocument()
    expect(within(preview).getByText('Published')).toBeInTheDocument()
    expect(within(preview).getByText('/status/new-public-status')).toBeInTheDocument()
    expect(within(preview).getByText('Reports API')).toBeInTheDocument()
    expect(getPublicStatusPage).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Hide preview' }))
    expect(
      screen.queryByRole('heading', { name: 'New public status' }),
    ).not.toBeInTheDocument()
  })

  it('shows client-side validation errors before calling the API', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('Draft status')

    await user.click(screen.getByRole('button', { name: 'Create status page' }))

    expect(await screen.findByText('Name must be between 3 and 120 characters.')).toBeInTheDocument()
    expect(screen.getByText('Slug must be between 3 and 63 characters.')).toBeInTheDocument()
    expect(createStatusPage).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText('Name'), 'Valid name')
    await user.type(screen.getByLabelText('Slug'), 'Invalid_Slug')
    await user.click(screen.getByRole('button', { name: 'Create status page' }))

    expect(
      await screen.findByText('Slug must use lowercase letters, numbers, and single hyphens.'),
    ).toBeInTheDocument()
    expect(createStatusPage).not.toHaveBeenCalled()
  })

  it('shows load errors with retry and recovers', async () => {
    const user = userEvent.setup()
    listStatusPages
      .mockRejectedValueOnce({ response: { data: { detail: 'Status pages unavailable' } } })
      .mockResolvedValue(pagesResponse())
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Status pages unavailable')
    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('Draft status')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(listStatusPages).toHaveBeenCalledTimes(2)
  })

  it('maps API field errors and keeps the form usable after a failed save', async () => {
    const user = userEvent.setup()
    createStatusPage.mockRejectedValueOnce({
      response: {
        data: {
          detail: [{ loc: ['body', 'slug'], msg: 'Slug already in use' }],
        },
      },
    })
    renderPage()
    await screen.findByText('Draft status')

    await user.type(screen.getByLabelText('Name'), 'Payments status')
    await user.type(screen.getByLabelText('Slug'), 'payments-status')
    await user.click(screen.getByRole('button', { name: 'Create status page' }))

    expect(await screen.findByText('Slug already in use')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create status page' })).toBeEnabled()
  })

  it('shows a loading state while pages and monitors are requested', async () => {
    let resolvePages
    listStatusPages.mockImplementation(
      () => new Promise((resolve) => { resolvePages = resolve }),
    )
    renderPage()

    expect(await screen.findByRole('status')).toHaveTextContent('Loading status pages...')
    resolvePages(pagesResponse())
    expect(await screen.findByText('Draft status')).toBeInTheDocument()
  })
})
