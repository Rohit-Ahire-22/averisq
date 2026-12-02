import { createContext, useContext, useEffect, useMemo, useState } from 'react'

import { exchangeOAuthCode, getOAuthAuthorizationUrl, loginUser, registerUser } from '../api/auth'
import { AUTH_UNAUTHORIZED_EVENT } from '../api/axios'
import {
  clearStoredToken,
  getStoredToken,
  storeToken,
  TOKEN_STORAGE_KEY,
} from '../api/tokenStorage'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [token, setToken] = useState(null)
  const [user, setUser] = useState(null)
  const [isRestoring, setIsRestoring] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    const storedToken = getStoredToken()
    if (storedToken) {
      setToken(storedToken)
    }
    setIsRestoring(false)

    function handleUnauthorized() {
      clearStoredToken()
      setToken(null)
      setUser(null)
      setError('Your session expired. Please sign in again.')
    }

    function handleStorage(event) {
      if (event.key !== TOKEN_STORAGE_KEY) return
      setToken(event.newValue)
      if (!event.newValue) {
        setUser(null)
        setError(null)
      }
    }

    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized)
    window.addEventListener('storage', handleStorage)
    return () => {
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized)
      window.removeEventListener('storage', handleStorage)
    }
  }, [])

  function clearError() {
    setError(null)
  }

  async function login(credentials) {
    setError(null)
    const response = await loginUser(credentials)
    const accessToken = response.data.access_token

    storeToken(accessToken)
    setToken(accessToken)
    setUser(null)
    return response
  }

  async function register(payload) {
    setError(null)
    return registerUser(payload)
  }

  async function startOAuth(provider, redirectTo) {
    setError(null)
    const response = await getOAuthAuthorizationUrl(provider, redirectTo)
    window.location.assign(response.data.authorization_url)
  }

  async function completeOAuth(code) {
    setError(null)
    const response = await exchangeOAuthCode(code)
    const accessToken = response.data.access_token
    storeToken(accessToken)
    setToken(accessToken)
    setUser(null)
    return response
  }

  function logout() {
    clearStoredToken()
    setToken(null)
    setUser(null)
    setError(null)
  }

  const value = useMemo(
    () => ({
      token,
      user,
      isAuthenticated: Boolean(token),
      isRestoring,
      error,
      clearError,
      login,
      register,
      startOAuth,
      completeOAuth,
      logout,
    }),
    [token, user, isRestoring, error],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}
