import { act, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { TOKEN_STORAGE_KEY } from '../api/tokenStorage'
import { AuthProvider, useAuth } from './AuthContext'

vi.mock('../api/auth', () => ({
  exchangeOAuthCode: vi.fn(),
  getOAuthAuthorizationUrl: vi.fn(),
  loginUser: vi.fn(),
  registerUser: vi.fn(),
}))

function AuthState() {
  const { token, isAuthenticated } = useAuth()
  return (
    <div data-testid="auth-state">
      {isAuthenticated ? `authenticated:${token}` : 'anonymous'}
    </div>
  )
}

describe('AuthProvider cross-tab token lifecycle', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('reacts to token storage events from other tabs', async () => {
    render(
      <AuthProvider>
        <AuthState />
      </AuthProvider>,
    )

    await waitFor(() =>
      expect(screen.getByTestId('auth-state')).toHaveTextContent('anonymous'),
    )

    act(() => {
      localStorage.setItem(TOKEN_STORAGE_KEY, 'other-tab-token')
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEY,
          newValue: 'other-tab-token',
          oldValue: null,
        }),
      )
    })

    expect(screen.getByTestId('auth-state')).toHaveTextContent(
      'authenticated:other-tab-token',
    )

    act(() => {
      localStorage.removeItem(TOKEN_STORAGE_KEY)
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: TOKEN_STORAGE_KEY,
          newValue: null,
          oldValue: 'other-tab-token',
        }),
      )
    })

    expect(screen.getByTestId('auth-state')).toHaveTextContent('anonymous')
  })

  it('ignores unrelated storage events', async () => {
    render(
      <AuthProvider>
        <AuthState />
      </AuthProvider>,
    )

    await waitFor(() =>
      expect(screen.getByTestId('auth-state')).toHaveTextContent('anonymous'),
    )

    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', { key: 'unrelated', newValue: 'value' }),
      )
    })

    expect(screen.getByTestId('auth-state')).toHaveTextContent('anonymous')
  })
})
