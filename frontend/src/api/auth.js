import { api } from './axios'

export async function registerUser(payload) {
  return api.post('/v1/auth/register', payload)
}

export async function loginUser(payload) {
  return api.post('/v1/auth/login', payload)
}

export async function getOAuthAuthorizationUrl(provider, redirectTo) {
  const params = redirectTo ? { redirect_to: redirectTo } : undefined
  return api.get(`/v1/auth/oauth/${provider}/authorize`, { params })
}

export function getOAuthStartUrl(provider, redirectTo) {
  const base = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')
  const safeProvider = encodeURIComponent(provider)
  const path = `/v1/auth/oauth/${safeProvider}/start`

  // Use string concatenation to preserve the API base path (/api).
  // The URL constructor new URL(path, base) strips the base path when path starts with `/`.
  let url
  url = `${base}${path}`

  if (redirectTo) {
    const sp = new URLSearchParams()
    sp.set('redirect_to', redirectTo)
    return `${url}?${sp.toString()}`
  }

  return url

  if (redirectTo) {
    const sp = new URLSearchParams()
    sp.set('redirect_to', redirectTo)
    return `${url}?${sp.toString()}`
  }

  return url
}

export async function exchangeOAuthCode(code) {
  return api.post('/v1/auth/oauth/exchange', { code })
}
