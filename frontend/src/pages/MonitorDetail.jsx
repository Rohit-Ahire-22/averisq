import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { getMonitorAnalytics } from '../api/analytics'
import { getApiErrorMessage } from '../api/axios'
import { getMonitorIncidents } from '../api/incidents'
import { getMonitorResults, getMonitorStatistics } from '../api/monitorResults'
import { getMonitor, setMonitorStatus } from '../api/monitors'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../components/common/PanelState'
import PageHeader from '../components/common/PageHeader'
import AnalyticsSection from '../components/analytics/AnalyticsSection'
import IncidentListItem from '../components/incidents/IncidentListItem'
import IncidentPagination from '../components/incidents/IncidentPagination'
import MonitorInfoCard from '../components/monitors/MonitorInfoCard'
import MonitorStatistics from '../components/monitors/MonitorStatistics'
import ResultHistory from '../components/monitors/ResultHistory'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'
import DashboardLayout from '../layouts/DashboardLayout'

const PAGE_SIZE = 10
const INCIDENT_PAGE_SIZE = 5
const REALTIME_REFRESH_DEBOUNCE_MS = 250
const MAX_SEEN_EVENT_IDS = 200
const RESULT_FILTER_DEFAULTS = { outcome: 'all', status_class: '', range: 'all' }
const RANGE_DURATIONS_MS = {
  '24h': 24 * 60 * 60 * 1000,
  '7d': 7 * 24 * 60 * 60 * 1000,
  '30d': 30 * 24 * 60 * 60 * 1000,
}

function isNotFound(error) {
  return error?.response?.status === 404
}

function messageFor(error, fallback) {
  if (error instanceof Error && !error.response) {
    return error.message || fallback
  }

  return getApiErrorMessage(error, fallback)
}

function rememberBounded(set, value) {
  set.add(value)
  while (set.size > MAX_SEEN_EVENT_IDS) {
    set.delete(set.values().next().value)
  }
}

function buildResultFilterParams(filters) {
  const params = {}

  if (filters.outcome === 'success') params.isSuccess = true
  if (filters.outcome === 'failed') params.isSuccess = false
  if (filters.status_class) params.statusClass = filters.status_class

  const duration = RANGE_DURATIONS_MS[filters.range]
  if (duration) {
    params.checkedAfter = new Date(Date.now() - duration).toISOString()
  }

  return params
}

function buildResultParams(offset, filters) {
  return { limit: PAGE_SIZE, offset, ...buildResultFilterParams(filters) }
}

function validateMonitor(data) {
  if (
    !data ||
    typeof data.id !== 'string' ||
    typeof data.name !== 'string' ||
    typeof data.url !== 'string' ||
    typeof data.interval !== 'number' ||
    !Number.isFinite(data.interval) ||
    typeof data.status !== 'string' ||
    typeof data.failure_threshold !== 'number' ||
    !Number.isFinite(data.failure_threshold) ||
    typeof data.recovery_threshold !== 'number' ||
    !Number.isFinite(data.recovery_threshold)
  ) {
    throw new Error('Unexpected monitor response.')
  }

  return data
}

function validateStatistics(data) {
  const numericFields = [
    'total_checks',
    'successful_checks',
    'failed_checks',
    'success_rate_percentage',
  ]

  if (!data || typeof data !== 'object') {
    throw new Error('Unexpected statistics response.')
  }

  const hasInvalidNumber = numericFields.some(
    (field) => typeof data[field] !== 'number' || !Number.isFinite(data[field]),
  )

  if (
    hasInvalidNumber ||
    (data.average_response_time_ms !== null &&
      (typeof data.average_response_time_ms !== 'number' ||
        !Number.isFinite(data.average_response_time_ms)))
  ) {
    throw new Error('Unexpected statistics response.')
  }

  return data
}

function validateResults(data) {
  if (
    !data ||
    !Array.isArray(data.items) ||
    typeof data.total !== 'number' ||
    !Number.isFinite(data.total) ||
    typeof data.limit !== 'number' ||
    !Number.isFinite(data.limit) ||
    typeof data.offset !== 'number' ||
    !Number.isFinite(data.offset)
  ) {
    throw new Error('Unexpected monitoring history response.')
  }

  const hasInvalidItem = data.items.some(
    (item) =>
      !item ||
      typeof item.id !== 'string' ||
      typeof item.monitor_id !== 'string' ||
      typeof item.checked_at !== 'string' ||
      typeof item.response_time_ms !== 'number' ||
      !Number.isFinite(item.response_time_ms) ||
      typeof item.is_success !== 'boolean' ||
      (item.status_code !== null && typeof item.status_code !== 'number') ||
      (item.error_message !== null && typeof item.error_message !== 'string'),
  )

  if (hasInvalidItem) {
    throw new Error('Unexpected monitoring history response.')
  }

  return data
}

