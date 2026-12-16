import axios from 'axios'

import { clearStoredToken, getStoredToken } from './tokenStorage'

export const AUTH_UNAUTHORIZED_EVENT = 'averisq:unauthorized'

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
})

api.interceptors.request.use((config) => {
  const token = getStoredToken()

  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }

  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401) {
      clearStoredToken()

      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent(AUTH_UNAUTHORIZED_EVENT))
      }
    }

    return Promise.reject(error)
  },
)

export function getApiRetryAfterSeconds(error) {
  if (error?.response?.status !== 429) return null

  const raw = error.response.headers?.['retry-after']
  const seconds = Number(raw)
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : null
}

export function getApiErrorMessage(
  error,
  fallback = 'Something went wrong. Please try again.',
) {
  const detail = error?.response?.data?.detail
  let message = fallback

  if (typeof detail === 'string' && detail.length > 0) {
    message = detail
  } else if (Array.isArray(detail)) {
    message = detail
      .map((item) => {
        const location = Array.isArray(item?.loc)
          ? item.loc.filter((part) => part !== 'body').join('.')
          : ''

        return location ? `${location}: ${item?.msg}` : item?.msg
      })
      .filter(Boolean)
      .join('; ')
  }

  const retryAfter = getApiRetryAfterSeconds(error)
  if (retryAfter !== null) {
    message = `${message} Try again in ${retryAfter} second${
      retryAfter === 1 ? '' : 's'
    }.`
  }

  return message
}

export function getApiFieldErrors(error) {
  const detail = error?.response?.data?.detail

  if (!Array.isArray(detail)) {
    return {}
  }

  return detail.reduce((errors, item) => {
    const field = Array.isArray(item?.loc)
      ? item.loc.find((part) => typeof part === 'string' && part !== 'body')
      : null

    if (field && item?.msg) {
      errors[field] = item.msg
    }

    return errors
  }, {})
}

export default api
