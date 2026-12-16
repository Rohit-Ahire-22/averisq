import { describe, expect, it } from 'vitest'

import { decodeJwtPayload, getTokenAccountKey, getTokenClaims } from './tokenStorage'

function encodePayload(payload) {
  return btoa(JSON.stringify(payload))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
}

function makeToken(payload) {
  return `eyJhbGciOiJIUzI1NiJ9.${encodePayload(payload)}.signature`
}

describe('tokenStorage', () => {
  it('decodes a valid JWT payload', () => {
    const token = makeToken({ sub: 'user-1', email: 'ada@example.com', name: 'Ada Lovelace', picture: 'https://example.com/avatar.png' })
    const payload = decodeJwtPayload(token)
    expect(payload.sub).toBe('user-1')
    expect(payload.email).toBe('ada@example.com')
  })

  it('returns null for missing or malformed tokens', () => {
    expect(decodeJwtPayload(null)).toBeNull()
    expect(decodeJwtPayload(undefined)).toBeNull()
    expect(decodeJwtPayload('')).toBeNull()
    expect(decodeJwtPayload('not-a-jwt')).toBeNull()
    expect(decodeJwtPayload('header.invalid-json.sig')).toBeNull()
  })

  it('extracts all available claims', () => {
    const token = makeToken({
      sub: 'user-1',
      email: 'ada@example.com',
      name: 'Ada Lovelace',
      picture: 'https://example.com/avatar.png',
    })
    const claims = getTokenClaims(token)
    expect(claims).toEqual({
      email: 'ada@example.com',
      name: 'Ada Lovelace',
      picture: 'https://example.com/avatar.png',
      accountKey: 'user-1',
    })
  })

  it('falls back to user_id for the account key', () => {
    const token = makeToken({ user_id: 'user-2', email: 'bob@example.com' })
    expect(getTokenClaims(makeToken({ user_id: 'user-2' })).accountKey).toBe('user-2')
    expect(getTokenAccountKey(token)).toBe('user-2')
  })

  it('returns null fields for claims that are absent', () => {
    const token = makeToken({ sub: 'user-3' })
    const claims = getTokenClaims(token)
    expect(claims.accountKey).toBe('user-3')
    expect(claims.email).toBeNull()
    expect(claims.name).toBeNull()
    expect(claims.picture).toBeNull()
  })

  it('ignores empty string claims', () => {
    const token = makeToken({ sub: 'user-4', email: '', name: '', picture: '' })
    const claims = getTokenClaims(token)
    expect(claims.email).toBeNull()
    expect(claims.name).toBeNull()
    expect(claims.picture).toBeNull()
    expect(claims.accountKey).toBe('user-4')
  })

  it('returns null for invalid inputs', () => {
    expect(getTokenClaims(null)).toBeNull()
    expect(getTokenClaims(undefined)).toBeNull()
    expect(getTokenClaims('')).toBeNull()
    expect(getTokenClaims('not-a-jwt')).toBeNull()
    expect(getTokenAccountKey(null)).toBeNull()
    expect(getTokenAccountKey('nope')).toBeNull()
  })
})
