import { describe, expect, it } from 'vitest'

import {
  formatNotificationEventType,
  formatNotificationMessage,
} from './notificationFormatters'

describe('notification messages', () => {
  it('describes an opened incident with the real monitor and failure count', () => {
    expect(
      formatNotificationMessage({
        event_type: 'INCIDENT_OPENED',
        monitor_name: 'API Monitor',
        consecutive_failures: 3,
        failure_reason: 'HTTP 500',
      }),
    ).toBe('API Monitor is DOWN after 3 consecutive failed checks. Last failure: HTTP 500.')
  })

  it('describes a resolved incident without inventing a cause', () => {
    expect(
      formatNotificationMessage({
        event_type: 'INCIDENT_RESOLVED',
        monitor_name: 'API Monitor',
        consecutive_successes: 2,
        failure_reason: 'HTTP 500',
      }),
    ).toBe(
      'API Monitor has recovered and is responding successfully again. It passed 2 consecutive successful checks.',
    )
  })

  it('uses a safe fallback when the monitor name is missing', () => {
    expect(
      formatNotificationMessage({
        event_type: 'INCIDENT_OPENED',
        failure_threshold: 1,
      }),
    ).toBe('A monitor is DOWN after reaching its failure threshold of 1 consecutive failed check.')
    expect(formatNotificationEventType('INCIDENT_RESOLVED')).toBe('Incident resolved')
  })
})
