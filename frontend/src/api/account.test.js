import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  confirmEmailVerification,
  getEmailPreferences,
  getEmailStatus,
  requestEmailChange,
  requestEmailVerification,
  resendEmailVerification,
  updateEmailPreferences,
} from './account'
import { api } from './axios'

vi.mock('./axios', () => {
  const api = {
    get: vi.fn(),
    patch: vi.fn(),
    post: vi.fn(),
  }
  return { api, default: api }
})

describe('account api', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('reads email status and preferences from v1 account paths', async () => {
    api.get.mockResolvedValue({ data: {} })

    await getEmailStatus()
    await getEmailPreferences()

    expect(api.get).toHaveBeenNthCalledWith(1, '/v1/account/email')
    expect(api.get).toHaveBeenNthCalledWith(2, '/v1/account/email/preferences')
  })

  it('updates email preferences with the supplied payload', async () => {
    const preferences = {
      master_enabled: true,
      incident_opened_enabled: true,
      incident_resolved_enabled: false,
    }
    api.patch.mockResolvedValue({ data: preferences })

    await updateEmailPreferences(preferences)

    expect(api.patch).toHaveBeenCalledWith('/v1/account/email/preferences', preferences)
  })

  it('requests, resends, and confirms verification with the correct paths', async () => {
    api.post.mockResolvedValue({ data: {} })

    await requestEmailVerification()
    await resendEmailVerification()
    await confirmEmailVerification('verify-me')

    expect(api.post).toHaveBeenNthCalledWith(
      1,
      '/v1/account/email/verification/request',
    )
    expect(api.post).toHaveBeenNthCalledWith(
      2,
      '/v1/account/email/verification/resend',
    )
    expect(api.post).toHaveBeenNthCalledWith(
      3,
      '/v1/account/email/verification/confirm',
      { token: 'verify-me' },
    )
  })

  it('requests an email change with the new address payload', async () => {
    api.post.mockResolvedValue({ data: {} })

    await requestEmailChange('new@example.com')

    expect(api.post).toHaveBeenCalledWith('/v1/account/email/change', {
      new_email: 'new@example.com',
    })
  })
})
