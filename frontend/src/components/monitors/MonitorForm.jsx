import { useState } from 'react'

import FormField from '../common/FormField'

export const MONITOR_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD']

export const MONITOR_DEFAULTS = {
  method: 'GET',
  timeout_seconds: 10,
  expected_status_code: '',
  request_headers: '{}',
  request_body: '',
  clear_request_body: false,
  failure_threshold: 3,
  recovery_threshold: 2,
}

export const MONITOR_LIMITS = {
  failure_threshold: { min: 1, max: 100 },
  recovery_threshold: { min: 1, max: 100 },
  interval: { min: 60, max: 3600 },
  timeout_seconds: { min: 1, max: 15 },
  expected_status_code: { min: 100, max: 599 },
  headers: { maxEntries: 10, maxNameLength: 64, maxValueLength: 512 },
  request_body_bytes: 4 * 1024,
}

const FORBIDDEN_HEADER_NAMES = new Set([
  'authorization',
  'connection',
  'content-length',
  'cookie',
  'host',
  'proxy-authorization',
  'set-cookie',
  'transfer-encoding',
])

const SENSITIVE_HEADER_MARKERS = [
  'api-key',
  'apikey',
  'authorization',
  'cookie',
  'password',
  'secret',
  'token',
]

function validateWholeNumber(value, field, label) {
  const limits = MONITOR_LIMITS[field]

  if (value === '' || value === null || value === undefined) {
    return `${label} is required.`
  }

  if (!/^\d+$/.test(String(value))) {
    return `${label} must be a whole number.`
  }

  const number = Number(value)
  if (number < limits.min || number > limits.max) {
    return `${label} must be between ${limits.min} and ${limits.max}.`
  }

  return null
}

function validateThreshold(value, field, label) {
  return validateWholeNumber(value, field, label)
}

function normalizeHeaders(value) {
  if (!value || (typeof value === 'string' && !value.trim())) return {}
  if (typeof value === 'object') return value
  return JSON.parse(value)
}

function normalizeExpectedStatus(value) {
  if (value === '' || value === null || value === undefined) return null
  return Number(value)
}

function validateHeaders(value) {
  if (!value || !value.trim()) return null

  let parsed
  try {
    parsed = JSON.parse(value)
  } catch {
    return 'Request headers must be valid JSON.'
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return 'Request headers must be a JSON object.'
  }

  const entries = Object.entries(parsed)
  if (entries.length > MONITOR_LIMITS.headers.maxEntries) {
    return `Request headers cannot exceed ${MONITOR_LIMITS.headers.maxEntries} entries.`
  }

  for (const [name, headerValue] of entries) {
    const lowered = name.trim().toLowerCase()

    if (
      !name.trim() ||
      name.length > MONITOR_LIMITS.headers.maxNameLength
    ) {
      return `Request header names must be 1 to ${MONITOR_LIMITS.headers.maxNameLength} characters.`
    }

    if (FORBIDDEN_HEADER_NAMES.has(lowered)) {
      return `Request header '${name}' is not allowed.`
    }

    if (SENSITIVE_HEADER_MARKERS.some((marker) => lowered.includes(marker))) {
      return `Request header '${name}' cannot contain secrets.`
    }

    if (typeof headerValue !== 'string') {
      return `Request header '${name}' must have a string value.`
    }

    if (headerValue.length > MONITOR_LIMITS.headers.maxValueLength) {
      return `Request header '${name}' cannot exceed ${MONITOR_LIMITS.headers.maxValueLength} characters.`
    }

    if (/[\r\n]/.test(headerValue)) {
      return `Request header '${name}' cannot contain line breaks.`
    }
  }

  return null
}

