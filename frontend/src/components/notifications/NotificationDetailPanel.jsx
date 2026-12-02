import { useCallback, useEffect, useRef, useState } from 'react'

import { getApiErrorMessage } from '../../api/axios'
import { getNotification } from '../../api/notifications'
import { formatOptional, formatTimestamp } from '../../utils/formatters'
import { formatNotificationMessage } from '../../utils/notificationFormatters'
import { ErrorPanel, LoadingPanel } from '../common/PanelState'
import { DeliveryStatusBadge } from './NotificationStatusBadge'

function validateDetail(data) {
  if (
    !data ||
    typeof data.id !== 'string' ||
    typeof data.monitor_id !== 'string' ||
    typeof data.incident_id !== 'string' ||
    typeof data.event_type !== 'string' ||
    typeof data.created_at !== 'string' ||
    typeof data.monitor_name !== 'string' ||
    (data.failure_reason !== null && typeof data.failure_reason !== 'string') ||
    !Array.isArray(data.deliveries)
  ) {
    throw new Error('Unexpected notification response.')
  }

  const hasInvalidDelivery = data.deliveries.some((delivery) =>
    !delivery ||
    typeof delivery.id !== 'string' ||
    typeof delivery.provider !== 'string' ||
    typeof delivery.status !== 'string' ||
    typeof delivery.attempt_count !== 'number' ||
    typeof delivery.created_at !== 'string' ||
    typeof delivery.updated_at !== 'string' ||
    (delivery.delivered_at !== null && typeof delivery.delivered_at !== 'string') ||
    (delivery.next_retry_at !== null && typeof delivery.next_retry_at !== 'string') ||
    (delivery.last_error !== null && typeof delivery.last_error !== 'string') ||
    (delivery.provider_reference !== null && typeof delivery.provider_reference !== 'string'),
  )

  if (hasInvalidDelivery) {
    throw new Error('Unexpected notification response.')
  }

  return data
}

export default function NotificationDetailPanel({ notificationId }) {
  const [detail, setDetail] = useState(null)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const requestIdRef = useRef(0)

  const loadDetail = useCallback(async () => {
    const requestId = ++requestIdRef.current
    setIsLoading(true)
    setError('')
    setDetail(null)

    try {
      const response = await getNotification(notificationId)
      if (requestId !== requestIdRef.current) return
      setDetail(validateDetail(response.data))
    } catch (err) {
      if (requestId !== requestIdRef.current) return
      if (err?.response?.status === 404) setError('This notification is no longer available.')
      else setError(getApiErrorMessage(err, 'Unable to load notification details.'))
    } finally {
      if (requestId === requestIdRef.current) setIsLoading(false)
    }
  }, [notificationId])

  useEffect(() => {
    loadDetail()
    return () => {
      requestIdRef.current += 1
    }
  }, [loadDetail])

  return (
    <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/50 p-4">
      <h3 className="text-sm font-semibold text-slate-100">Delivery history</h3>
      {!isLoading && !error && detail ? (
        <p className="mt-2 text-sm leading-6 text-slate-200">
          {formatNotificationMessage(detail)}
        </p>
      ) : null}
      {isLoading ? <div className="mt-3"><LoadingPanel>Loading notification details...</LoadingPanel></div> : null}
      {!isLoading && error ? <div className="mt-3"><ErrorPanel onRetry={loadDetail}>{error}</ErrorPanel></div> : null}
      {!isLoading && !error && detail ? (
        <ul className="mt-4 space-y-3">
          {detail.deliveries.length === 0 ? (
            <li className="text-sm text-slate-400">No delivery records available.</li>
          ) : (
            detail.deliveries.map((delivery) => (
              <li key={delivery.id} className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-medium text-slate-100">Provider: {formatOptional(delivery.provider)}</p>
                  <DeliveryStatusBadge status={delivery.status} />
                </div>
                <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Attempts</dt>
                    <dd className="mt-1 text-slate-200">{delivery.attempt_count}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Created</dt>
                    <dd className="mt-1 text-slate-200">{formatTimestamp(delivery.created_at)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Updated</dt>
                    <dd className="mt-1 text-slate-200">{formatTimestamp(delivery.updated_at)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Delivered</dt>
                    <dd className="mt-1 text-slate-200">{formatTimestamp(delivery.delivered_at)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Next retry</dt>
                    <dd className="mt-1 text-slate-200">{formatTimestamp(delivery.next_retry_at)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Provider reference</dt>
                    <dd className="mt-1 break-all text-slate-200">{formatOptional(delivery.provider_reference)}</dd>
                  </div>
                  {delivery.last_error ? (
                    <div className="sm:col-span-2">
                      <dt className="text-xs uppercase tracking-wide text-slate-500">Last error</dt>
                      <dd className="mt-1 break-words text-slate-200">{delivery.last_error}</dd>
                    </div>
                  ) : null}
                </dl>
              </li>
            ))
          )}
        </ul>
      ) : null}
    </div>
  )
}
