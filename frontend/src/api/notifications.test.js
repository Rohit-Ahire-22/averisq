import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import api from './axios'
import { getNotification, listNotifications } from './notifications'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('notification API module', () => {
  const originalAdapter = api.defaults.adapter
  let capturedConfigs

  beforeEach(() => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'notification-api-token')
    capturedConfigs = []

    api.defaults.adapter = async (config) => {
      capturedConfigs.push(config)
      return {
        data: {},
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      }
    }
  })

  afterEach(() => {
    api.defaults.adapter = originalAdapter
    localStorage.clear()
  })

  function authorizationFor(config) {
    return config.headers.Authorization ?? config.headers.get?.('Authorization')
  }

  it('lists notifications with pagination through the shared authenticated client', async () => {
    await listNotifications({ limit: 25, offset: 50 })

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/notifications/')
    expect(capturedConfigs[0].params).toEqual({ limit: 25, offset: 50 })
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer notification-api-token')
  })

  it('passes backend-supported filters and omits empty values', async () => {
    await listNotifications({
      eventType: 'INCIDENT_OPENED',
      monitorId: 'monitor-1',
      incidentId: 'incident-1',
    })

    expect(capturedConfigs[0].params).toEqual({
      limit: 10,
      offset: 0,
      event_type: 'INCIDENT_OPENED',
      monitor_id: 'monitor-1',
      incident_id: 'incident-1',
    })
  })

  it('retrieves one notification by id', async () => {
    await getNotification('notification-1')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/notifications/notification-1')
  })
})
