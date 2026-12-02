export const TOKEN_STORAGE_KEY = 'averisq_access_token'

export function getStoredToken() {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function storeToken(token) {
  localStorage.setItem(TOKEN_STORAGE_KEY, token)
}

export function clearStoredToken() {
  localStorage.removeItem(TOKEN_STORAGE_KEY)
}

export function getTokenAccountKey(token) {
  if (typeof token !== 'string' || !token) return null

  const parts = token.split('.')
  if (parts.length < 2) return null

  try {
    const encoded = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = encoded.padEnd(Math.ceil(encoded.length / 4) * 4, '=')
    const payload = JSON.parse(atob(padded))
    if (typeof payload.sub === 'string') return payload.sub
    if (typeof payload.user_id === 'string') return payload.user_id
  } catch {
    return null
  }

  return null
}
