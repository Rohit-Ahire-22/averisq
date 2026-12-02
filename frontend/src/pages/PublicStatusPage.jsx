import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'

import { getApiErrorMessage } from '../api/axios'
import { getPublicStatusPage } from '../api/statusPages'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../components/common/PanelState'
import {
  formatAvailability,
  formatHealth,
  formatIncidentStatus,
  formatLocalTimestamp,
} from '../utils/formatters'

const OVERALL_STATUS = {
  operational: { label: 'Operational', tone: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300', dot: 'bg-emerald-400' },
  degraded: { label: 'Degraded', tone: 'border-amber-500/40 bg-amber-500/10 text-amber-300', dot: 'bg-amber-400' },
  outage: { label: 'Outage', tone: 'border-rose-500/40 bg-rose-500/10 text-rose-300', dot: 'bg-rose-400' },
  paused: { label: 'Paused', tone: 'border-slate-600 bg-slate-800 text-slate-300', dot: 'bg-slate-400' },
  no_data: { label: 'No data', tone: 'border-slate-600 bg-slate-800 text-slate-300', dot: 'bg-slate-400' },
  no_monitors: { label: 'No monitors', tone: 'border-slate-600 bg-slate-800 text-slate-300', dot: 'bg-slate-400' },
}

const HEALTH_TONES = {
  healthy: { tone: 'text-emerald-300', dot: 'bg-emerald-400' },
  degraded: { tone: 'text-amber-300', dot: 'bg-amber-400' },
  unhealthy: { tone: 'text-rose-300', dot: 'bg-rose-400' },
  no_data: { tone: 'text-slate-400', dot: 'bg-slate-500' },
  paused: { tone: 'text-slate-400', dot: 'bg-slate-500' },
}

const TIMELINE_LABELS = {
  opened: 'Opened',
  resolved: 'Resolved',
  reopened: 'Reopened',
  updated: 'Updated',
  created: 'Created',
}

const REFRESH_INTERVAL_MS = 30_000

function timelineLabel(kind) {
  return TIMELINE_LABELS[kind] || 'Event'
}

function staleWarningText(isRefreshFailure) {
  return isRefreshFailure
    ? 'Information may be outdated; retrying automatically.'
    : 'Monitoring data may be out of date; checks are running behind schedule.'
}

function monitoringFreshness(monitors) {
  const checkedDates = monitors
    .map((monitor) => (monitor.last_check_at ? new Date(monitor.last_check_at) : null))
    .filter((date) => date && !Number.isNaN(date.getTime()))

  if (checkedDates.length === 0) return 'No check history yet'

  const times = checkedDates.map((date) => date.getTime())
  const newest = formatLocalTimestamp(new Date(Math.max(...times)))
  if (times.length === 1) return newest

  const oldest = formatLocalTimestamp(new Date(Math.min(...times)))
  return `Newest ${newest} · oldest ${oldest}`
}

function StatusBadge({ status }) {
  const value = OVERALL_STATUS[status] || {
    label: 'Status unavailable',
    tone: 'border-slate-600 bg-slate-800 text-slate-300',
    dot: 'bg-slate-400',
  }

  return (
    <span
      aria-label={`Overall status: ${value.label}`}
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm font-medium ${value.tone}`}
    >
      <span aria-hidden="true" className={`h-2 w-2 rounded-full ${value.dot}`} />
      {value.label}
    </span>
  )
}

function HealthIndicator({ health }) {
  const value = HEALTH_TONES[health] || HEALTH_TONES.no_data

  return (
    <span className={`inline-flex items-center gap-2 text-sm font-medium ${value.tone}`}>
      <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${value.dot}`} />
      {formatHealth(health)}
    </span>
  )
}

function PublicShell({ children }) {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:font-semibold focus:text-slate-950"
      >
        Skip to content
      </a>

      <header className="border-b border-slate-800 bg-slate-950/80 backdrop-blur">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-4 py-4 sm:px-6 lg:px-8">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-sky-500 font-bold text-slate-950">
            A
          </span>
          <span>
            <span className="block font-semibold tracking-tight text-slate-100">Averisq</span>
            <span className="block text-xs text-slate-500">Public status</span>
          </span>
        </div>
      </header>

      <main id="main-content" className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8">
        {children}
      </main>
    </div>
  )
}

