import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import {
  confirmEmailVerification,
  getEmailPreferences,
  getEmailStatus,
  requestEmailChange,
  requestEmailVerification,
  resendEmailVerification,
  updateEmailPreferences,
} from '../api/account'
import { getApiErrorMessage } from '../api/axios'
import Notice from '../components/common/Notice'
import PageHeader from '../components/common/PageHeader'
import DashboardLayout from '../layouts/DashboardLayout'
import { LockIcon, MailIcon, ShieldIcon } from '../components/common/Icons'
import { formatTimestamp } from '../utils/formatters'

const EMPTY_PREFERENCES = {
  master_enabled: false,
  incident_opened_enabled: false,
  incident_resolved_enabled: false,
}

function Toggle({ label, description, checked, disabled, onChange }) {
  return (
    <label className={`flex items-start gap-3 rounded-lg border p-4 ${disabled ? 'border-slate-800 opacity-60' : 'border-slate-700'}`}>
      <input
        type="checkbox"
        aria-label={label}
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-1 h-4 w-4 rounded border-slate-600 bg-slate-900 text-sky-500 focus:ring-sky-500"
      />
      <span>
        <span className="block text-sm font-medium text-slate-100">{label}</span>
        <span className="mt-1 block text-xs text-slate-400">{description}</span>
      </span>
    </label>
  )
}

