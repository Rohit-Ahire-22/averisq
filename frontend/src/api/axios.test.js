import { afterEach, describe, expect, it, vi } from 'vitest'

import api, { AUTH_UNAUTHORIZED_EVENT, getApiErrorMessage } from './axios'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('api client', () => {
  const originalAdapter = api.defaults.adapter

  afterEach(() => {
    api.defaults.adapter = originalAdapter
    vi.restoreAllMocks()
  })

  it('attaches the stored bearer token to requests', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'header-test-token')

    let capturedConfig

    api.defaults.adapter = async (config) => {
      capturedConfig = config
      return {
        data: { ok: true },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      }
    }

    await api.get('/v1/monitors/')

    const authorization =
      capturedConfig.headers.Authorization ??
      capturedConfig.headers.get?.('Authorization')

    expect(authorization).toBe('Bearer header-test-token')
  })

  it('clears the token and emits one event on an unauthorized response', async () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'expired-token')
    const listener = vi.fn()
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, listener)

    api.defaults.adapter = async (config) => {
      const error = new Error('Unauthorized')
      error.response = {
        status: 401,
        data: { detail: 'Invalid or expired access token' },
      }
      error.config = config
      throw error
    }

    await expect(api.get('/v1/monitors/')).rejects.toBeDefined()

    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
    expect(listener).toHaveBeenCalledTimes(1)

    window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, listener)
  })

  it('adds retry guidance to rate-limit errors', () => {
    const message = getApiErrorMessage({
      response: {
        status: 429,
        data: { detail: 'Rate limit exceeded' },
        headers: { 'retry-after': '12' },
      },
    })

    expect(message).toBe('Rate limit exceeded Try again in 12 seconds.')
  })
})
