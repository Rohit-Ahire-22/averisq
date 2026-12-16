import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { getApiErrorMessage } from '../api/axios'
import { getIncident } from '../api/incidents'
import { getMonitor } from '../api/monitors'
import { ErrorPanel, LoadingPanel } from '../components/common/PanelState'
import PageHeader from '../components/common/PageHeader'
import IncidentStatusBadge from '../components/incidents/IncidentStatusBadge'
import IncidentTimelinePanel from '../components/incidents/IncidentTimelinePanel'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'
import DashboardLayout from '../layouts/DashboardLayout'
import { formatIncidentDuration, formatOptional, formatTimestamp } from '../utils/formatters'

const REALTIME_REFRESH_DEBOUNCE_MS = 250

function isNotFound(error) {
  return error?.response?.status === 404
}

function messageFor(error, fallback) {
  if (error instanceof Error && !error.response) return error.message || fallback
  return getApiErrorMessage(error, fallback)
}

function rememberBounded(set, value) {
  set.add(value)
  while (set.size > 200) {
    set.delete(set.values().next().value)
  }
}

function validateIncident(data) {
  if (!data || typeof data.id !== 'string' || typeof data.monitor_id !== 'string' || typeof data.status !== 'string' ||
    typeof data.opened_at !== 'string' || (data.resolved_at !== null && typeof data.resolved_at !== 'string') ||
    (data.failure_reason !== null && typeof data.failure_reason !== 'string')) {
    throw new Error('Unexpected incident response.')
  }
  return data
}

export default function IncidentDetail() {
  const { incidentId } = useParams()
  const [incident, setIncident] = useState(null)
  const [monitorName, setMonitorName] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [notFound, setNotFound] = useState(false)
  const [timelineRefreshKey, setTimelineRefreshKey] = useState(0)
  const requestIdRef = useRef(0)
  const monitorIdRef = useRef('')
  const refreshTimerRef = useRef(null)
  const seenEventIdsRef = useRef(new Set())
  const { subscribe } = useNotificationRealtime()

  const loadIncident = useCallback(async ({ silent = false } = {}) => {
    const requestId = ++requestIdRef.current
    if (!silent) setIsLoading(true)
    setError('')
    setNotFound(false)
    try {
      const response = await getIncident(incidentId)
      if (requestId !== requestIdRef.current) return
      const data = validateIncident(response.data)
      setIncident(data)
      monitorIdRef.current = data.monitor_id
      try {
        const monitorResponse = await getMonitor(data.monitor_id)
        if (requestId !== requestIdRef.current) return
        setMonitorName(monitorResponse.data?.name || '')
      } catch {
        if (requestId === requestIdRef.current) setMonitorName('')
      }
    } catch (err) {
      if (requestId !== requestIdRef.current) return
      if (isNotFound(err)) setNotFound(true)
      else setError(messageFor(err, 'Unable to load incident.'))
    } finally {
      if (requestId === requestIdRef.current && !silent) setIsLoading(false)
    }
  }, [incidentId])

  useEffect(() => {
    loadIncident()
    return () => {
      requestIdRef.current += 1
      if (refreshTimerRef.current !== null) {
        clearTimeout(refreshTimerRef.current)
        refreshTimerRef.current = null
      }
    }
  }, [loadIncident])

  useEffect(
    () =>
      subscribe((event) => {
        let eventId = null

        if (event?.type === 'sync') {
          eventId = null
        } else if (event?.type === 'incident-changed') {
          if ((event.incident?.incident_id || event.incident?.id) !== incidentId) return
          eventId = event.incident?.event_id
        } else if (event?.type === 'monitor-check') {
          if (event.check?.monitor_id !== monitorIdRef.current) return
          eventId = event.check?.event_id
        } else if (event?.type === 'monitor-health') {
          if (event.health?.monitor_id !== monitorIdRef.current) return
          eventId = event.health?.event_id
        } else {
          return
        }

        if (eventId) {
          if (seenEventIdsRef.current.has(eventId)) return
          rememberBounded(seenEventIdsRef.current, eventId)
        }

        if (refreshTimerRef.current !== null) {
          clearTimeout(refreshTimerRef.current)
        }
        refreshTimerRef.current = setTimeout(() => {
          refreshTimerRef.current = null
          loadIncident({ silent: true })
          setTimelineRefreshKey((key) => key + 1)
        }, REALTIME_REFRESH_DEBOUNCE_MS)
      }),
    [incidentId, loadIncident, subscribe],
  )

  if (notFound) {
    return (
      <DashboardLayout>
        <section className="mx-auto max-w-xl py-10 text-center">
          <p className="text-sm font-medium text-rose-400">404</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-slate-50">Incident not found</h1>
          <p className="mt-3 text-sm leading-6 text-slate-400">This incident may not exist or may not be available to your account.</p>
          <Link to="/incidents" className="mt-6 inline-block rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500">Back to incidents</Link>
        </section>
      </DashboardLayout>
    )
  }

  return (
    <DashboardLayout>
      <section>
        <Link to="/incidents" className="inline-flex items-center gap-2 text-sm font-medium text-sky-400 hover:text-sky-300 focus:outline-none focus:underline">
          <span aria-hidden="true">&larr;</span> Back to incidents
        </Link>
        <div className="mt-4">
          <PageHeader
            eyebrow="Incident detail"
            title="Incident details"
            description="Lifecycle information for this incident based on backend records."
            actions={
              incident ? <IncidentStatusBadge status={incident.status} /> : null
            }
          />
        </div>
      </section>

      <section className="mt-8">
        {isLoading ? <LoadingPanel>Loading incident...</LoadingPanel> : null}
        {!isLoading && error ? <ErrorPanel onRetry={loadIncident}>{error}</ErrorPanel> : null}
        {!isLoading && !error && incident ? (
          <div className="ui-card p-5 sm:p-6">
            <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Incident ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-slate-300">{incident.id}</dd>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Status</dt>
                <dd className="mt-1 text-sm font-medium text-slate-100">{incident.status === 'OPEN' ? 'Open' : 'Resolved'}</dd>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Monitor</dt>
                <dd className="mt-1 text-sm text-slate-200"><Link to={`/monitors/${incident.monitor_id}`} className="font-medium text-sky-400 hover:text-sky-300">{monitorName || incident.monitor_id}</Link></dd>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Duration</dt>
                <dd className="mt-1 text-sm font-medium tabular-nums text-slate-100">{formatIncidentDuration(incident.opened_at, incident.resolved_at)}</dd>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Opened at</dt>
                <dd className="mt-1 text-sm tabular-nums text-slate-200">{formatTimestamp(incident.opened_at)}</dd>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Resolved at</dt>
                <dd className="mt-1 text-sm tabular-nums text-slate-200">{formatTimestamp(incident.resolved_at)}</dd>
              </div>
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/45 p-3.5 sm:col-span-2 lg:col-span-3">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">Failure reason</dt>
                <dd className="mt-1 break-words text-sm text-slate-200">{formatOptional(incident.failure_reason)}</dd>
              </div>
            </dl>
          </div>
        ) : null}
      </section>

      {!isLoading && !error && incident ? (
        <section className="ui-card mt-6 p-5 sm:p-6">
          <IncidentTimelinePanel
            incidentId={incidentId}
            refreshKey={timelineRefreshKey}
          />
        </section>
      ) : null}
    </DashboardLayout>
  )
}
