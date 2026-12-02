import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'

import { getApiErrorMessage, getApiFieldErrors } from '../api/axios'
import { useAuth } from '../context/AuthContext'
import AuthLayout from '../layouts/AuthLayout'
import { safeRedirectPath } from '../utils/redirects'

const initialValues = {
  email: '',
  password: '',
}

function validate(values) {
  const errors = {}

  if (!values.email.trim()) {
    errors.email = 'Email is required.'
  }

  if (!values.password) {
    errors.password = 'Password is required.'
  }

  return errors
}

export function Register() {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const { isAuthenticated, register, startOAuth } = useAuth()
  const [values, setValues] = useState(initialValues)
  const [fieldErrors, setFieldErrors] = useState({})
  const [formError, setFormError] = useState(null)
  const [successMessage, setSuccessMessage] = useState(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [oauthProvider, setOauthProvider] = useState(null)

  const from = location.state?.from
  const stateRedirect =
    from && typeof from.pathname === 'string'
      ? `${from.pathname}${from.search || ''}${from.hash || ''}`
      : null
  const redirectTo = safeRedirectPath(
    searchParams.get('redirect_to'),
    safeRedirectPath(stateRedirect),
  )

  useEffect(() => {
    if (isAuthenticated) {
      navigate(redirectTo, { replace: true })
    }
  }, [isAuthenticated, navigate, redirectTo])

  function handleChange(event) {
    const { name, value } = event.target
    setValues((current) => ({ ...current, [name]: value }))
    setFieldErrors((current) => ({ ...current, [name]: undefined }))
    setFormError(null)
    setSuccessMessage(null)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const nextErrors = validate(values)
    setFieldErrors(nextErrors)
    setFormError(null)
    setSuccessMessage(null)

    if (Object.keys(nextErrors).length > 0) {
      return
    }

    setIsSubmitting(true)
    try {
      const response = await register({
        email: values.email.trim(),
        password: values.password,
      })
      setSuccessMessage(
        `Account created for ${response.data.email}. You can sign in now.`,
      )
      setValues(initialValues)
    } catch (requestError) {
      setFormError(
        getApiErrorMessage(
          requestError,
          'Unable to create your account. Please try again.',
        ),
      )
      setFieldErrors(getApiFieldErrors(requestError))
    } finally {
      setIsSubmitting(false)
    }
  }

  async function handleOAuth(provider) {
    setOauthProvider(provider)
    setFormError(null)
    try {
      await startOAuth(provider, redirectTo)
    } catch (requestError) {
      setFormError(
        getApiErrorMessage(requestError, 'Unable to start OAuth sign in.'),
      )
      setOauthProvider(null)
    }
  }

  return (
    <AuthLayout
      title="Create account"
      subtitle="Register to start monitoring your APIs."
      footer={
        <>
          Already have an account?{' '}
          <Link className="font-medium text-sky-400 hover:text-sky-300" to="/login">
            Sign in
          </Link>
        </>
      }
    >
      {formError ? (
        <div
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200"
          role="alert"
        >
          {formError}
        </div>
      ) : null}

      {successMessage ? (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-200">
          <p>{successMessage}</p>
          <Link
            className="mt-2 inline-flex font-medium text-emerald-300 underline decoration-emerald-500/50 underline-offset-4"
            to="/login"
          >
            Go to sign in
          </Link>
        </div>
      ) : null}

      <div className="mt-6 grid gap-3">
        <button
          type="button"
          className="btn-secondary w-full"
          onClick={() => handleOAuth('google')}
          disabled={isSubmitting || oauthProvider !== null}
        >
          {oauthProvider === 'google' ? 'Redirecting...' : 'Continue with Google'}
        </button>
        <button
          type="button"
          className="btn-secondary w-full"
          onClick={() => handleOAuth('github')}
          disabled={isSubmitting || oauthProvider !== null}
        >
          {oauthProvider === 'github' ? 'Redirecting...' : 'Continue with GitHub'}
        </button>
      </div>

      <div className="my-6 flex items-center gap-3 text-xs uppercase tracking-[0.2em] text-slate-500">
        <div className="h-px flex-1 bg-slate-800" />
        <span>Or</span>
        <div className="h-px flex-1 bg-slate-800" />
      </div>

      <form className="space-y-5" noValidate onSubmit={handleSubmit}>
        <div>
          <label className="label" htmlFor="register-email">
            Email
          </label>
          <input
            autoComplete="email"
            className="input"
            id="register-email"
            name="email"
            onChange={handleChange}
            required
            type="email"
            value={values.email}
          />
          {fieldErrors.email ? (
            <p className="mt-2 text-sm text-rose-300">{fieldErrors.email}</p>
          ) : null}
        </div>

        <div>
          <label className="label" htmlFor="register-password">
            Password
          </label>
          <input
            autoComplete="new-password"
            className="input"
            id="register-password"
            name="password"
            onChange={handleChange}
            required
            type="password"
            value={values.password}
          />
          {fieldErrors.password ? (
            <p className="mt-2 text-sm text-rose-300">
              {fieldErrors.password}
            </p>
          ) : null}
        </div>

        <button className="btn-primary w-full" disabled={isSubmitting} type="submit">
          {isSubmitting ? 'Creating account...' : 'Create account'}
        </button>
      </form>
    </AuthLayout>
  )
}
