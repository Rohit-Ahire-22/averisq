import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'

import { getApiErrorMessage } from '../api/axios'
import Notice from '../components/common/Notice'
import { useAuth } from '../context/AuthContext'
import AuthLayout from '../layouts/AuthLayout'
import { safeRedirectPath } from '../utils/redirects'

const OAUTH_ERROR_MESSAGES = {
  provider_denied: 'OAuth sign-in was cancelled or denied.',
  invalid_state: 'OAuth sign-in could not be verified. Please try again.',
  invalid_exchange_code: 'OAuth sign-in expired. Please try again.',
  email_not_verified: 'A verified email address is required for OAuth sign-in.',
  account_link_required:
    'An account with this email already exists. Sign in with your password first.',
  provider_not_configured: 'This OAuth provider is not configured.',
}

export function OAuthCallback() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { completeOAuth } = useAuth()
  const [error, setError] = useState(null)
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return
    started.current = true

    const code = searchParams.get('code')
    const providerError = searchParams.get('error')
    const redirectTo = searchParams.get('redirect_to') || '/dashboard'

    if (providerError) {
      setError(OAUTH_ERROR_MESSAGES[providerError] || 'OAuth sign-in failed.')
      return
    }

    if (!code) {
      setError('Missing OAuth completion code.')
      return
    }

    completeOAuth(code)
      .then(() => {
        navigate(safeRedirectPath(redirectTo), { replace: true })
      })
      .catch((requestError) => {
        setError(getApiErrorMessage(requestError, 'OAuth sign-in failed.'))
      })
  }, [completeOAuth, navigate, searchParams])

  return (
    <AuthLayout
      title={error ? 'Sign-in failed' : 'Completing sign-in'}
      subtitle={error ? 'We could not finish signing you in.' : 'Verifying your account...'}
    >
      {error ? (
        <>
          <Notice tone="error">{error}</Notice>
          <button
            className="btn-primary mt-6 w-full"
            type="button"
            onClick={() => navigate('/login', { replace: true })}
          >
            Back to sign in
          </button>
        </>
      ) : (
        <div role="status" className="flex items-center gap-3 rounded-xl border border-slate-800 bg-slate-950/60 p-4 text-sm text-slate-300">
          <span
            aria-hidden="true"
            className="h-4 w-4 animate-spin rounded-full border-2 border-slate-700 border-t-sky-400 motion-reduce:animate-none"
          />
          <span>Finalizing session...</span>
        </div>
      )}
    </AuthLayout>
  )
}