function validate(values) {
  const errors = {}

  if (!values.name) {
    errors.name = 'Name is required.'
  } else if (values.name.length > 100) {
    errors.name = 'Name must be 100 characters or fewer.'
  }

  if (!values.url) {
    errors.url = 'URL is required.'
  } else {
    try {
      const parsed = new URL(values.url)

      if (!['http:', 'https:'].includes(parsed.protocol)) {
        errors.url = 'URL must use http or https.'
      }
    } catch {
      errors.url = 'Enter a valid URL, including http:// or https://.'
    }
  }

  if (!values.interval) {
    errors.interval = 'Check interval is required.'
  } else if (!/^\d+$/.test(String(values.interval))) {
    errors.interval = 'Check interval must be a whole number.'
  } else {
    const interval = Number(values.interval)

    if (
      interval < MONITOR_LIMITS.interval.min ||
      interval > MONITOR_LIMITS.interval.max
    ) {
      errors.interval = `Check interval must be between ${MONITOR_LIMITS.interval.min} and ${MONITOR_LIMITS.interval.max} seconds.`
    }
  }

  if (!MONITOR_METHODS.includes(values.method)) {
    errors.method = 'Choose a supported HTTP method.'
  }

  const timeoutError = validateWholeNumber(
    values.timeout_seconds,
    'timeout_seconds',
    'Timeout',
  )
  if (timeoutError) errors.timeout_seconds = timeoutError

  if (values.expected_status_code !== '') {
    const expectedError = validateWholeNumber(
      values.expected_status_code,
      'expected_status_code',
      'Expected status code',
    )
    if (expectedError) errors.expected_status_code = expectedError
  }

  const headersError = validateHeaders(values.request_headers)
  if (headersError) errors.request_headers = headersError

  if (
    values.request_body &&
    new TextEncoder().encode(values.request_body).length >
      MONITOR_LIMITS.request_body_bytes
  ) {
    errors.request_body = `Request body must be ${MONITOR_LIMITS.request_body_bytes.toLocaleString()} bytes or fewer.`
  }

  const failureError = validateThreshold(
    values.failure_threshold,
    'failure_threshold',
    'Failure threshold',
  )
  if (failureError) errors.failure_threshold = failureError

  const recoveryError = validateThreshold(
    values.recovery_threshold,
    'recovery_threshold',
    'Recovery threshold',
  )
  if (recoveryError) errors.recovery_threshold = recoveryError

  return errors
}

function FormSelect({ id, label, value, onChange, error, disabled, children }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-medium text-slate-200">
        {label}
      </label>
      <select
        id={id}
        name={id}
        value={value}
        onChange={onChange}
        disabled={disabled}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : undefined}
        className="mt-2 w-full max-w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-slate-100 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/30 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {children}
      </select>
      {error ? (
        <p id={`${id}-error`} role="alert" className="mt-1.5 break-words text-sm text-rose-400">
          {error}
        </p>
      ) : null}
    </div>
  )
}

function FormTextarea({
  id,
  label,
  value,
  onChange,
  error,
  placeholder,
  disabled,
  rows = 3,
  description,
}) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-medium text-slate-200">
        {label}
      </label>
      <textarea
        id={id}
        name={id}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        disabled={disabled}
        rows={rows}
        aria-invalid={Boolean(error)}
        aria-describedby={
          [description ? `${id}-description` : null, error ? `${id}-error` : null]
            .filter(Boolean)
            .join(' ') || undefined
        }
        className="mt-2 w-full max-w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 font-mono text-sm text-slate-100 outline-none transition placeholder:text-slate-600 focus:border-sky-500 focus:ring-2 focus:ring-sky-500/30 disabled:cursor-not-allowed disabled:opacity-60"
      />
      {description ? (
        <p id={`${id}-description`} className="mt-1.5 break-words text-xs leading-5 text-slate-400">
          {description}
        </p>
      ) : null}
      {error ? (
        <p id={`${id}-error`} role="alert" className="mt-1.5 break-words text-sm text-rose-400">
          {error}
        </p>
      ) : null}
    </div>
  )
}