function validateIncidents(data) {
  if (
    !data ||
    !Array.isArray(data.items) ||
    typeof data.total !== 'number' ||
    !Number.isFinite(data.total) ||
    typeof data.limit !== 'number' ||
    !Number.isFinite(data.limit) ||
    typeof data.offset !== 'number' ||
    !Number.isFinite(data.offset)
  ) {
    throw new Error('Unexpected incidents response.')
  }

  const hasInvalidItem = data.items.some(
    (item) =>
      !item ||
      typeof item.id !== 'string' ||
      typeof item.monitor_id !== 'string' ||
      typeof item.status !== 'string' ||
      typeof item.opened_at !== 'string' ||
      (item.resolved_at !== null && typeof item.resolved_at !== 'string') ||
      (item.failure_reason !== null && typeof item.failure_reason !== 'string'),
  )

  if (hasInvalidItem) {
    throw new Error('Unexpected incidents response.')
  }

  return data
}

function validateAnalytics(data) {
  const numericKpis = [
    'total_checks',
    'successful_checks',
    'failed_checks',
    'success_rate_percentage',
    'failure_rate_percentage',
  ]

  if (
    !data ||
    typeof data !== 'object' ||
    !data.kpis ||
    !Array.isArray(data.series) ||
    !Array.isArray(data.recent_checks) ||
    (!Array.isArray(data.monitors) && !data.monitor)
  ) {
    throw new Error('Unexpected monitor analytics response.')
  }

  const hasInvalidKpi = numericKpis.some(
    (field) => typeof data.kpis[field] !== 'number' || !Number.isFinite(data.kpis[field]),
  )

  if (hasInvalidKpi) {
    throw new Error('Unexpected monitor analytics response.')
  }

  return data
}