function IncidentHistory({ incidents }) {
  if (incidents.length === 0) {
    return (
      <EmptyPanel title="No incidents">
        No incidents have been recorded for this status page.
      </EmptyPanel>
    )
  }

  return (
    <ul className="grid gap-4 lg:grid-cols-2">
      {incidents.map((incident, incidentIndex) => {
        const timeline = Array.isArray(incident.timeline) ? incident.timeline : []

        return (
          <li
            key={`${incident.monitor_name || 'monitor'}-${incident.opened_at || incidentIndex}`}
            className="ui-card p-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="ui-eyebrow">{formatIncidentStatus(incident.status)}</p>
                <h3 className="mt-2 break-words text-base font-semibold text-slate-100">
                  {incident.monitor_name || 'Unknown monitor'}
                </h3>
              </div>
              <span
                className={`rounded-full border px-2.5 py-1 text-xs font-medium ${
                  incident.status === 'OPEN'
                    ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
                    : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                }`}
              >
                {formatIncidentStatus(incident.status)}
              </span>
            </div>

            <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-slate-500">Opened</dt>
                <dd className="mt-1 text-slate-300">{formatLocalTimestamp(incident.opened_at)}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Resolved</dt>
                <dd className="mt-1 text-slate-300">
                  {incident.resolved_at ? formatLocalTimestamp(incident.resolved_at) : 'Still open'}
                </dd>
              </div>
            </dl>

            <div className="mt-5 border-t border-slate-800 pt-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Timeline
              </p>
              {timeline.length === 0 ? (
                <p className="ui-muted mt-2">No timeline events for this incident.</p>
              ) : (
                <ol className="mt-3 space-y-3 border-l border-slate-800 pl-4">
                  {timeline.map((event, eventIndex) => (
                    <li key={`${event.kind || 'event'}-${event.occurred_at || eventIndex}`} className="relative">
                      <span
                        aria-hidden="true"
                        className="absolute -left-[1.3rem] top-1.5 h-2 w-2 rounded-full bg-sky-400"
                      />
                      <div className="flex flex-wrap items-baseline justify-between gap-2">
                        <p className="text-sm font-medium text-slate-200">
                          {typeof event.title === 'string' ? event.title : 'Status update'}
                        </p>
                        <p className="text-xs text-slate-500">
                          {formatLocalTimestamp(event.occurred_at)}
                        </p>
                      </div>
                      <p className="mt-1 text-xs uppercase tracking-wide text-slate-500">
                        {timelineLabel(event.kind)}
                      </p>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function MonitorList({ monitors }) {
  if (monitors.length === 0) {
    return (
      <EmptyPanel title="No monitors selected">
        This status page does not include any monitors yet.
      </EmptyPanel>
    )
  }

  return (
    <ul className="grid gap-4 sm:grid-cols-2">
      {monitors.map((monitor, index) => (
        <li key={`${monitor.name || 'monitor'}-${index}`} className="ui-card p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h3 className="min-w-0 break-words text-base font-semibold text-slate-100">
              {monitor.name || 'Unknown monitor'}
            </h3>
            <HealthIndicator health={monitor.health} />
          </div>
          <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Last check</dt>
              <dd className="mt-1 text-slate-300">
                {formatLocalTimestamp(monitor.last_check_at, 'No check history yet')}
              </dd>
            </div>
            <div>
              <dt className="text-slate-500">Last successful check</dt>
              <dd className="mt-1 text-slate-300">
                {formatLocalTimestamp(monitor.last_successful_check_at, 'No successful check yet')}
              </dd>
            </div>
            {monitor.uptime_percentage !== null && monitor.uptime_percentage !== undefined ? (
              <div>
                <dt className="text-slate-500">Uptime</dt>
                <dd className="mt-1 text-slate-300">
                  {formatAvailability(monitor.uptime_percentage)}
                </dd>
              </div>
            ) : null}
            {monitor.insufficient_history ? (
              <div>
                <dt className="text-slate-500">History</dt>
                <dd className="mt-1 text-slate-300">Not enough check history yet</dd>
              </div>
            ) : null}
          </dl>
        </li>
      ))}
    </ul>
  )
}

export default function PublicStatusPage() {
  const { slug } = useParams()
  const [page, setPage] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [unavailable, setUnavailable] = useState(false)
  const [isStale, setIsStale] = useState(false)
  const requestIdRef = useRef(0)
  const abortControllerRef = useRef(null)
  const inFlightRef = useRef(false)
  const hasLoadedRef = useRef(false)
  const etagRef = useRef(null)

  const load = useCallback(
    async ({ background = false, replaceInFlight = false } = {}) => {
      if (inFlightRef.current) {
        if (!replaceInFlight) return
        requestIdRef.current += 1
        abortControllerRef.current?.abort()
        abortControllerRef.current = null
        inFlightRef.current = false
      }

      const requestId = ++requestIdRef.current
      const controller = new AbortController()
      abortControllerRef.current = controller
      inFlightRef.current = true

      if (!background) {
        setIsLoading(true)
        setError('')
        setUnavailable(false)
      }

      try {
        const response = await getPublicStatusPage(slug, {
          signal: controller.signal,
          etag: etagRef.current,
        })
        if (requestId !== requestIdRef.current) return
        setPage(response.data)
        etagRef.current = response.headers?.etag || null
        hasLoadedRef.current = true
        setIsStale(false)
      } catch (loadError) {
        if (requestId !== requestIdRef.current) return

        if (loadError?.response?.status === 304) {
          setIsStale(false)
          return
        }

        if (hasLoadedRef.current) {
          setIsStale(true)
          return
        }

        if (
          loadError?.response?.status === 404 &&
          loadError?.response?.data?.detail === 'Status page not found'
        ) {
          setPage(null)
          setUnavailable(true)
        } else {
          setError(getApiErrorMessage(loadError, 'Unable to load this status page.'))
        }
      } finally {
        if (requestId === requestIdRef.current) {
          inFlightRef.current = false
          abortControllerRef.current = null
          setIsLoading(false)
        }
      }
    },
    [slug],
  )

  useEffect(() => {
    let intervalId = null
    hasLoadedRef.current = false
    etagRef.current = null
    setIsStale(false)

    function startPolling() {
      if (intervalId !== null) return
      intervalId = window.setInterval(() => {
        if (!document.hidden) void load({ background: true })
      }, REFRESH_INTERVAL_MS)
    }

    function stopPolling() {
      if (intervalId === null) return
      window.clearInterval(intervalId)
      intervalId = null
    }

    function handleVisibilityChange() {
      if (document.hidden) {
        stopPolling()
        return
      }

      startPolling()
      void load({ background: hasLoadedRef.current, replaceInFlight: true })
    }

    void load()
    if (!document.hidden) startPolling()
    document.addEventListener('visibilitychange', handleVisibilityChange)

    return () => {
      stopPolling()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      abortControllerRef.current?.abort()
      abortControllerRef.current = null
      inFlightRef.current = false
      requestIdRef.current += 1
    }
  }, [load])

  let content = null

  if (isLoading) {
    content = <LoadingPanel>Loading status page...</LoadingPanel>
  } else if (unavailable) {
    content = (
      <section className="ui-card mx-auto max-w-xl p-8 text-center">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
          This status page is unavailable.
        </h1>
        <p className="ui-muted mt-3">
          The link may be incorrect, or this page may no longer be published.
        </p>
      </section>
    )
  } else if (error) {
    content = <ErrorPanel onRetry={load}>{error}</ErrorPanel>
  } else if (page) {
    const monitors = Array.isArray(page.monitors) ? page.monitors : []
    const incidents = Array.isArray(page.incidents) ? page.incidents : []
    const isFreshnessStale = page.is_stale === true
    const isRefreshStale = isStale && !isFreshnessStale

    content = (
      <div className="space-y-10">
        <header className="ui-card p-6 sm:p-8">
          <p className="ui-eyebrow">Service status</p>
          <div className="mt-4 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h1 className="text-3xl font-semibold tracking-tight text-slate-50 sm:text-4xl">
                {page.name}
              </h1>
              {page.description ? (
                <p className="ui-muted mt-3 max-w-2xl">{page.description}</p>
              ) : null}
              {isRefreshStale || isFreshnessStale ? (
                <p
                  role="status"
                  className="mt-4 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200"
                >
                  {staleWarningText(isRefreshStale)}
                </p>
              ) : null}
              {page.last_updated_at ? (
                <p className="mt-4 text-xs text-slate-500">
                  Page configuration updated {formatLocalTimestamp(page.last_updated_at)}
                </p>
              ) : null}
              <p className="mt-2 text-xs text-slate-500">
                Last monitoring check{' '}
                {formatLocalTimestamp(page.last_check_at, 'No check history yet')}
              </p>
              <p className="mt-2 text-xs text-slate-500">
                Monitoring checks {monitoringFreshness(monitors)}
              </p>
              {page.generated_at ? (
                <p className="mt-2 text-xs text-slate-500">
                  Status snapshot generated {formatLocalTimestamp(page.generated_at)}
                </p>
              ) : null}
            </div>
            <StatusBadge status={page.overall_status} />
          </div>
        </header>

        <section aria-labelledby="public-monitors-heading">
          <div className="mb-4">
            <h2 id="public-monitors-heading" className="text-2xl font-semibold tracking-tight text-slate-50">
              Monitors
            </h2>
            <p className="ui-muted mt-1">Current health for the monitors on this page.</p>
          </div>
          <MonitorList monitors={monitors} />
        </section>

        <section aria-labelledby="public-incidents-heading">
          <div className="mb-4">
            <h2 id="public-incidents-heading" className="text-2xl font-semibold tracking-tight text-slate-50">
              Incident history
            </h2>
            <p className="ui-muted mt-1">Recent incidents and their recorded updates.</p>
          </div>
          <IncidentHistory incidents={incidents} />
        </section>
      </div>
    )
  }

  return <PublicShell>{content}</PublicShell>
}
