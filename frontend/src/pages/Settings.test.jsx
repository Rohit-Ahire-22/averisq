import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  confirmEmailVerification,
  getEmailPreferences,
  getEmailStatus,
  requestEmailVerification,
  requestEmailChange,
  resendEmailVerification,
  updateEmailPreferences,
} from '../api/account'
import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider } from '../context/AuthContext'
import { NotificationRealtimeProvider } from '../context/NotificationRealtimeContext'
import Settings from './Settings'

vi.mock('../api/account', () => ({
  confirmEmailVerification: vi.fn(),
  getEmailPreferences: vi.fn(),
  getEmailStatus: vi.fn(),
  requestEmailVerification: vi.fn(),
  requestEmailChange: vi.fn(),
  resendEmailVerification: vi.fn(),
  updateEmailPreferences: vi.fn(),
}))

const unverifiedStatus = {
  email: 'user@example.com',
  email_verified: false,
  pending_email: null,
}

const verifiedStatus = {
  email: 'user@example.com',
  email_verified: true,
  pending_email: null,
  email_verified_at: '2026-11-25T10:00:00Z',
}

const enabledPreferences = {
  master_enabled: true,
  incident_opened_enabled: true,
  incident_resolved_enabled: false,
}

function renderPage(initialEntries = ['/settings']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AuthProvider>
        <NotificationRealtimeProvider>
          <Settings />
        </NotificationRealtimeProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
}

describe('Settings page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'token')
    getEmailStatus.mockResolvedValue({ data: verifiedStatus })
    getEmailPreferences.mockResolvedValue({ data: enabledPreferences })
    updateEmailPreferences.mockResolvedValue({ data: enabledPreferences })
    confirmEmailVerification.mockResolvedValue({ data: verifiedStatus })
    requestEmailVerification.mockResolvedValue({ data: { message: 'sent' } })
    resendEmailVerification.mockResolvedValue({ data: { message: 'sent' } })
    requestEmailChange.mockResolvedValue({ data: { message: 'sent' } })
  })

  it('loads and displays account email status and preferences', async () => {
    renderPage()

    expect(await screen.findByText('user@example.com')).toBeInTheDocument()
    expect(screen.getByText('Verified')).toBeInTheDocument()
    expect(screen.getByLabelText('Master email notifications')).toBeChecked()
    expect(screen.getByLabelText('Incident opened emails')).toBeChecked()
    expect(screen.getByLabelText('Incident resolved emails')).not.toBeChecked()
    expect(getEmailStatus).toHaveBeenCalledOnce()
    expect(getEmailPreferences).toHaveBeenCalledOnce()
  })

  it('saves preference changes through the account API', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('user@example.com')

    await user.click(screen.getByLabelText('Incident resolved emails'))
    await user.click(screen.getByRole('button', { name: 'Save preferences' }))

    await waitFor(() => {
      expect(updateEmailPreferences).toHaveBeenCalledWith({
        master_enabled: true,
        incident_opened_enabled: true,
        incident_resolved_enabled: true,
      })
    })
    expect(await screen.findByText('Email preferences saved.')).toBeInTheDocument()
  })

  it('disables incident toggles and sends master false with no contradictory prefs', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('user@example.com')

    await user.click(screen.getByLabelText('Master email notifications'))
    expect(screen.getByLabelText('Incident opened emails')).toBeDisabled()
    expect(screen.getByLabelText('Incident resolved emails')).toBeDisabled()
    expect(screen.getByLabelText('Incident opened emails')).not.toBeChecked()

    await user.click(screen.getByRole('button', { name: 'Save preferences' }))
    await waitFor(() => {
      expect(updateEmailPreferences).toHaveBeenCalledWith({
        master_enabled: false,
        incident_opened_enabled: false,
        incident_resolved_enabled: false,
      })
    })
  })

  it('explains when verification is required and requests a verification email', async () => {
    const user = userEvent.setup()
    getEmailStatus.mockResolvedValue({ data: unverifiedStatus })
    getEmailPreferences.mockResolvedValue({
      data: { master_enabled: false, incident_opened_enabled: false, incident_resolved_enabled: false },
    })
    renderPage()

    expect(await screen.findByText('Not verified')).toBeInTheDocument()
    expect(screen.getByText(/Verify your account email address/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Send verification email' }))
    await waitFor(() => expect(requestEmailVerification).toHaveBeenCalledOnce())
    expect(await screen.findByText(/verification email has been sent/)).toBeInTheDocument()
  })

  it('requests a verification link when changing the email address', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('user@example.com')

    await user.type(screen.getByLabelText('Change email address'), 'new@example.com')
    await user.click(screen.getByRole('button', { name: 'Send verification link' }))

    await waitFor(() => expect(requestEmailChange).toHaveBeenCalledWith('new@example.com'))
    expect(await screen.findByText(/sent to the new address/)).toBeInTheDocument()
  })

  it('confirms a verification token from the URL', async () => {
    renderPage(['/settings?verification_token=verify-me'])

    await waitFor(() => {
      expect(confirmEmailVerification).toHaveBeenCalledWith('verify-me')
    })
    expect(await screen.findByText(/Email address verified/)).toBeInTheDocument()
  })

  it('shows when the account email was verified', async () => {
    renderPage()

    expect(await screen.findByText('Verified on')).toBeInTheDocument()
    expect(screen.getByText(/2026/)).toBeInTheDocument()
  })

  it('describes sign-in options without claiming unsupported connected-account controls', async () => {
    renderPage()

    expect(await screen.findByRole('heading', { name: 'Account access' })).toBeInTheDocument()
    expect(screen.getByText('Google')).toBeInTheDocument()
    expect(screen.getByText('GitHub')).toBeInTheDocument()
    expect(
      screen.getByText(/Connected-account listing, linking, and unlinking/),
    ).toBeInTheDocument()
  })

  it('prevents repeated verification requests after one succeeds', async () => {
    const user = userEvent.setup()
    getEmailStatus.mockResolvedValue({ data: unverifiedStatus })
    getEmailPreferences.mockResolvedValue({
      data: { master_enabled: false, incident_opened_enabled: false, incident_resolved_enabled: false },
    })
    renderPage()

    const sendButton = await screen.findByRole('button', { name: 'Send verification email' })
    await user.click(sendButton)

    await waitFor(() => expect(requestEmailVerification).toHaveBeenCalledOnce())
    await waitFor(() => expect(sendButton).toBeDisabled())
    expect(screen.getByRole('button', { name: 'Resend verification email' })).toBeDisabled()
    expect(screen.getByText(/Allow a short moment/)).toBeInTheDocument()
  })

  it('shows load errors and allows retry', async () => {
    getEmailStatus.mockRejectedValueOnce({ response: { data: { detail: 'Settings unavailable' } } })
    getEmailStatus.mockResolvedValue({ data: verifiedStatus })
    const user = userEvent.setup()
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Settings unavailable')
    expect(screen.queryByLabelText('Master email notifications')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('user@example.com')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(getEmailStatus).toHaveBeenCalledTimes(2)
  })
})