export default function MonitorDetail() {
  const { monitorId } = useParams()

  const [monitor, setMonitor] = useState(null)
  const [monitorLoading, setMonitorLoading] = useState(true)
  const [monitorError, setMonitorError] = useState('')
  const [statistics, setStatistics] = useState(null)
  const [statisticsLoading, setStatisticsLoading] = useState(true)
  const [statisticsError, setStatisticsError] = useState('')
  const [results, setResults] = useState([])
  const [resultsTotal, setResultsTotal] = useState(0)
  const [resultsLimit, setResultsLimit] = useState(PAGE_SIZE)
  const [resultsOffset, setResultsOffset] = useState(0)
  const [resultsLoading, setResultsLoading] = useState(true)
  const [resultsError, setResultsError] = useState('')
  const [resultFilters, setResultFilters] = useState(RESULT_FILTER_DEFAULTS)
  const [statusUpdating, setStatusUpdating] = useState(false)
  const [statusError, setStatusError] = useState('')
  const [incidents, setIncidents] = useState([])
  const [incidentsTotal, setIncidentsTotal] = useState(0)
  const [incidentsLimit, setIncidentsLimit] = useState(INCIDENT_PAGE_SIZE)
  const [incidentsOffset, setIncidentsOffset] = useState(0)
  const [incidentsLoading, setIncidentsLoading] = useState(true)
  const [incidentsError, setIncidentsError] = useState('')
  const [analytics, setAnalytics] = useState(null)
  const [analyticsLoading, setAnalyticsLoading] = useState(true)
  const [analyticsError, setAnalyticsError] = useState('')
  const [analyticsRange, setAnalyticsRange] = useState('24h')
  const [notFound, setNotFound] = useState(false)

  const pageRequestIdRef = useRef(0)
  const analyticsRequestIdRef = useRef(0)
  const resultsRequestIdRef = useRef(0)
  const resultsLoadingRef = useRef(false)
  const incidentsRequestIdRef = useRef(0)
  const incidentsLoadingRef = useRef(false)
  const resultsOffsetRef = useRef(0)
  const resultFiltersRef = useRef(RESULT_FILTER_DEFAULTS)
  const incidentsOffsetRef = useRef(0)
  const refreshTimerRef = useRef(null)
  const pendingRefreshRef = useRef({})
  const seenEventIdsRef = useRef(new Set())
  const { subscribe, connectionStatus } = useNotificationRealtime()

  const loadMonitor = useCallback(
    async (requestId, { silent = false } = {}) => {
      if (!silent) setMonitorLoading(true)
      setMonitorError('')

      try {
        const response = await getMonitor(monitorId)

        if (requestId !== pageRequestIdRef.current) {
          return
        }

        setMonitor(validateMonitor(response.data))
      } catch (error) {
        if (requestId !== pageRequestIdRef.current) {
          return
        }

        if (isNotFound(error)) {
          setNotFound(true)
          return
        }

        setMonitorError(messageFor(error, 'Unable to load the monitor.'))
      } finally {
        if (requestId === pageRequestIdRef.current && !silent) {
          setMonitorLoading(false)
        }
      }
    },
    [monitorId],
  )

  const loadStatistics = useCallback(
    async (requestId, { silent = false } = {}) => {
      if (!silent) setStatisticsLoading(true)
      setStatisticsError('')

      try {
        const response = await getMonitorStatistics(monitorId)

        if (requestId !== pageRequestIdRef.current) {
          return
        }

        setStatistics(validateStatistics(response.data))
      } catch (error) {
        if (requestId !== pageRequestIdRef.current) {
          return
        }

        if (isNotFound(error)) {
          setNotFound(true)
          return
        }

        setStatisticsError(messageFor(error, 'Unable to load statistics.'))
      } finally {
        if (requestId === pageRequestIdRef.current && !silent) {
          setStatisticsLoading(false)
        }
      }
    },
    [monitorId],
  )

  const loadResults = useCallback(
    async (
      nextOffset,
      { silent = false, filters: overrideFilters, force = false } = {},
    ) => {
      if (resultsLoadingRef.current && !force) {
        return
      }

      const activeFilters = overrideFilters ?? resultFiltersRef.current

      const pageRequestId = pageRequestIdRef.current
      const requestId = ++resultsRequestIdRef.current
      resultsLoadingRef.current = true
      if (!silent) setResultsLoading(true)
      setResultsError('')
      let followUpOffset = null

      try {
        const response = await getMonitorResults(
          monitorId,
          buildResultParams(nextOffset, activeFilters),
        )

        if (
          pageRequestId !== pageRequestIdRef.current ||
          requestId !== resultsRequestIdRef.current
        ) {
          return
        }

        const data = validateResults(response.data)
        setResults(data.items)
        setResultsTotal(data.total)
        setResultsLimit(data.limit)
        setResultsOffset(data.offset)
        resultsOffsetRef.current = data.offset

        if (data.items.length === 0 && data.total > 0 && data.offset >= data.total) {
          followUpOffset =
            Math.max(0, Math.floor((data.total - 1) / data.limit) * data.limit)
        }
      } catch (error) {
        if (
          pageRequestId !== pageRequestIdRef.current ||
          requestId !== resultsRequestIdRef.current
        ) {
          return
        }

        if (isNotFound(error)) {
          setNotFound(true)
          return
        }

        setResultsError(messageFor(error, 'Unable to load monitoring history.'))
      } finally {
        if (
          pageRequestId === pageRequestIdRef.current &&
          requestId === resultsRequestIdRef.current
        ) {
          resultsLoadingRef.current = false
          if (!silent) setResultsLoading(false)
        }
      }

      if (followUpOffset !== null && pageRequestId === pageRequestIdRef.current) {
        await loadResults(followUpOffset, { silent })
      }
    },
    [monitorId],
  )

  const loadIncidents = useCallback(
    async (nextOffset, { silent = false } = {}) => {
      if (incidentsLoadingRef.current) {
        return
      }

      const pageRequestId = pageRequestIdRef.current
      const requestId = ++incidentsRequestIdRef.current
      incidentsLoadingRef.current = true
      if (!silent) setIncidentsLoading(true)
      setIncidentsError('')
      let followUpOffset = null

      try {
        const response = await getMonitorIncidents(monitorId, {
          limit: INCIDENT_PAGE_SIZE,
          offset: nextOffset,
        })

        if (
          pageRequestId !== pageRequestIdRef.current ||
          requestId !== incidentsRequestIdRef.current
        ) {
          return
        }

        const data = validateIncidents(response.data)
        setIncidents(data.items)
        setIncidentsTotal(data.total)
        setIncidentsLimit(data.limit)
        setIncidentsOffset(data.offset)
        incidentsOffsetRef.current = data.offset

        if (data.items.length === 0 && data.total > 0 && data.offset >= data.total) {
          followUpOffset =
            Math.max(0, Math.floor((data.total - 1) / data.limit) * data.limit)
        }
      } catch (error) {
        if (
          pageRequestId !== pageRequestIdRef.current ||
          requestId !== incidentsRequestIdRef.current
        ) {
          return
        }

        if (isNotFound(error)) {
          setNotFound(true)
          return
        }

        setIncidentsError(messageFor(error, 'Unable to load incidents.'))
      } finally {
        if (
          pageRequestId === pageRequestIdRef.current &&
          requestId === incidentsRequestIdRef.current
        ) {
          incidentsLoadingRef.current = false
          if (!silent) setIncidentsLoading(false)
        }
      }

      if (followUpOffset !== null && pageRequestId === pageRequestIdRef.current) {
        await loadIncidents(followUpOffset, { silent })
      }
    },
    [monitorId],
  )

  const loadAnalytics = useCallback(
    async ({ silent = false } = {}) => {
      const requestId = ++analyticsRequestIdRef.current
      if (!silent) setAnalyticsLoading(true)
      setAnalyticsError('')

      try {
        const response = await getMonitorAnalytics(monitorId, analyticsRange)

        if (requestId !== analyticsRequestIdRef.current) {
          return
        }

        setAnalytics(validateAnalytics(response.data))
      } catch (error) {
        if (requestId !== analyticsRequestIdRef.current) {
          return
        }

        if (isNotFound(error)) {
          setNotFound(true)
          return
        }

        setAnalyticsError(messageFor(error, 'Unable to load monitor analytics.'))
      } finally {
        if (requestId === analyticsRequestIdRef.current && !silent) {
          setAnalyticsLoading(false)
        }
      }
    },
    [monitorId, analyticsRange],
  )

  const handleFiltersChange = useCallback(
    (nextFilters) => {
      resultFiltersRef.current = nextFilters
      setResultFilters(nextFilters)
      resultsOffsetRef.current = 0
      setResultsOffset(0)
      loadResults(0, { filters: nextFilters, force: true })
    },
    [loadResults],
  )

  const handleStatusToggle = useCallback(async () => {
    if (!monitor || statusUpdating) {
      return
    }

    const nextStatus = monitor.status === 'active' ? 'paused' : 'active'
    setStatusUpdating(true)
    setStatusError('')

    try {
      await setMonitorStatus(monitorId, nextStatus)
      await loadMonitor(pageRequestIdRef.current, { silent: true })
    } catch (error) {
      setStatusError(messageFor(error, 'Unable to update the monitor state.'))
    } finally {
      setStatusUpdating(false)
    }
  }, [loadMonitor, monitor, monitorId, statusUpdating])

  const scheduleDetailRefresh = useCallback(
    ({ resetHistory = false, resetIncidents = false, reconcile = false } = {}) => {
      pendingRefreshRef.current = {
        resetHistory: pendingRefreshRef.current.resetHistory || resetHistory,
        resetIncidents: pendingRefreshRef.current.resetIncidents || resetIncidents,
        reconcile: pendingRefreshRef.current.reconcile || reconcile,
      }

      if (refreshTimerRef.current !== null) {
        clearTimeout(refreshTimerRef.current)
      }

      refreshTimerRef.current = setTimeout(() => {
        refreshTimerRef.current = null
        const pending = pendingRefreshRef.current
        pendingRefreshRef.current = {}
        const requestId = pageRequestIdRef.current
        loadMonitor(requestId, { silent: true })
        loadStatistics(requestId, { silent: true })
        loadAnalytics({ silent: true })
        loadResults(
          pending.resetHistory ? 0 : resultsOffsetRef.current,
          { silent: true },
        )
        loadIncidents(
          pending.resetIncidents ? 0 : incidentsOffsetRef.current,
          { silent: true },
        )
      }, REALTIME_REFRESH_DEBOUNCE_MS)
    },
    [loadAnalytics, loadIncidents, loadMonitor, loadResults, loadStatistics],
  )

  useEffect(() => {
    const requestId = ++pageRequestIdRef.current
    analyticsRequestIdRef.current += 1
    resultsRequestIdRef.current += 1
    resultsLoadingRef.current = false
    incidentsRequestIdRef.current += 1
    incidentsLoadingRef.current = false
    resultsOffsetRef.current = 0
    incidentsOffsetRef.current = 0
    seenEventIdsRef.current.clear()
    if (refreshTimerRef.current !== null) {
      clearTimeout(refreshTimerRef.current)
      refreshTimerRef.current = null
    }
    pendingRefreshRef.current = {}

    setMonitor(null)
    setMonitorLoading(true)
    setMonitorError('')
    setStatistics(null)
    setStatisticsLoading(true)
    setStatisticsError('')
    setResults([])
    setResultsTotal(0)
    setResultsLimit(PAGE_SIZE)
    setResultsOffset(0)
    setResultsLoading(true)
    setResultsError('')
    resultFiltersRef.current = RESULT_FILTER_DEFAULTS
    setResultFilters(RESULT_FILTER_DEFAULTS)
    setStatusError('')
    setStatusUpdating(false)
    setIncidents([])
    setIncidentsTotal(0)
    setIncidentsLimit(INCIDENT_PAGE_SIZE)
    setIncidentsOffset(0)
    setIncidentsLoading(true)
    setIncidentsError('')
    setNotFound(false)

    loadMonitor(requestId)
    loadStatistics(requestId)
    loadResults(0)
    loadIncidents(0)

    return () => {
      pageRequestIdRef.current += 1
      analyticsRequestIdRef.current += 1
      resultsRequestIdRef.current += 1
      resultsLoadingRef.current = false
      incidentsRequestIdRef.current += 1
      incidentsLoadingRef.current = false
      if (refreshTimerRef.current !== null) {
        clearTimeout(refreshTimerRef.current)
        refreshTimerRef.current = null
      }
      pendingRefreshRef.current = {}
    }
  }, [monitorId, loadMonitor, loadStatistics, loadResults, loadIncidents])

  useEffect(() => {
    setAnalytics(null)
    setAnalyticsError('')
    loadAnalytics()

    return () => {
      analyticsRequestIdRef.current += 1
    }
  }, [loadAnalytics])

  useEffect(
    () =>
      subscribe((event) => {
        if (event?.type === 'sync') {
          scheduleDetailRefresh({ reconcile: true })
          return
        }

        if (event?.type === 'monitor-config') {
          if ((event.monitor?.monitor_id || event.monitor?.id) !== monitorId) return
          const eventId = event.monitor.event_id
          if (eventId) {
            if (seenEventIdsRef.current.has(eventId)) return
            rememberBounded(seenEventIdsRef.current, eventId)
          }
          scheduleDetailRefresh({ resetHistory: true, resetIncidents: true })
          return
        }

        if (event?.type === 'monitor-health') {
          if (event.health?.monitor_id !== monitorId) return
          const eventId = event.health.event_id
          if (eventId) {
            if (seenEventIdsRef.current.has(eventId)) return
            rememberBounded(seenEventIdsRef.current, eventId)
          }
          scheduleDetailRefresh()
          return
        }

        if (event?.type === 'incident-changed') {
          if (event.incident?.monitor_id !== monitorId) return
          const eventId = event.incident.event_id
          if (eventId) {
            if (seenEventIdsRef.current.has(eventId)) return
            rememberBounded(seenEventIdsRef.current, eventId)
          }
          scheduleDetailRefresh({ resetIncidents: true })
          return
        }

        if (event?.type !== 'monitor-check') return
        if (event.check?.monitor_id !== monitorId) return
        const eventId = event.check?.event_id
        if (eventId) {
          if (seenEventIdsRef.current.has(eventId)) return
          rememberBounded(seenEventIdsRef.current, eventId)
        }
        scheduleDetailRefresh({ resetHistory: true })
      }),
    [monitorId, scheduleDetailRefresh, subscribe],
  )

  if (notFound) {
    return (
      <DashboardLayout>
        <section className="mx-auto max-w-xl py-10 text-center">
          <p className="text-sm font-medium text-rose-400">404</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-50">
            Monitor not found
          </h1>
          <p className="mt-3 text-sm leading-6 text-slate-400">
            This monitor may have been deleted or may not be available to your account.
          </p>
          <Link
            to="/dashboard"
            className="mt-6 inline-block rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
          >
            Back to dashboard
          </Link>
        </section>
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout>
      <section>
        <Link
          to="/dashboard"
          className="inline-flex items-center gap-2 text-sm font-medium text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:underline"
        >
          <span aria-hidden="true">←</span>
          Back to dashboard
        </Link>
        <div className="mt-4">
          <PageHeader
            eyebrow="Monitor detail"
            title="Monitor details"
            description="Configuration, recorded metrics, and recent checks for this monitor."
            actions={
              !monitorLoading && !monitorError && monitor ? (
                <button
                  type="button"
                  onClick={handleStatusToggle}
                  disabled={statusUpdating}
                  className="btn-secondary disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {statusUpdating
                    ? 'Updating...'
                    : monitor.status === 'active'
                      ? 'Pause monitoring'
                      : 'Resume monitoring'}
                </button>
              ) : null
            }
          />
        </div>
      </section>

      <section className="mt-6">
        {monitorLoading ? <LoadingPanel>Loading monitor...</LoadingPanel> : null}

        {!monitorLoading && monitorError ? (
          <ErrorPanel onRetry={() => loadMonitor(pageRequestIdRef.current)}>
            {monitorError}
          </ErrorPanel>
        ) : null}

        {statusError ? (
          <div className="mb-4">
            <ErrorPanel>{statusError}</ErrorPanel>
          </div>
        ) : null}

        {!monitorLoading && !monitorError && monitor ? (
          <MonitorInfoCard monitor={monitor} />
        ) : null}
      </section>

      <AnalyticsSection
        analytics={analytics}
        isLoading={analyticsLoading}
        error={analyticsError}
        onRetry={() => loadAnalytics()}
        range={analyticsRange}
        onRangeChange={setAnalyticsRange}
        scope="monitor"
        connectionStatus={connectionStatus}
      />

      <div className="mt-10">
        <MonitorStatistics
          statistics={statistics}
          isLoading={statisticsLoading}
          error={statisticsError}
          onRetry={() => loadStatistics(pageRequestIdRef.current)}
        />
      </div>

      <div className="mt-10 grid gap-8 xl:grid-cols-12 xl:items-start">
        <div className="xl:col-span-7">
          <ResultHistory
            monitorId={monitorId}
            results={results}
            total={resultsTotal}
            limit={resultsLimit}
            offset={resultsOffset}
            isLoading={resultsLoading}
            error={resultsError}
            filters={resultFilters}
            onFiltersChange={handleFiltersChange}
            onRetry={() => loadResults(resultsOffset)}
            onPrevious={() => loadResults(Math.max(0, resultsOffset - resultsLimit))}
            onNext={() => loadResults(resultsOffset + resultsLimit)}
          />
        </div>

        <section aria-labelledby="monitor-incidents-heading" className="xl:col-span-5">
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <p className="ui-eyebrow">Reliability log</p>
              <h2 id="monitor-incidents-heading" className="mt-1 text-xl font-semibold tracking-tight text-slate-50">
                Incidents
              </h2>
              <p className="mt-1 text-xs text-slate-400">Incident lifecycle for this monitor.</p>
            </div>
            <Link
              to="/incidents"
              className="text-sm font-medium text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:underline"
            >
              View all incidents
            </Link>
          </div>

          {incidentsLoading ? <LoadingPanel>Loading incidents...</LoadingPanel> : null}
          {!incidentsLoading && incidentsError ? (
            <ErrorPanel onRetry={() => loadIncidents(incidentsOffset)}>{incidentsError}</ErrorPanel>
          ) : null}
          {!incidentsLoading && !incidentsError && incidents.length === 0 ? (
            <EmptyPanel title="No incidents recorded">This monitor has no recorded incidents.</EmptyPanel>
          ) : null}
          {!incidentsLoading && !incidentsError && incidents.length > 0 ? (
            <>
              <ul className="space-y-3">
                {incidents.map((incident) => (
                  <IncidentListItem key={incident.id} incident={incident} monitorName={monitor?.name} />
                ))}
              </ul>
              <IncidentPagination
                total={incidentsTotal}
                limit={incidentsLimit}
                offset={incidentsOffset}
                isLoading={incidentsLoading}
                onPrevious={() => loadIncidents(Math.max(0, incidentsOffset - incidentsLimit))}
                onNext={() => loadIncidents(incidentsOffset + incidentsLimit)}
              />
            </>
          ) : null}
        </section>
      </div>
    </DashboardLayout>
  )
}
