import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import api from './axios'
import {
  getDashboardAnalytics,
  getMonitorAnalytics,
  getRecentChecks,
} from './analytics'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('analytics API module', () => {
  const originalAdapter = api.defaults.adapter
  let capturedConfigs

  beforeEach(() => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'analytics-api-token')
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

  it('requests dashboard analytics with the selected range', async () => {
    await getDashboardAnalytics('7d')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/analytics/dashboard')
    expect(capturedConfigs[0].params).toEqual({ range: '7d' })
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer analytics-api-token')
  })

  it('uses the backend default dashboard range', async () => {
    await getDashboardAnalytics()

    expect(capturedConfigs[0].params).toEqual({ range: '24h' })
  })

  it('requests monitor analytics with an encoded monitor id', async () => {
    await getMonitorAnalytics('monitor/with spaces', '30d')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/analytics/monitors/monitor%2Fwith%20spaces')
    expect(capturedConfigs[0].params).toEqual({ range: '30d' })
  })

  it('requests recent checks with the default limit', async () => {
    await getRecentChecks()

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/analytics/recent-checks')
    expect(capturedConfigs[0].params).toEqual({ limit: 50 })
  })

  it('filters recent checks by monitor id', async () => {
    await getRecentChecks(25, 'monitor-1')

    expect(capturedConfigs[0].params).toEqual({ limit: 25, monitor_id: 'monitor-1' })
  })
})
