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

export function decodeJwtPayload(token) {
  if (typeof token !== 'string' || !token) return null

  const parts = token.split('.')
  if (parts.length < 2) return null

  try {
    const encoded = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = encoded.padEnd(Math.ceil(encoded.length / 4) * 4, '=')
    const payload = JSON.parse(atob(padded))
    return typeof payload === 'object' && payload !== null ? payload : null
  } catch {
    return null
  }
}

export function getTokenClaims(token) {
  const payload = decodeJwtPayload(token)
  if (!payload) return null

  const emailRaw = payload.email
  const email =
    typeof emailRaw === 'string' && emailRaw.length > 0 ? emailRaw : null
  const name =
    typeof payload.name === 'string' && payload.name.length > 0 ? payload.name : null
  const picture =
    typeof payload.picture === 'string' && payload.picture.length > 0
      ? payload.picture
      : null
  const accountKey =
    typeof payload.sub === 'string' ? payload.sub : typeof payload.user_id === 'string' ? payload.user_id : null

  return { email, name, picture, accountKey }
}
