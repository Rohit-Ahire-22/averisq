import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

describe('Vite API proxy configuration', () => {
  const config = readFileSync(resolve(process.cwd(), 'vite.config.js'), 'utf8')

  it('enables WebSocket upgrades on the API proxy', () => {
    expect(config).toMatch(/const apiProxy = \{[\s\S]*?'\/api': \{[\s\S]*?ws: true,/)
  })

  it('uses the same WebSocket-capable proxy for dev and preview servers', () => {
    expect(config).toMatch(/server: \{[\s\S]*?proxy: apiProxy/)
    expect(config).toMatch(/preview: \{[\s\S]*?proxy: apiProxy/)
  })
})
