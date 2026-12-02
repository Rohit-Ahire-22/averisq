import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import api from './axios'
import {
  createMonitor,
  deleteMonitor,
  getMonitor,
  listMonitors,
  updateMonitor,
} from './monitors'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('monitor API module', () => {
  const originalAdapter = api.defaults.adapter
  let capturedConfigs

  beforeEach(() => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'monitor-api-token')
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

  it('lists monitors with pagination through the shared authenticated client', async () => {
    await listMonitors({ limit: 25, offset: 50 })

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/')
    expect(capturedConfigs[0].params).toEqual({ limit: 25, offset: 50 })
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer monitor-api-token')
  })

  it('creates a monitor with threshold fields', async () => {
    const values = {
      name: 'Primary API',
      url: 'https://api.example.com/health',
      interval: 60,
      failure_threshold: 5,
      recovery_threshold: 4,
    }

    await createMonitor(values)

    expect(capturedConfigs[0].method).toBe('post')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/')
    expect(JSON.parse(capturedConfigs[0].data)).toEqual(values)
  })

  it('retrieves one monitor by id', async () => {
    await getMonitor('monitor-1')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/monitor-1')
  })

  it('updates a monitor with PATCH including threshold fields', async () => {
    const values = {
      name: 'Renamed API',
      url: 'https://api.example.com/health',
      interval: 60,
      failure_threshold: 4,
      recovery_threshold: 3,
    }

    await updateMonitor('monitor-1', values)

    expect(capturedConfigs[0].method).toBe('patch')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/monitor-1')
    expect(JSON.parse(capturedConfigs[0].data)).toEqual(values)
  })

  it('deletes a monitor by id', async () => {
    await deleteMonitor('monitor-1')

    expect(capturedConfigs[0].method).toBe('delete')
    expect(capturedConfigs[0].url).toBe('/v1/monitors/monitor-1')
  })
})