export default function MonitorForm({
  title,
  description,
  submitLabel,
  mode = 'create',
  initialValues,
  fieldErrors = {},
  isSubmitting = false,
  onSubmit,
  onCancel,
}) {
  const [values, setValues] = useState(initialValues)
  const [errors, setErrors] = useState({})
  const isEditing = mode === 'edit'
  const bodyApplies = !['GET', 'HEAD'].includes(values.method)

  function handleChange(event) {
    const { name, value, checked, type } = event.target
    const nextValue = type === 'checkbox' ? checked : value
    setValues((current) => ({ ...current, [name]: nextValue }))
  }

  async function handleSubmit(event) {
    event.preventDefault()

    const validationErrors = validate({
      name: values.name.trim(),
      url: values.url.trim(),
      interval: values.interval,
      method: values.method,
      timeout_seconds: values.timeout_seconds,
      expected_status_code: values.expected_status_code,
      failure_threshold: values.failure_threshold,
      recovery_threshold: values.recovery_threshold,
      request_headers: values.request_headers,
      request_body: values.request_body,
    })
    setErrors(validationErrors)

    if (Object.keys(validationErrors).length > 0) {
      return
    }

    const payload = {
      name: values.name.trim(),
      url: values.url.trim(),
      interval: Number(values.interval),
      failure_threshold: Number(values.failure_threshold),
      recovery_threshold: Number(values.recovery_threshold),
    }
    const headers = normalizeHeaders(values.request_headers)

    if (!isEditing) {
      if (values.method !== MONITOR_DEFAULTS.method) {
        payload.method = values.method
      }
      if (Number(values.timeout_seconds) !== MONITOR_DEFAULTS.timeout_seconds) {
        payload.timeout_seconds = Number(values.timeout_seconds)
      }
      if (values.expected_status_code !== '') {
        payload.expected_status_code = Number(values.expected_status_code)
      }
      if (Object.keys(headers).length > 0) {
        payload.request_headers = headers
      }
      if (values.request_body) {
        payload.request_body = values.request_body
      }
    } else {
      const initialHeaders = normalizeHeaders(initialValues.request_headers || '{}')

      if (values.method !== initialValues.method) {
        payload.method = values.method
      }
      if (Number(values.timeout_seconds) !== Number(initialValues.timeout_seconds)) {
        payload.timeout_seconds = Number(values.timeout_seconds)
      }
      if (values.expected_status_code !== (initialValues.expected_status_code ?? '')) {
        payload.expected_status_code = normalizeExpectedStatus(values.expected_status_code)
      }
      if (JSON.stringify(headers) !== JSON.stringify(initialHeaders)) {
        payload.request_headers = headers
      }
      if (values.clear_request_body) {
        payload.request_body = null
      } else if (values.request_body !== '') {
        payload.request_body = values.request_body || null
      }
      if (values.status && values.status !== initialValues.status) {
        payload.status = values.status
      }
    }

    await onSubmit(payload)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/80 p-3 backdrop-blur-sm sm:items-center">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="monitor-form-title"
        className="flex max-h-[calc(100vh-1.5rem)] w-full max-w-[calc(100vw-1.5rem)] flex-col overflow-y-auto overscroll-contain rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl supports-[height:100dvh]:max-h-[calc(100dvh-1.5rem)] sm:max-w-2xl sm:p-7"
      >
        <h2
          id="monitor-form-title"
          className="text-xl font-semibold tracking-tight text-slate-50"
        >
          {title}
        </h2>
        <p className="mt-2 text-sm text-slate-400">{description}</p>

        <form noValidate onSubmit={handleSubmit} className="mt-6 space-y-6">
          <fieldset disabled={isSubmitting} className="space-y-5">
            <legend className="text-sm font-semibold uppercase tracking-wide text-slate-500">
              Basics
            </legend>

            <FormField
              id="name"
              label="Name"
              placeholder="Primary API"
              value={values.name}
              onChange={handleChange}
              error={errors.name || fieldErrors.name}
              disabled={isSubmitting}
              required
            />

            <FormField
              id="url"
              label="URL"
              type="url"
              placeholder="https://api.example.com/health"
              value={values.url}
              onChange={handleChange}
              error={errors.url || fieldErrors.url}
              disabled={isSubmitting}
              required
            />

            <FormField
              id="interval"
              label="Check interval (seconds)"
              type="number"
              min={MONITOR_LIMITS.interval.min}
              max={MONITOR_LIMITS.interval.max}
              step={1}
              value={values.interval}
              onChange={handleChange}
              error={errors.interval || fieldErrors.interval}
              disabled={isSubmitting}
              required
            />
          </fieldset>

          <fieldset disabled={isSubmitting} className="space-y-5 border-t border-slate-800 pt-6">
            <legend className="text-sm font-semibold uppercase tracking-wide text-slate-500">
              Request
            </legend>

            <div className="grid grid-cols-1 gap-5 [&>*]:min-w-0 sm:grid-cols-2">
              <FormSelect
                id="method"
                label="HTTP method"
                value={values.method}
                onChange={handleChange}
                error={errors.method || fieldErrors.method}
                disabled={isSubmitting}
              >
                {MONITOR_METHODS.map((method) => (
                  <option key={method} value={method}>
                    {method}
                  </option>
                ))}
              </FormSelect>

              <FormField
                id="timeout_seconds"
                label="Timeout (seconds)"
                type="number"
                min={MONITOR_LIMITS.timeout_seconds.min}
                max={MONITOR_LIMITS.timeout_seconds.max}
                step={1}
                value={values.timeout_seconds}
                onChange={handleChange}
                error={errors.timeout_seconds || fieldErrors.timeout_seconds}
                disabled={isSubmitting}
                required
              />
            </div>

            <FormField
              id="expected_status_code"
              label="Expected status code (optional)"
              type="number"
              min={MONITOR_LIMITS.expected_status_code.min}
              max={MONITOR_LIMITS.expected_status_code.max}
              step={1}
              placeholder="Leave empty for 2xx or 3xx"
              value={values.expected_status_code}
              onChange={handleChange}
              error={errors.expected_status_code || fieldErrors.expected_status_code}
              disabled={isSubmitting}
              description="When set, only this exact HTTP status is treated as successful."
            />

            <FormTextarea
              id="request_headers"
              label="Custom request headers (JSON)"
              value={values.request_headers}
              onChange={handleChange}
              error={errors.request_headers || fieldErrors.request_headers}
              placeholder="X-Environment: production"
              disabled={isSubmitting}
              description="Authorization, cookies, secrets and token-like headers are blocked."
            />

            {bodyApplies ? (
              <FormTextarea
                id="request_body"
                label="Request body (optional)"
                value={values.request_body}
                onChange={handleChange}
                error={errors.request_body || fieldErrors.request_body}
                placeholder="Leave empty for 2xx or 3xx"
                disabled={isSubmitting}
                rows={4}
                description={
                  isEditing && values.has_request_body
                    ? 'A request body is already saved. Leave empty to keep it, or clear it below.'
                    : 'Saved body values are never returned by the API.'
                }
              />
            ) : null}

            {isEditing && values.has_request_body && bodyApplies ? (
              <label className="flex items-center gap-2 text-sm text-slate-300">
                <input
                  type="checkbox"
                  name="clear_request_body"
                  checked={Boolean(values.clear_request_body)}
                  onChange={handleChange}
                  disabled={isSubmitting}
                  className="h-4 w-4 rounded border-slate-600 bg-slate-950 text-sky-500 focus:ring-sky-500"
                />
                Clear saved request body
              </label>
            ) : null}
          </fieldset>

          <fieldset disabled={isSubmitting} className="space-y-5 border-t border-slate-800 pt-6">
            <legend className="text-sm font-semibold uppercase tracking-wide text-slate-500">
              Evaluation
            </legend>

            <div className="grid grid-cols-1 gap-5 [&>*]:min-w-0 sm:grid-cols-2">
              <FormField
                id="failure_threshold"
                label="Consecutive failures to trigger incident"
                type="number"
                min={MONITOR_LIMITS.failure_threshold.min}
                max={MONITOR_LIMITS.failure_threshold.max}
                step={1}
                value={values.failure_threshold}
                onChange={handleChange}
                error={errors.failure_threshold || fieldErrors.failure_threshold}
                disabled={isSubmitting}
                required
                description="How many failed checks in a row before Averisq opens an incident."
              />

              <FormField
                id="recovery_threshold"
                label="Consecutive successes to resolve incident"
                type="number"
                min={MONITOR_LIMITS.recovery_threshold.min}
                max={MONITOR_LIMITS.recovery_threshold.max}
                step={1}
                value={values.recovery_threshold}
                onChange={handleChange}
                error={errors.recovery_threshold || fieldErrors.recovery_threshold}
                disabled={isSubmitting}
                required
                description="How many successful checks in a row before Averisq resolves an open incident."
              />
            </div>

            {isEditing ? (
              <FormSelect
                id="status"
                label="Monitor state"
                value={values.status}
                onChange={handleChange}
                error={errors.status || fieldErrors.status}
                disabled={isSubmitting}
              >
                <option value="active">Active</option>
                <option value="paused">Paused</option>
              </FormSelect>
            ) : null}
          </fieldset>

          <div
            data-testid="monitor-form-actions"
            className="sticky bottom-0 -mx-6 flex flex-wrap justify-end gap-3 border-t border-slate-800 bg-slate-900/95 px-6 pb-1 pt-4 backdrop-blur sm:-mx-7 sm:px-7"
          >
            <button
              type="button"
              onClick={onCancel}
              disabled={isSubmitting}
              className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500 disabled:cursor-not-allowed disabled:opacity-60"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isSubmitting ? 'Saving...' : submitLabel}
            </button>
          </div>
        </form>
      </section>
    </div>
  )
}
