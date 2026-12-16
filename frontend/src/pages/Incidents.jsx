import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { getApiErrorMessage } from '../api/axios'
import { listIncidents } from '../api/incidents'
import { listMonitors } from '../api/monitors'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../components/common/PanelState'
import PageHeader from '../components/common/PageHeader'
import IncidentListItem from '../components/incidents/IncidentListItem'

import IncidentPagination from '../components/incidents/IncidentPagination'
import { useNotificationRealtime } from '../context/NotificationRealtimeContext'
import DashboardLayout from '../layouts/DashboardLayout'

const PAGE_SIZE = 10
const REALTIME_REFRESH_DEBOUNCE_MS = 250
const MAX_SEEN_EVENT_IDS = 200

function isNotFound(error) {
  return error?.response?.status === 404
}

function messageFor(error, fallback) {
  return getApiErrorMessage(error, fallback)
}

function rememberBounded(set, value) {
  set.add(value)
  while (set.size > MAX_SEEN_EVENT_IDS) {
    set.delete(set.values().next().value)
  }
}

function validateIncidents(data) {
  if (!data || !Array.isArray(data.items) || typeof data.total !== 'number' || typeof data.limit !== 'number' || typeof data.offset !== 'number') {
    throw new Error('Unexpected incidents response.')
  }
  const bad = data.items.some((item) =>
    !item || typeof item.id !== 'string' || typeof item.monitor_id !== 'string' || typeof item.status !== 'string' ||
    typeof item.opened_at !== 'string' || (item.resolved_at !== null && typeof item.resolved_at !== 'string') ||
    (item.failure_reason !== null && typeof item.failure_reason !== 'string')
  )
  if (bad) throw new Error('Unexpected incidents response.')
  return data
}

export default function Incidents() {
  const [incidents, setIncidents] = useState([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [statusFilter, setStatusFilter] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [monitorNames, setMonitorNames] = useState({})
  const requestIdRef = useRef(0)
  const offsetRef = useRef(0)
  const statusFilterRef = useRef('')
  const refreshTimerRef = useRef(null)
  const seenEventIdsRef = useRef(new Set())
  const { subscribe } = useNotificationRealtime()

  const loadMonitorNames = useCallback(async (items) => {
    const ids = [...new Set(items.map((i) => i.monitor_id))]
    if (ids.length === 0) return
    try {
      const response = await listMonitors({ limit: 100, offset: 0 })
      const map = {}
      for (const m of response.data?.items || []) map[m.id] = m.name
      setMonitorNames((prev) => ({ ...prev, ...map }))
    } catch {
      // Monitor names are optional enrichment; incident list remains usable.
    }
  }, [])

  const loadIncidents = useCallback(async (nextOffset = offsetRef.current, nextStatus = statusFilter, { silent = false } = {}) => {
    const requestId = ++requestIdRef.current
    offsetRef.current = nextOffset
    statusFilterRef.current = nextStatus
    if (!silent) setIsLoading(true)
    setError('')
    try {
      const response = await listIncidents({
        limit: PAGE_SIZE,
        offset: nextOffset,
        status: nextStatus || undefined,
      })
      if (requestId !== requestIdRef.current) return
      const data = validateIncidents(response.data)
      setIncidents(data.items)
      setTotal(data.total)
      setOffset(data.offset)
      offsetRef.current = data.offset
      if (data.items.length === 0 && data.total > 0 && data.offset >= data.total) {
        const lastOffset = Math.max(0, Math.floor((data.total - 1) / PAGE_SIZE) * PAGE_SIZE)
        loadIncidents(lastOffset, nextStatus, { silent })
        return
      }
      loadMonitorNames(data.items)
    } catch (err) {
      if (requestId !== requestIdRef.current) return
      if (isNotFound(err)) setError('Incidents could not be found.')
      else setError(messageFor(err, 'Unable to load incidents.'))
    } finally {
      if (requestId === requestIdRef.current && !silent) setIsLoading(false)
    }
  }, [loadMonitorNames, statusFilter])

  useEffect(() => {
    loadIncidents(0, statusFilter)
    return () => {
      if (refreshTimerRef.current !== null) {
        clearTimeout(refreshTimerRef.current)
        refreshTimerRef.current = null
      }
    }
  }, [statusFilter]) // eslint-disable-line react-hooks/exhaustive-deps

  const scheduleIncidentRefresh = useCallback((resetOffset = false) => {
    if (refreshTimerRef.current !== null) {
      clearTimeout(refreshTimerRef.current)
    }
    refreshTimerRef.current = setTimeout(() => {
      refreshTimerRef.current = null
      loadIncidents(
        resetOffset ? 0 : offsetRef.current,
        statusFilterRef.current,
        { silent: true },
      )
    }, REALTIME_REFRESH_DEBOUNCE_MS)
  }, [loadIncidents])

  useEffect(
    () =>
      subscribe((event) => {
        if (event?.type === 'sync') {
          scheduleIncidentRefresh(false)
          return
        }

        if (event?.type === 'monitor-config') {
          scheduleIncidentRefresh(false)
          return
        }

        if (event?.type !== 'incident-changed') return
        const eventId = event.incident?.event_id
        if (eventId) {
          if (seenEventIdsRef.current.has(eventId)) return
          rememberBounded(seenEventIdsRef.current, eventId)
        }
        scheduleIncidentRefresh(true)
      }),
    [scheduleIncidentRefresh, subscribe],
  )

  const statusOptions = useMemo(() => ([
    { value: '', label: 'All statuses' },
    { value: 'OPEN', label: 'Open', tone: 'rose' },
    { value: 'RESOLVED', label: 'Resolved', tone: 'emerald' },
  ]), [])

  return (
    <DashboardLayout>
      <PageHeader
        eyebrow="Incident management"
        title="Incidents"
        description="Track open and resolved reliability incidents across monitors you own."
        actions={
          <label className="block shrink-0">
            <span className="sr-only">Filter by status</span>
            <select
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setOffset(0); offsetRef.current = 0 }}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2.5 text-sm text-slate-200 focus:border-sky-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500/30"
            >
              {statusOptions.map((opt) => <option key={opt.value || 'all'} value={opt.value}>{opt.label}</option>)}
            </select>
          </label>
        }
      />

      <section className="mt-8">
        {isLoading ? <LoadingPanel>Loading incidents...</LoadingPanel> : null}
        {!isLoading && error ? <ErrorPanel onRetry={() => loadIncidents(offsetRef.current, statusFilter)}>{error}</ErrorPanel> : null}
        {!isLoading && !error && incidents.length === 0 ? (
          <EmptyPanel title="No incidents found">
            {statusFilter ? 'No incidents match the selected status filter.' : 'Incidents will appear here when monitor checks trigger the incident lifecycle.'}
          </EmptyPanel>
        ) : null}
        {!isLoading && !error && incidents.length > 0 ? (
          <>
            <ul className="space-y-4">
              {incidents.map((incident) => (
                <IncidentListItem key={incident.id} incident={incident} monitorName={monitorNames[incident.monitor_id]} />
              ))}
            </ul>
            <IncidentPagination
              total={total}
              limit={PAGE_SIZE}
              offset={offset}
              isLoading={isLoading}
              onPrevious={() => loadIncidents(Math.max(0, offset - PAGE_SIZE), statusFilter)}
              onNext={() => loadIncidents(offset + PAGE_SIZE, statusFilter)}
            />
          </>
        ) : null}
      </section>
    </DashboardLayout>
  )
}
