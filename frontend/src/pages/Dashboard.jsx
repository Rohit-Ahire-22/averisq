import { useCallback, useEffect, useRef, useState } from 'react'

import { getDashboardAnalytics, getRecentChecks } from '../api/analytics'
import { getApiErrorMessage, getApiFieldErrors } from '../api/axios'
import {
  createMonitor,
  deleteMonitor,
  getMonitor,
  listMonitors,
  updateMonitor,
} from '../api/monitors'
import AnalyticsSection from '../components/analytics/AnalyticsSection'
import Notice from '../components/common/Notice'
import PageHeader from '../components/common/PageHeader'
import DeleteConfirmationDialog from '../components/monitors/DeleteConfirmationDialog'
import MonitorCardList from '../components/monitors/MonitorCardList'
import MonitorForm, { MONITOR_DEFAULTS } from '../components/monitors/MonitorForm'
import MonitorPagination from '../components/monitors/MonitorPagination'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'
import DashboardLayout from '../layouts/DashboardLayout'
import { ACCOUNT_LIMITS } from '../utils/limits'

const PAGE_SIZE = 10
const MAX_SEEN_CHECK_IDS = 200
const REFRESH_DEBOUNCE_MS = 250
const RECENT_CHECK_LIMIT = 50
const ANALYTICS_RANGE_STORAGE_KEY = 'averisq_analytics_range'
const ANALYTICS_RANGES = new Set(['24h', '7d', '30d'])

function readStoredRange() {
  try {
    const value = localStorage.getItem(ANALYTICS_RANGE_STORAGE_KEY)
    return ANALYTICS_RANGES.has(value) ? value : '24h'
  } catch {
    return '24h'
  }
}

function messageFor(error, fallback) {
  const message = getApiErrorMessage(error, fallback)

  if (error?.response?.status === 404) {
    const normalized = message.endsWith('.') ? message : `${message}.`
    return `${normalized} Refresh the list.`
  }

  return message
}

function rememberBounded(set, value, max) {
  set.add(value)
  while (set.size > max) {
    set.delete(set.values().next().value)
  }
}

