const DEBUG_STORAGE_KEY = 'averisq_notification_debug'
const SENSITIVE_KEY_PATTERN = /token|secret|authorization|cookie|credential/i

export function isNotificationDebugEnabled() {
  if (!import.meta.env.DEV) return false
  if (import.meta.env.VITE_NOTIFICATION_DEBUG === 'true') return true

  try {
    return localStorage.getItem(DEBUG_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

export function notificationDebug(event, details = {}) {
  if (!isNotificationDebugEnabled()) return

  const safe = {}
  Object.entries(details).forEach(([key, value]) => {
    if (SENSITIVE_KEY_PATTERN.test(key)) return
    if (typeof value === 'string') {
      safe[key] = value.slice(0, 200)
      return
    }
    if (
      typeof value === 'number' ||
      typeof value === 'boolean' ||
      value === null
    ) {
      safe[key] = value
    }
  })

  console.debug('[notification-debug]', event, safe)
}
