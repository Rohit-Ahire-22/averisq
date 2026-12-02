import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import api from './axios'
import {
  getIncident,
  getMonitorIncidents,
  listIncidents,
} from './incidents'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('incident API module', () => {
  const originalAdapter = api.defaults.adapter
  let capturedConfigs

  beforeEach(() => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'incident-api-token')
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

  it('lists incidents through the shared authenticated client', async () => {
    await listIncidents({ limit: 25, offset: 50, status: 'OPEN' })

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/incidents/')
    expect(capturedConfigs[0].params).toEqual({ limit: 25, offset: 50, status: 'OPEN' })
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer incident-api-token')
  })

  it('uses backend default pagination and omits empty status', async () => {
    await listIncidents()

    expect(capturedConfigs[0].params).toEqual({ limit: 10, offset: 0 })
  })

  it('retrieves one incident by id', async () => {
    await getIncident('incident-1')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/incidents/incident-1')
  })

  it('lists monitor incidents through the shared authenticated client', async () => {
    await getMonitorIncidents('monitor-1', { limit: 10, offset: 20, status: 'RESOLVED' })

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/monitor-1/incidents')
    expect(capturedConfigs[0].params).toEqual({ limit: 10, offset: 20, status: 'RESOLVED' })
  })
})
