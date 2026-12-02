import { useCallback, useEffect, useRef, useState } from 'react'

import { getApiErrorMessage } from '../../api/axios'
import { getIncidentTimeline } from '../../api/incidents'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../common/PanelState'
import { formatOptional, formatTimestamp } from '../../utils/formatters'

function validateTimeline(data) {
  if (
    !data ||
    typeof data.incident_id !== 'string' ||
    !Array.isArray(data.events) ||
    typeof data.result_count !== 'number' ||
    typeof data.truncated !== 'boolean'
  ) {
    throw new Error('Unexpected incident timeline response.')
  }

  const invalidEvent = data.events.some(
    (event) =>
      !event ||
      typeof event.kind !== 'string' ||
      !['persisted', 'derived'].includes(event.source) ||
      typeof event.occurred_at !== 'string' ||
      typeof event.title !== 'string',
  )

  if (invalidEvent) {
    throw new Error('Unexpected incident timeline response.')
  }

  return data
}

export default function IncidentTimelinePanel({ incidentId, refreshKey }) {
  const [timeline, setTimeline] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const requestIdRef = useRef(0)

  const loadTimeline = useCallback(
    async ({ silent = false } = {}) => {
      const requestId = ++requestIdRef.current
      if (!silent) setIsLoading(true)
      setError('')

      try {
        const response = await getIncidentTimeline(incidentId)
        if (requestId !== requestIdRef.current) return
        setTimeline(validateTimeline(response.data))
      } catch (loadError) {
        if (requestId !== requestIdRef.current) return
        setError(getApiErrorMessage(loadError, 'Unable to load the incident timeline.'))
      } finally {
        if (requestId === requestIdRef.current && !silent) {
          setIsLoading(false)
        }
      }
    },
    [incidentId],
  )

  useEffect(() => {
    loadTimeline()

    return () => {
      requestIdRef.current += 1
    }
  }, [loadTimeline, refreshKey])

  return (
    <section aria-labelledby="incident-timeline-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="incident-timeline-heading" className="text-lg font-semibold text-slate-100">
          Investigation timeline
        </h2>
        <p className="text-xs text-slate-500">
          {timeline ? `${timeline.result_count} related checks` : 'Backend records and check context'}
        </p>
      </div>

      <div className="mt-4">
        {isLoading ? <LoadingPanel>Loading incident timeline...</LoadingPanel> : null}
        {!isLoading && error ? (
          <ErrorPanel onRetry={() => loadTimeline()}>{error}</ErrorPanel>
        ) : null}
        {!isLoading && !error && timeline && timeline.events.length === 0 ? (
          <EmptyPanel title="No timeline events">
            No persisted records or related checks were found for this incident.
          </EmptyPanel>
        ) : null}
        {!isLoading && !error && timeline && timeline.events.length > 0 ? (
          <>
            <ol className="space-y-6 border-l border-slate-800 pl-6">
              {timeline.events.map((event, index) => {
                const isPersisted = event.source === 'persisted'
                const isFailure = event.kind.includes('failed')

                return (
                  <li key={`${event.kind}-${event.result_id || event.occurred_at}-${index}`} className="relative">
                    <span
                      className={`absolute -left-[1.6rem] top-1.5 h-3 w-3 rounded-full border ${
                        isFailure
                          ? 'border-rose-400 bg-rose-400'
                          : isPersisted
                            ? 'border-sky-400 bg-sky-400'
                            : 'border-emerald-400 bg-emerald-400'
                      }`}
                    />
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <p className="text-sm font-medium text-slate-100">{event.title}</p>
                      <p className="text-xs text-slate-500">{formatTimestamp(event.occurred_at)}</p>
                    </div>
                    <p className="mt-1 text-xs uppercase tracking-wide text-slate-500">
                      {isPersisted ? 'Persisted record' : 'Derived from persisted checks'}
                    </p>
                    {event.description ? (
                      <p className="mt-1 break-words text-sm text-slate-300">{event.description}</p>
                    ) : null}
                    {event.status_code !== null && event.status_code !== undefined ? (
                      <p className="mt-1 text-xs text-slate-400">
                        Status {event.status_code}
                      </p>
                    ) : null}
                    {event.result_id ? (
                      <p className="mt-1 break-all text-xs text-slate-500">
                        Check {formatOptional(event.result_id)}
                      </p>
                    ) : null}
                  </li>
                )
              })}
            </ol>
            {timeline.truncated ? (
              <p className="mt-5 text-xs text-slate-400">
                Only the most recent 50 checks during this incident are shown.
              </p>
            ) : null}
          </>
        ) : null}
      </div>
    </section>
  )
}