export default function Dashboard() {
  const [monitors, setMonitors] = useState([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [successMessage, setSuccessMessage] = useState('')
  const [actionError, setActionError] = useState('')
  const [formState, setFormState] = useState(null)
  const [fieldErrors, setFieldErrors] = useState({})
  const [isSaving, setIsSaving] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [range, setRange] = useState(readStoredRange)
  const [analytics, setAnalytics] = useState(null)
  const [analyticsLoading, setAnalyticsLoading] = useState(true)
  const [analyticsError, setAnalyticsError] = useState('')
  const [refreshError, setRefreshError] = useState('')
  const [recentChecks, setRecentChecks] = useState([])
  const [recentLoading, setRecentLoading] = useState(true)

  const offsetRef = useRef(0)
  const requestIdRef = useRef(0)
  const hasLoadedRef = useRef(false)
  const rangeRef = useRef(range)
  const analyticsRequestIdRef = useRef(0)
  const recentRequestIdRef = useRef(0)
  const generatedAtRef = useRef(null)
  const seenCheckIdsRef = useRef(new Set())
  const refreshTimerRef = useRef(null)
  const monitorsRefreshTimerRef = useRef(null)
  const { subscribe, connectionStatus } = useNotificationRealtime()

  const loadMonitors = useCallback(
    async (nextOffset = offsetRef.current, { silent = false } = {}) => {
      const requestId = ++requestIdRef.current
      offsetRef.current = nextOffset
      if (!silent) setIsLoading(true)
      setListError('')

      try {
        const response = await listMonitors({ limit: PAGE_SIZE, offset: nextOffset })

        if (requestId !== requestIdRef.current) {
          return
        }

        const data = response.data
        setMonitors(data.items)
        setTotal(data.total)
        setOffset(data.offset)
        offsetRef.current = data.offset

        if (data.items.length === 0 && data.total > 0 && data.offset >= data.total) {
          const lastOffset = Math.max(
            0,
            Math.floor((data.total - 1) / PAGE_SIZE) * PAGE_SIZE,
          )
          loadMonitors(lastOffset, { silent })
          return
        }
      } catch (error) {
        if (requestId !== requestIdRef.current) {
          return
        }

        setListError(messageFor(error, 'Unable to load monitors.'))
      } finally {
        if (requestId === requestIdRef.current && !silent) {
          setIsLoading(false)
        }
      }
    },
    [],
  )

  useEffect(() => {
    if (hasLoadedRef.current) {
      return
    }

    hasLoadedRef.current = true
    loadMonitors(0)
  }, [loadMonitors])

  const loadAnalytics = useCallback(async (nextRange = rangeRef.current, { silent = false } = {}) => {
    const requestId = ++analyticsRequestIdRef.current
    if (!silent) {
      setAnalyticsLoading(true)
      setAnalyticsError('')
    }

    try {
      const response = await getDashboardAnalytics(nextRange)
      if (requestId !== analyticsRequestIdRef.current) return

      const generatedAt = Date.parse(response.data?.generated_at || '')
      if (
        Number.isFinite(generatedAt) &&
        generatedAtRef.current !== null &&
        generatedAt < generatedAtRef.current
      ) {
        return
      }
      if (Number.isFinite(generatedAt)) generatedAtRef.current = generatedAt

      setAnalytics(response.data)
      setRefreshError('')
    } catch (error) {
      if (requestId !== analyticsRequestIdRef.current) return
      if (silent) setRefreshError(messageFor(error, 'Live analytics refresh failed.'))
      else setAnalyticsError(messageFor(error, 'Unable to load analytics.'))
    } finally {
      if (requestId === analyticsRequestIdRef.current && !silent) {
        setAnalyticsLoading(false)
      }
    }
  }, [])

  const loadRecentChecks = useCallback(async ({ silent = false } = {}) => {
    const requestId = ++recentRequestIdRef.current
    if (!silent) setRecentLoading(true)

    try {
      const response = await getRecentChecks(RECENT_CHECK_LIMIT)
      if (requestId !== recentRequestIdRef.current) return
      setRecentChecks(response.data?.checks || [])
      if (silent) setRefreshError('')
    } catch (error) {
      if (requestId !== recentRequestIdRef.current) return
      if (silent) setRefreshError(messageFor(error, 'Live check feed refresh failed.'))
    } finally {
      if (requestId === recentRequestIdRef.current && !silent) setRecentLoading(false)
    }
  }, [])

  const scheduleAnalyticsRefresh = useCallback(() => {
    if (refreshTimerRef.current !== null) return
    refreshTimerRef.current = setTimeout(() => {
      refreshTimerRef.current = null
      loadAnalytics(rangeRef.current, { silent: true })
      loadRecentChecks({ silent: true })
    }, REFRESH_DEBOUNCE_MS)
  }, [loadAnalytics, loadRecentChecks])

  const scheduleDashboardRefresh = useCallback(() => {
    scheduleAnalyticsRefresh()
    if (monitorsRefreshTimerRef.current !== null) return
    monitorsRefreshTimerRef.current = setTimeout(() => {
      monitorsRefreshTimerRef.current = null
      loadMonitors(offsetRef.current, { silent: true })
    }, REFRESH_DEBOUNCE_MS)
  }, [loadMonitors, scheduleAnalyticsRefresh])

  useEffect(() => {
    loadAnalytics(rangeRef.current)
    loadRecentChecks()
    return () => {
      if (refreshTimerRef.current !== null) {
        clearTimeout(refreshTimerRef.current)
        refreshTimerRef.current = null
      }
      if (monitorsRefreshTimerRef.current !== null) {
        clearTimeout(monitorsRefreshTimerRef.current)
        monitorsRefreshTimerRef.current = null
      }
    }
  }, [loadAnalytics, loadRecentChecks])

  useEffect(
    () =>
      subscribe((event) => {
        if (event?.type === 'sync') {
          scheduleDashboardRefresh()
          return
        }

        if (
          event?.type !== 'monitor-check' &&
          event?.type !== 'monitor-config' &&
          event?.type !== 'monitor-health' &&
          event?.type !== 'incident-changed'
        ) {
          return
        }

        const eventId =
          event.check?.event_id ||
          event.monitor?.event_id ||
          event.health?.event_id ||
          event.incident?.event_id
        if (eventId) {
          if (seenCheckIdsRef.current.has(eventId)) return
          rememberBounded(seenCheckIdsRef.current, eventId, MAX_SEEN_CHECK_IDS)
        }

        scheduleDashboardRefresh()
      }),
    [subscribe, scheduleDashboardRefresh],
  )

  function handleRangeChange(nextRange) {
    rangeRef.current = nextRange
    setRange(nextRange)
    try {
      localStorage.setItem(ANALYTICS_RANGE_STORAGE_KEY, nextRange)
    } catch {
      return
    }
    loadAnalytics(nextRange)
  }

  function openCreateForm() {
    setSuccessMessage('')
    setActionError('')
    setFieldErrors({})
    setFormState({ mode: 'create', monitor: null, isLoading: false })
  }

  async function openEditForm(monitor) {
    setSuccessMessage('')
    setActionError('')
    setFieldErrors({})
    setFormState({ mode: 'edit', monitor: null, isLoading: true })

    try {
      const response = await getMonitor(monitor.id)
      setFormState({ mode: 'edit', monitor: response.data, isLoading: false })
    } catch (error) {
      setFormState(null)
      setActionError(messageFor(error, 'Unable to load the selected monitor.'))
    }
  }

  async function handleFormSubmit(values) {
    if (!formState || isSaving) {
      return
    }

    setIsSaving(true)
    setActionError('')
    setFieldErrors({})
    setSuccessMessage('')

    try {
      if (formState.mode === 'create') {
        await createMonitor(values)
        setFormState(null)
        setSuccessMessage('Monitor created.')
        await loadMonitors(0)
        scheduleAnalyticsRefresh()
      } else {
        await updateMonitor(formState.monitor.id, values)
        setFormState(null)
        setSuccessMessage('Monitor updated.')
        await loadMonitors(offsetRef.current)
        scheduleAnalyticsRefresh()
      }
    } catch (error) {
      setFieldErrors(getApiFieldErrors(error))
      setActionError(messageFor(error, 'Unable to save the monitor.'))
    } finally {
      setIsSaving(false)
    }
  }

  function requestDelete(monitor) {
    setSuccessMessage('')
    setActionError('')
    setDeleteTarget(monitor)
  }

  async function confirmDelete() {
    if (!deleteTarget || isDeleting) {
      return
    }

    const target = deleteTarget
    setIsDeleting(true)
    setSuccessMessage('')
    setActionError('')

    try {
      await deleteMonitor(target.id)
      setDeleteTarget(null)
      setSuccessMessage('Monitor deleted.')
      await loadMonitors(offsetRef.current)
      scheduleAnalyticsRefresh()
    } catch (error) {
      setDeleteTarget(null)
      setActionError(messageFor(error, 'Unable to delete the monitor.'))

      if (error?.response?.status === 404) {
        await loadMonitors(offsetRef.current)
      }
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <DashboardLayout>
      <PageHeader
        eyebrow="Monitor management"
        title="Monitors"
        description="Create and manage the APIs Averisq checks for you. This list contains only monitors owned by your account."
        actions={
          <button
            type="button"
            onClick={openCreateForm}
            className="rounded-lg bg-sky-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400"
          >
            New monitor
          </button>
        }
      />

      {!isLoading && !listError ? (
        <p className="mt-6 text-sm text-slate-400">
          Monitors: {total} of {ACCOUNT_LIMITS.monitors} used. Up to{' '}
          {ACCOUNT_LIMITS.activeMonitors} monitors can be active at once; pause a monitor to
          activate another.
        </p>
      ) : null}

      {actionError ? (
        <div className="mt-6">
          <Notice tone="error">{actionError}</Notice>
        </div>
      ) : null}

      {successMessage ? (
        <div className="mt-6">
          <Notice tone="success">{successMessage}</Notice>
        </div>
      ) : null}

      <section className="mt-8">
        {isLoading ? (
          <div
            role="status"
            aria-label="monitors"
            className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center text-sm text-slate-400"
          >
            Loading monitors...
          </div>
        ) : null}

        {!isLoading && listError ? (
          <div className="space-y-4">
            <Notice tone="error">{listError}</Notice>
            <button
              type="button"
              onClick={() => loadMonitors(offsetRef.current)}
              className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
            >
              Retry
            </button>
          </div>
        ) : null}

   {!isLoading && !listError && monitors.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-10 text-center">
            <div className="h-12 w-12 rounded-full border border-slate-800/50 mx-auto mb-4 flex items-center justify-center">
              <svg
                className="h-6 w-6 text-slate-500"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M3 3v2m6 14v2m6-8v2M7 7h.01M12 7h.01M17 7h.01M7 12h.01M12 12h.01M17 12h.01M7 17h.01M12 17h.01M17 17h.01M3 11l12 4l-3 9l-9-2v4h12v-4L3 11z" />
              </svg>
            </div>
            <h2 className="text-lg font-semibold text-slate-100">No monitors yet</h2>
            <p className="mt-2 text-sm text-slate-400">
              Use New monitor to add the first API you want Averisq to check.
            </p>
          </div>
        ) : null}

 {!isLoading && !listError && monitors.length > 0 ? (
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 mb-6">
            <MonitorCardList
              monitors={monitors}
              busyId={isDeleting ? deleteTarget?.id : null}
              onEdit={openEditForm}
              onDelete={requestDelete}
            />
            <MonitorPagination
              total={total}
              limit={PAGE_SIZE}
              offset={offset}
              isLoading={isLoading}
              onPrevious={() => loadMonitors(Math.max(0, offset - PAGE_SIZE))}
              onNext={() => loadMonitors(offset + PAGE_SIZE)}
            />
          </section>
        ) : null}
      </section>

      <AnalyticsSection
        analytics={analytics}
        isLoading={analyticsLoading}
        error={analyticsError}
        refreshError={refreshError}
        onRetry={() => {
          loadAnalytics(range)
          loadRecentChecks()
        }}
        range={range}
        onRangeChange={handleRangeChange}
        recentChecks={recentChecks}
        recentLoading={recentLoading}
        connectionStatus={connectionStatus}
      />

      {formState?.isLoading ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4">
          <p
            role="status"
            className="rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm text-slate-300"
          >
            Loading monitor...
          </p>
        </div>
      ) : null}

      {formState && !formState.isLoading ? (
        <MonitorForm
          key={formState.monitor?.id || 'create'}
          mode={formState.mode}
          title={formState.mode === 'create' ? 'Create monitor' : 'Edit monitor'}
          description={
            formState.mode === 'create'
              ? 'Add a name, URL, and check interval. The backend will confirm the monitor.'
              : 'Update the fields stored for this monitor.'
          }
          submitLabel={formState.mode === 'create' ? 'Create monitor' : 'Save changes'}
          initialValues={
            formState.mode === 'create'
              ? {
                  name: '',
                  url: '',
                  interval: '60',
                  method: MONITOR_DEFAULTS.method,
                  timeout_seconds: String(MONITOR_DEFAULTS.timeout_seconds),
                  expected_status_code: MONITOR_DEFAULTS.expected_status_code,
                  request_headers: MONITOR_DEFAULTS.request_headers,
                  request_body: MONITOR_DEFAULTS.request_body,
                  clear_request_body: false,
                  failure_threshold: String(MONITOR_DEFAULTS.failure_threshold),
                  recovery_threshold: String(MONITOR_DEFAULTS.recovery_threshold),
                }
              : {
                  name: formState.monitor.name,
                  url: formState.monitor.url,
                  interval: String(formState.monitor.interval),
                  method: formState.monitor.method ?? MONITOR_DEFAULTS.method,
                  timeout_seconds: String(
                    formState.monitor.timeout_seconds ?? MONITOR_DEFAULTS.timeout_seconds,
                  ),
                  expected_status_code:
                    formState.monitor.expected_status_code === null ||
                    formState.monitor.expected_status_code === undefined
                      ? ''
                      : String(formState.monitor.expected_status_code),
                  request_headers: JSON.stringify(
                    formState.monitor.request_headers ?? {},
                    null,
                    2,
                  ),
                  request_body: '',
                  clear_request_body: false,
                  has_request_body: Boolean(formState.monitor.has_request_body),
                  status: formState.monitor.status ?? 'active',
                  failure_threshold: String(
                    formState.monitor.failure_threshold ?? MONITOR_DEFAULTS.failure_threshold,
                  ),
                  recovery_threshold: String(
                    formState.monitor.recovery_threshold ?? MONITOR_DEFAULTS.recovery_threshold,
                  ),
                }
          }
          fieldErrors={fieldErrors}
          isSubmitting={isSaving}
          onSubmit={handleFormSubmit}
          onCancel={() => setFormState(null)}
        />
      ) : null}

      {deleteTarget ? (
        <DeleteConfirmationDialog
          monitor={deleteTarget}
          isDeleting={isDeleting}
          onCancel={() => setDeleteTarget(null)}
          onConfirm={confirmDelete}
        />
      ) : null}
    </DashboardLayout>
  )
}
