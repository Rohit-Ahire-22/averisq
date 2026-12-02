import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import api from './axios'
import {
  getMonitorResults,
  getMonitorStatistics,
} from './monitorResults'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('monitor results API module', () => {
  const originalAdapter = api.defaults.adapter
  let capturedConfigs

  beforeEach(() => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'history-api-token')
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

  it('requests results with pagination through the shared authenticated client', async () => {
    await getMonitorResults('monitor-1', { limit: 25, offset: 50 })

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/monitor-1/results')
    expect(capturedConfigs[0].params).toEqual({ limit: 25, offset: 50 })
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer history-api-token')
  })

  it('uses backend default pagination values when none are provided', async () => {
    await getMonitorResults('monitor-1')

    expect(capturedConfigs[0].params).toEqual({ limit: 10, offset: 0 })
  })

  it('requests statistics through the shared authenticated client', async () => {
    await getMonitorStatistics('monitor-1')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/monitor-1/statistics')
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer history-api-token')
  })
})
