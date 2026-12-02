const optionalFormatter = new Intl.NumberFormat(undefined, {
  maximumFractionDigits: 2,
})

export function formatCount(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '—'
  }

  return new Intl.NumberFormat().format(value)
}

export function formatSuccessRate(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '—'
  }

  return `${optionalFormatter.format(value)}%`
}

export function formatAvailability(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return 'Unavailable'
  }

  return `${optionalFormatter.format(value)}%`
}

export function formatHealth(value) {
  const labels = {
    healthy: 'Healthy',
    degraded: 'Degraded',
    unhealthy: 'Unhealthy',
    no_data: 'No data',
    paused: 'Paused',
  }
  return labels[value] || value || 'Unknown'
}

export function formatBucketLabel(value) {
  if (typeof value !== 'string' && typeof value !== 'number') {
    return '—'
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'

  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
  })
}

export function formatLatency(value) {
  if (value === null || typeof value !== 'number' || !Number.isFinite(value)) {
    return 'Unavailable'
  }

  return `${optionalFormatter.format(value)} ms`
}

export function formatOptional(value) {
  if (value === null || value === undefined || value === '') {
    return '—'
  }

  return String(value)
}

const LOCAL_TIMESTAMP_OPTIONS = {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  second: '2-digit',
}

function createLocalTimestampFormatter() {
  try {
    return new Intl.DateTimeFormat(undefined, {
      ...LOCAL_TIMESTAMP_OPTIONS,
      timeZoneName: 'short',
    })
  } catch {
    return new Intl.DateTimeFormat(undefined, LOCAL_TIMESTAMP_OPTIONS)
  }
}

export function formatLocalTimestamp(value, fallback = 'Not available') {
  if (typeof value !== 'string' && typeof value !== 'number' && !(value instanceof Date)) {
    return fallback
  }

  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return fallback

  return createLocalTimestampFormatter().format(date)
}

export function formatTimestamp(value) {
  if (typeof value !== 'string' && typeof value !== 'number') {
    return '—'
  }

  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    return '—'
  }

  return date.toLocaleString()
}

export function formatRelativeTime(value, now = Date.now()) {
  const timestamp = typeof value === 'string' ? Date.parse(value) : value
  if (typeof timestamp !== 'number' || !Number.isFinite(timestamp)) return '—'

  const seconds = Math.max(0, Math.round((now - timestamp) / 1000))
  if (seconds < 5) return 'just now'
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export function formatIncidentStatus(status) {
  if (status === 'OPEN') return 'Open'
  if (status === 'RESOLVED') return 'Resolved'
  return status || '?'
}

export function formatIncidentDuration(openedAt, resolvedAt) {
  const opened = new Date(openedAt)
  if (Number.isNaN(opened.getTime())) return '?'
  const end = resolvedAt ? new Date(resolvedAt) : new Date()
  if (Number.isNaN(end.getTime())) return '?'
  const diffMs = Math.max(0, end.getTime() - opened.getTime())
  const minutes = Math.floor(diffMs / 60000)
  if (minutes < 1) return 'Less than 1 minute'
  const hours = Math.floor(minutes / 60)
  const days = Math.floor(hours / 24)
  if (days > 0) return `${days}d ${hours % 24}h`
  if (hours > 0) return `${hours}h ${minutes % 60}m`
  return `${minutes}m`
}
