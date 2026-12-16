import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'

import { getApiErrorMessage, getApiFieldErrors } from '../api/axios'
import Notice from '../components/common/Notice'
import {
  EyeIcon,
  GitHubIcon,
  GoogleIcon,
  LockIcon,
  MailIcon,
} from '../components/common/OAuthIcons'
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
  const [showPassword, setShowPassword] = useState(false)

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
        <div className="mb-5">
          <Notice tone="error">{formError}</Notice>
        </div>
      ) : null}

      {successMessage ? (
        <div className="mb-5">
          <Notice tone="success">
            <p>{successMessage}</p>
            <Link
              className="mt-2 inline-flex font-medium text-emerald-300 underline decoration-emerald-500/50 underline-offset-4"
              to="/login"
            >
              Go to sign in
            </Link>
          </Notice>
        </div>
      ) : null}

      <div className="grid gap-3">
        <button
          type="button"
          className="btn-secondary h-11 w-full"
          onClick={() => handleOAuth('google')}
          disabled={isSubmitting || oauthProvider !== null}
        >
          <GoogleIcon className="h-[18px] w-[18px]" />
          <span>{oauthProvider === 'google' ? 'Redirecting...' : 'Continue with Google'}</span>
        </button>
        <button
          type="button"
          className="btn-secondary h-11 w-full"
          onClick={() => handleOAuth('github')}
          disabled={isSubmitting || oauthProvider !== null}
        >
          <GitHubIcon className="h-[18px] w-[18px]" />
          <span>{oauthProvider === 'github' ? 'Redirecting...' : 'Continue with GitHub'}</span>
        </button>
      </div>

      <div className="my-6 flex items-center gap-3 text-[11px] font-medium uppercase tracking-[0.16em] text-slate-500">
        <div className="h-px flex-1 bg-slate-800" />
        <span className="inline-flex items-center gap-1.5 text-slate-400">
          <MailIcon className="h-3.5 w-3.5 text-slate-500" />
          Or with email
        </span>
        <div className="h-px flex-1 bg-slate-800" />
      </div>

      <form className="space-y-5" noValidate onSubmit={handleSubmit}>
        <div>
          <label className="label" htmlFor="register-email">
            Email
          </label>
          <div className="relative">
            <span className="pointer-events-none absolute inset-y-0 left-3.5 flex items-center text-slate-500">
              <MailIcon className="h-4 w-4" />
            </span>
            <input
              autoComplete="email"
              className="input pl-10"
              id="register-email"
              name="email"
              onChange={handleChange}
              placeholder="you@company.com"
              required
              type="email"
              value={values.email}
            />
          </div>
          {fieldErrors.email ? (
            <p className="mt-2 text-sm text-rose-300">{fieldErrors.email}</p>
          ) : null}
        </div>

        <div>
          <label className="label" htmlFor="register-password">
            Password
          </label>
          <div className="relative">
            <span className="pointer-events-none absolute inset-y-0 left-3.5 flex items-center text-slate-500">
              <LockIcon className="h-4 w-4" />
            </span>
            <input
              autoComplete="new-password"
              className="input pl-10 pr-10"
              id="register-password"
              name="password"
              onChange={handleChange}
              placeholder="Create a password"
              required
              type={showPassword ? 'text' : 'password'}
              value={values.password}
            />
            <button
              type="button"
              onClick={() => setShowPassword((current) => !current)}
              aria-label={showPassword ? 'Hide input' : 'Reveal input'}
              aria-pressed={showPassword}
              aria-controls="register-password"
              className="absolute inset-y-0 right-2 flex items-center rounded-md px-1.5 text-slate-400 transition hover:text-slate-200"
            >
              <EyeIcon off={showPassword} className="h-4 w-4" />
            </button>
          </div>
          {fieldErrors.password ? (
            <p className="mt-2 text-sm text-rose-300">
              {fieldErrors.password}
            </p>
          ) : null}
        </div>

        <button className="btn-primary h-11 w-full" disabled={isSubmitting} type="submit">
          {isSubmitting ? 'Creating account...' : 'Create account'}
        </button>
      </form>
    </AuthLayout>
  )
}
