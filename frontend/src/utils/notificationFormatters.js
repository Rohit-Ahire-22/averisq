import { formatTimestamp } from './formatters'

export function formatNotificationEventType(value) {
  if (value === 'INCIDENT_OPENED') return 'Incident opened'
  if (value === 'INCIDENT_RESOLVED') return 'Incident resolved'
  return value || 'Unknown event'
}

export function formatNotificationMonitorName(notification) {
  return typeof notification?.monitor_name === 'string' && notification.monitor_name.trim()
    ? notification.monitor_name
    : 'A monitor'
}

function positiveCount(value) {
  return typeof value === 'number' &&
    Number.isFinite(value) &&
    Number.isInteger(value) &&
    value > 0
    ? value
    : null
}

function withSuffix(message, suffix) {
  return message.endsWith('.') ? `${message} ${suffix}` : `${message}. ${suffix}`
}

export function formatNotificationTimestamp(value, label = 'Received') {
  if (typeof value !== 'string' && typeof value !== 'number') return null
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  return `${label} at ${formatTimestamp(value)}`
}

export function formatNotificationDetails(notification) {
  const details = []

  if (notification?.event_type === 'INCIDENT_OPENED') {
    const failureThreshold = positiveCount(notification.failure_threshold)
    const consecutiveFailures = positiveCount(notification.consecutive_failures)
    const failureReason =
      typeof notification.failure_reason === 'string' && notification.failure_reason.trim()
        ? notification.failure_reason.trim()
        : null

    if (failureReason) details.push({ label: 'Last failure', value: failureReason })
    if (failureThreshold) {
      details.push({
        label: 'Failure threshold',
        value: `${failureThreshold} failed check${failureThreshold === 1 ? '' : 's'}`,
      })
    }
    if (consecutiveFailures) {
      details.push({
        label: 'Consecutive failures',
        value: String(consecutiveFailures),
      })
    }
  }

  if (notification?.event_type === 'INCIDENT_RESOLVED') {
    const recoveryThreshold = positiveCount(notification.recovery_threshold)
    const consecutiveSuccesses = positiveCount(notification.consecutive_successes)

    if (recoveryThreshold) {
      details.push({
        label: 'Recovery threshold',
        value: `${recoveryThreshold} successful check${recoveryThreshold === 1 ? '' : 's'}`,
      })
    }
    if (consecutiveSuccesses) {
      details.push({
        label: 'Consecutive successes',
        value: String(consecutiveSuccesses),
      })
    }
  }

  return details
}

export function formatNotificationMessage(notification) {
  const monitorName =
    typeof notification?.monitor_name === 'string' && notification.monitor_name.trim()
      ? notification.monitor_name
      : 'A monitor'
  const failures = positiveCount(notification?.consecutive_failures)
  const failureThreshold = positiveCount(notification?.failure_threshold)
  const successes = positiveCount(notification?.consecutive_successes)

  if (notification?.event_type === 'INCIDENT_OPENED') {
    let message = `${monitorName} is DOWN`

    if (failures) {
      message += ` after ${failures} consecutive failed check${failures === 1 ? '' : 's'}`
    } else if (failureThreshold) {
      message += ` after reaching its failure threshold of ${failureThreshold} consecutive failed check${failureThreshold === 1 ? '' : 's'}`
    }

    message = `${message}.`
    if (typeof notification.failure_reason === 'string' && notification.failure_reason.trim()) {
      message = withSuffix(message, `Last failure: ${notification.failure_reason.trim()}.`)
    }
    return message
  }

  if (notification?.event_type === 'INCIDENT_RESOLVED') {
    let message = `${monitorName} has recovered and is responding successfully again.`
    if (successes) {
      message = withSuffix(
        message,
        `It passed ${successes} consecutive successful check${successes === 1 ? '' : 's'}.`,
      )
    }
    return message
  }

  return `${monitorName} sent a notification.`
}

export function formatNotificationDeliveryStatus(value) {
  const labels = {
    PENDING: 'Pending',
    PROCESSING: 'Processing',
    DELIVERED: 'Delivered',
    FAILED: 'Failed',
    PERMANENT_FAILED: 'Permanently failed',
  }

  return labels[value] || value || 'Unknown status'
}
