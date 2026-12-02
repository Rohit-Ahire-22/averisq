import { beforeEach, describe, expect, it, vi } from 'vitest'

import { exchangeOAuthCode, getOAuthAuthorizationUrl, loginUser, registerUser } from './auth'
import { api } from './axios'

vi.mock('./axios', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
  },
}))

describe('auth api', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('registers with the correct v1 auth path', async () => {
    api.post.mockResolvedValue({ data: { id: '1' } })
    const payload = { email: 'user@example.com', password: 'StrongPassword123' }

    await registerUser(payload)

    expect(api.post).toHaveBeenCalledWith('/v1/auth/register', payload)
  })

  it('logs in with the correct v1 auth path', async () => {
    api.post.mockResolvedValue({ data: { access_token: 'token' } })
    const payload = { email: 'user@example.com', password: 'StrongPassword123' }

    await loginUser(payload)

    expect(api.post).toHaveBeenCalledWith('/v1/auth/login', payload)
  })

  it('requests Google OAuth authorization with redirect parameter preserved', async () => {
    api.get.mockResolvedValue({ data: { authorization_url: 'https://accounts.google.com' } })

    await getOAuthAuthorizationUrl('google', '/monitors/abc')

    expect(api.get).toHaveBeenCalledWith('/v1/auth/oauth/google/authorize', {
      params: { redirect_to: '/monitors/abc' },
    })
  })

  it('requests GitHub OAuth authorization with correct path', async () => {
    api.get.mockResolvedValue({ data: { authorization_url: 'https://github.com/login/oauth' } })

    await getOAuthAuthorizationUrl('github', '/dashboard')

    expect(api.get).toHaveBeenCalledWith('/v1/auth/oauth/github/authorize', {
      params: { redirect_to: '/dashboard' },
    })
  })

  it('exchanges OAuth code with the correct v1 auth path', async () => {
    api.post.mockResolvedValue({ data: { access_token: 'token' } })

    await exchangeOAuthCode('exchange-code')

    expect(api.post).toHaveBeenCalledWith('/v1/auth/oauth/exchange', {
      code: 'exchange-code',
    })
  })
})
