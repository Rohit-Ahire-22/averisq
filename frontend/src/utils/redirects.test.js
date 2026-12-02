import { describe, expect, it } from 'vitest'

import { safeRedirectPath } from './redirects'

describe('safeRedirectPath', () => {
  it('keeps relative paths with query strings and hashes', () => {
    expect(safeRedirectPath('/settings?verification_token=abc')).toBe(
      '/settings?verification_token=abc',
    )
    expect(safeRedirectPath('/monitors/id#history')).toBe('/monitors/id#history')
  })

  it('rejects protocol-relative, absolute, and missing paths', () => {
    expect(safeRedirectPath('//example.com')).toBe('/dashboard')
    expect(safeRedirectPath('https://example.com')).toBe('/dashboard')
    expect(safeRedirectPath(null)).toBe('/dashboard')
  })

  it('uses a supplied fallback', () => {
    expect(safeRedirectPath('//example.com', '/login')).toBe('/login')
  })
})
