import { useEffect, useMemo, useState } from 'react'

import { getStoredToken, getTokenClaims } from '../api/tokenStorage'

export function useUserFromToken() {
  const [claims, setClaims] = useState(null)

  useEffect(() => {
    const token = getStoredToken()
    if (!token) {
      setClaims(null)
      return
    }

    const decoded = getTokenClaims(token)
    setClaims(decoded)
  }, [])

  return useMemo(
    () => ({
      email: claims?.email ?? null,
      name: claims?.name ?? null,
      picture: claims?.picture ?? null,
      accountKey: claims?.accountKey ?? null,
      hasClaims: Boolean(claims),
    }),
    [claims],
  )
}
