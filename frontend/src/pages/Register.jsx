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

  const googleSvg = (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="shrink-0 mr-2"
      aria-hidden="true"
      role="img"
      aria-label="Google"
    >
      <path d="M22.54 5.54a.75.75 0 0 1 .68 1.41l-7.51 15.9a.75.75 0 0 1-1.13.94h-9.63l7.51 15.9a.75.75 0 1 1-1.07 1.25H2.1a.75.75 0 1 1 0-1.5h12.17l-5.05-13.05a.75.75 0 0 1 .68-1.41zM5.05 13.5a.75.75 0 1 1 0-1.5h13.77l-6.14 10.05a.75.75 0 0 1-.68.94H5.73l-6.14-10.05a.75.75 0 0 1-.68-1.41z" />
    </svg>
  )

  const githubSvg = (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="currentColor"
      className="shrink-0 mr-2"
      aria-hidden="true"
      role="img"
      aria-label="GitHub"
    >
      <path d="M12 0h.08l2.29 6.87a.32.32 0 0 0 .26.23l1.87-1.55a.32.32 0 0 0-.1-.36l-1.87-4.66a.32.32 0 0 0-.32-.26l-2.29 1.55a.31.31 0 0 0 0 .43l2.29 6.86a.32.32 0 0 0 .25.3l1.86-1.55a.32.32 0 0 0-.1.36l1.86 4.66a.32.32 0 0 0 .32.26l2.29-1.55a.31.31 0 0 0 0-.43l-2.29-6.86a.32.32 0 0 0-.25-.3l-1.86 1.55a.31.31 0 0 0-.32-.26l-2.29-6.86a.31.31 0 0 0-.25-.3l-1.86-1.55a.32.32 0 0 0-.32-.26L12 0H.08z" />
    </svg>
  )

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
          {googleSvg}
          Continue with Google
        </button>
        <button
          type="button"
          className="btn-secondary w-full"
          onClick={() => handleOAuth('github')}
          disabled={isSubmitting || oauthProvider !== null}
        >
          {githubSvg}
          Continue with GitHub
        </button>
      </div>

      <div className="my-6 flex items-center gap-3 text-xs uppercase tracking-[0.2em] text-slate-500">
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="shrink-0 text-slate-400 mr-1"
          aria-hidden="true"
          role="img"
        >
          <path d="M4 4h16c1.1 0 2 .9 2 2l-1 11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1l-1-11a2 2 0 0 1 2-2z" />
          <polyline points="22 4 12 14 2 4" />
        </svg>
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