export default function Settings() {
  const [searchParams, setSearchParams] = useSearchParams()
  const verificationToken = searchParams.get('verification_token')

  const [status, setStatus] = useState(null)
  const [preferences, setPreferences] = useState(EMPTY_PREFERENCES)
  const [draft, setDraft] = useState(EMPTY_PREFERENCES)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [newEmail, setNewEmail] = useState('')
  const [verificationCooldown, setVerificationCooldown] = useState(false)
  const handledVerificationRef = useRef(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [statusResponse, preferencesResponse] = await Promise.all([
        getEmailStatus(),
        getEmailPreferences(),
      ])
      setStatus(statusResponse.data)
      setPreferences(preferencesResponse.data)
      setDraft(preferencesResponse.data)
    } catch (loadError) {
      setError(getApiErrorMessage(loadError, 'Could not load email settings'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    if (!verificationToken || handledVerificationRef.current === verificationToken) return
    handledVerificationRef.current = verificationToken
    let active = true
    setBusy(true)
    confirmEmailVerification(verificationToken)
      .then(() => {
        if (!active) return
        setMessage('Email address verified. You can now enable email notifications.')
        return load()
      })
      .catch((verifyError) => {
        if (active) setError(getApiErrorMessage(verifyError, 'Verification failed'))
      })
      .finally(() => {
        if (active) setBusy(false)
        const next = new URLSearchParams(searchParams)
        next.delete('verification_token')
        setSearchParams(next, { replace: true })
      })
    return () => {
      active = false
    }
  }, [verificationToken, load, searchParams, setSearchParams])

  const handleSave = async (event) => {
    event.preventDefault()
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const response = await updateEmailPreferences(draft)
      setPreferences(response.data)
      setDraft(response.data)
      setMessage('Email preferences saved.')
    } catch (saveError) {
      setError(getApiErrorMessage(saveError, 'Could not save email preferences'))
    } finally {
      setSaving(false)
    }
  }

  const handleMasterChange = (checked) => {
    setDraft((current) => ({
      master_enabled: checked,
      incident_opened_enabled: checked ? current.incident_opened_enabled : false,
      incident_resolved_enabled: checked ? current.incident_resolved_enabled : false,
    }))
  }

  const handleVerificationRequest = async (resend = false) => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      if (resend) await resendEmailVerification()
      else await requestEmailVerification()
      setVerificationCooldown(true)
      setMessage('If the request is valid, a verification email has been sent.')
    } catch (requestError) {
      setError(getApiErrorMessage(requestError, 'Could not request verification'))
    } finally {
      setBusy(false)
    }
  }

  const handleChangeEmail = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await requestEmailChange(newEmail)
      setNewEmail('')
      setVerificationCooldown(true)
      setMessage('If the request is valid, a verification email has been sent to the new address.')
      await load()
    } catch (changeError) {
      setError(getApiErrorMessage(changeError, 'Could not request email change'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <DashboardLayout>
      <div className="space-y-8">
        <PageHeader
          eyebrow="Account"
          title="Settings"
          description="Manage your account email, notification preferences, and sign-in information."
        />

        {error ? <Notice tone="error">{error}</Notice> : null}
        {message ? <Notice tone="success">{message}</Notice> : null}
        {error && !status && !loading ? (
          <button
            type="button"
            onClick={load}
            className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
          >
            Retry
          </button>
        ) : null}

        {loading ? (
          <div role="status" className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center text-sm text-slate-400">
            Loading email settings...
          </div>
        ) : error && !status ? null : (
          <div className="grid gap-6 xl:grid-cols-2">
            <section className="ui-card p-6" aria-labelledby="account-email-heading">
              <h2 id="account-email-heading" className="text-lg font-semibold text-slate-100">Account email</h2>
              <dl className="mt-4 space-y-3 text-sm">
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Current email</dt>
                  <dd className="mt-1 text-slate-100">{status?.email || '—'}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-slate-500">Verification status</dt>
                  <dd className="mt-1">
                    <span className={status?.email_verified ? 'text-emerald-300' : 'text-amber-300'}>
                      {status?.email_verified ? 'Verified' : 'Not verified'}
                    </span>
                  </dd>
                </div>
                {status?.email_verified_at ? (
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Verified on</dt>
                    <dd className="mt-1 text-slate-300">{formatTimestamp(status.email_verified_at)}</dd>
                  </div>
                ) : null}
                {status?.pending_email ? (
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Pending email</dt>
                    <dd className="mt-1 text-slate-100">
                      {status.pending_email} <span className="text-amber-300">(awaiting verification)</span>
                    </dd>
                  </div>
                ) : null}
              </dl>

              <div className="mt-6 flex flex-wrap gap-3">
                {!status?.email_verified ? (
                  <button
                    type="button"
                    disabled={busy || verificationCooldown}
                    onClick={() => handleVerificationRequest(false)}
                    className="btn-primary disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Send verification email
                  </button>
                ) : null}
                <button
                  type="button"
                  disabled={busy || verificationCooldown}
                  onClick={() => handleVerificationRequest(true)}
                  className="btn-secondary disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Resend verification email
                </button>
              </div>
              {verificationCooldown ? (
                <p className="mt-3 text-xs text-slate-500">
                  A verification email was requested. Allow a short moment before requesting another.
                </p>
              ) : null}

              <form onSubmit={handleChangeEmail} className="mt-6 space-y-3 border-t border-slate-800 pt-6">
                <label htmlFor="new-email" className="block text-sm font-medium text-slate-200">
                  Change email address
                </label>
                <p className="text-xs text-slate-400">
                  Your current address stays active until the new one is verified.
                </p>
                <div className="flex flex-col gap-3 sm:flex-row">
                  <input
                    id="new-email"
                    type="email"
                    required
                    value={newEmail}
                    onChange={(event) => setNewEmail(event.target.value)}
                    placeholder="new-address@example.com"
                    disabled={busy || verificationCooldown}
                    className="input sm:max-w-sm"
                  />
                  <button type="submit" disabled={busy || verificationCooldown} className="btn-secondary disabled:cursor-not-allowed disabled:opacity-50">
                    Send verification link
                  </button>
                </div>
              </form>
            </section>

            <section className="ui-card p-6" aria-labelledby="email-preferences-heading">
              <h2 id="email-preferences-heading" className="text-lg font-semibold text-slate-100">
                Email notification preferences
              </h2>
              <p className="mt-1 text-sm leading-6 text-slate-400">
                These settings affect email only. In-app notifications, unread counts, and real-time toasts are unchanged.
              </p>
              {!status?.email_verified ? (
                <div className="mt-4 space-y-2">
                  <Notice tone="error">
                    Verify your account email address before incident email notifications can be delivered.
                  </Notice>
                  <p className="text-xs text-rose-300">
                    Email notifications require a verified address. Update your email profile first.
                  </p>
                </div>
              ) : null}

              <form onSubmit={handleSave} className="mt-6 space-y-4">
                <Toggle
                  label="Master email notifications"
                  description="Turn all incident email notifications on or off. Does not affect in-app notifications or real-time toasts."
                  checked={draft.master_enabled}
                  disabled={saving}
                  onChange={handleMasterChange}
                />
                <Notice tone="warning">
                  <span className="text-xs">
                    Incident-specific emails require master notifications to be enabled.
                  </span>
                </Notice>
                <Toggle
                  label="Incident opened emails"
                  description="Email me when a monitor incident opens."
                  checked={draft.incident_opened_enabled}
                  disabled={saving || !draft.master_enabled}
                  onChange={(checked) => setDraft((current) => ({ ...current, incident_opened_enabled: checked }))}
                />
                <Toggle
                  label="Incident resolved emails"
                  description="Email me when a monitor incident is resolved."
                  checked={draft.incident_resolved_enabled}
                  disabled={saving || !draft.master_enabled}
                  onChange={(checked) => setDraft((current) => ({ ...current, incident_resolved_enabled: checked }))}
                />
                <div>
                  <button type="submit" disabled={saving} className="btn-primary disabled:cursor-not-allowed disabled:opacity-50">
                    {saving ? 'Saving...' : 'Save preferences'}
                  </button>
                </div>
              </form>
            </section>

            <section className="ui-card p-6 xl:col-span-2" aria-labelledby="account-access-heading">
              <h2 id="account-access-heading" className="text-lg font-semibold text-slate-100">
                Account access
              </h2>
              <p className="ui-muted mt-1">
                Averisq supports password sign-in and Google or GitHub OAuth. This section describes available sign-in methods without exposing provider account details.
              </p>
              <div className="mt-5 grid gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-4">
                  <LockIcon className="h-5 w-5 shrink-0 text-sky-400 mb-2" aria-hidden="true" />
                  <p className="text-sm font-semibold text-slate-100">Password</p>
                  <p className="mt-2 text-xs leading-5 text-slate-400">Email and password sign-in is available on the sign-in screen.</p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-4">
                  <MailIcon className="h-5 w-5 shrink-0 text-sky-400 mb-2" aria-hidden="true" />
                  <p className="text-sm font-semibold text-slate-100">Google</p>
                  <p className="mt-2 text-xs leading-5 text-slate-400">Google OAuth sign-in is available on the sign-in and registration screens.</p>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/40 p-4">
                  <ShieldIcon className="h-5 w-5 shrink-0 text-sky-400 mb-2" aria-hidden="true" />
                  <p className="text-sm font-semibold text-slate-100">GitHub</p>
                  <p className="mt-2 text-xs leading-5 text-slate-400">GitHub OAuth sign-in is available on the sign-in and registration screens.</p>
                </div>
              </div>
              <p className="mt-4 text-xs leading-5 text-slate-500">
                Connected-account listing, linking, and unlinking require backend account endpoints and are not available in this interface.
              </p>
            </section>
          </div>
        )}
      </div>
    </DashboardLayout>
  )
}
