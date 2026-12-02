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

export async function exchangeOAuthCode(code) {
  return api.post('/v1/auth/oauth/exchange', { code })
}
