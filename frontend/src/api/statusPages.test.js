import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import api from './axios'
import {
  createStatusPage,
  deleteStatusPage,
  getPublicStatusPage,
  getStatusPage,
  listStatusPages,
  publishStatusPage,
  unpublishStatusPage,
  updateStatusPage,
} from './statusPages'
import { TOKEN_STORAGE_KEY } from './tokenStorage'

describe('status page API module', () => {
  const originalAdapter = api.defaults.adapter
  let capturedConfigs

  beforeEach(() => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'status-page-api-token')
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

  it('lists status pages with pagination through the shared authenticated client', async () => {
    await listStatusPages({ limit: 25, offset: 50 })

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/status-pages/')
    expect(capturedConfigs[0].params).toEqual({ limit: 25, offset: 50 })
    expect(authorizationFor(capturedConfigs[0])).toBe('Bearer status-page-api-token')
  })

  it('creates a status page with the submitted values', async () => {
    const values = {
      name: 'Public API status',
      description: 'Live status for the public API',
      slug: 'public-api-status',
      is_published: true,
      monitor_ids: ['monitor-1', 'monitor-2'],
    }

    await createStatusPage(values)

    expect(capturedConfigs[0].method).toBe('post')
    expect(capturedConfigs[0].url).toBe('/v1/status-pages/')
    expect(JSON.parse(capturedConfigs[0].data)).toEqual(values)
  })

  it('retrieves one status page with an encoded id', async () => {
    await getStatusPage('page/one')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/status-pages/page%2Fone')
  })

  it('updates a status page with PATCH and an encoded id', async () => {
    const values = { name: 'Renamed status page', is_published: false }

    await updateStatusPage('page/one', values)

    expect(capturedConfigs[0].method).toBe('patch')
    expect(capturedConfigs[0].url).toBe('/v1/status-pages/page%2Fone')
    expect(JSON.parse(capturedConfigs[0].data)).toEqual(values)
  })

  it('deletes a status page with an encoded id', async () => {
    await deleteStatusPage('page/one')

    expect(capturedConfigs[0].method).toBe('delete')
    expect(capturedConfigs[0].url).toBe('/v1/status-pages/page%2Fone')
  })

  it('publishes and unpublishes a status page', async () => {
    await publishStatusPage('page-1')
    await unpublishStatusPage('page-1')

    expect(capturedConfigs.map((config) => config.method)).toEqual(['post', 'post'])
    expect(capturedConfigs.map((config) => config.url)).toEqual([
      '/v1/status-pages/page-1/publish',
      '/v1/status-pages/page-1/unpublish',
    ])
  })

  it('loads a public status page with default incident pagination', async () => {
    await getPublicStatusPage('demo')

    expect(capturedConfigs[0].method).toBe('get')
    expect(capturedConfigs[0].url).toBe('/v1/status-pages/public/demo')
    expect(capturedConfigs[0].params).toEqual({
      incident_limit: 10,
      incident_offset: 0,
    })
  })

  it('loads a public status page with an encoded slug and custom incident pagination', async () => {
    await getPublicStatusPage('demo/page', {
      incidentLimit: 25,
      incidentOffset: 50,
    })

    expect(capturedConfigs[0].url).toBe('/v1/status-pages/public/demo%2Fpage')
    expect(capturedConfigs[0].params).toEqual({
      incident_limit: 25,
      incident_offset: 50,
    })
  })

  it('passes an AbortController signal to the public status page request', async () => {
    const controller = new AbortController()
    await getPublicStatusPage('demo', { signal: controller.signal })

    expect(capturedConfigs[0].signal).toBe(controller.signal)
  })
})
