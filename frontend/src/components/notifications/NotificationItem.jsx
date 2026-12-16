import { Link } from 'react-router-dom'

import { formatOptional, formatTimestamp } from '../../utils/formatters'
import { formatNotificationMessage } from '../../utils/notificationFormatters'
import NotificationStatusBadge from './NotificationStatusBadge'

export default function NotificationItem({
  notification,
  onViewDetails,
  onMarkRead,
  isMarking = false,
}) {
  const isRead = notification.is_read === true
  const isIncidentOpened = notification.event_type === 'INCIDENT_OPENED'
  const isCritical = isIncidentOpened && !isRead
  const prefersReducedMotion =
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
      : false

  return (
    <article
      aria-label={`Notification ${notification.id}`}
      className={`rounded-xl border p-4 sm:p-5 transition-colors ${
        isRead
          ? 'bg-slate-900/40'
          : isCritical
            ? 'bg-rose-500/10 border-rose-500/20 ring-rose-500/20'
            : 'bg-slate-900/80 border-sky-500/20'
      }${!prefersReducedMotion ? ' hover:bg-slate-900/90 transition-colors' : ''}`}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <NotificationStatusBadge eventType={notification.event_type} />
            <span
              aria-label={isRead ? 'Read notification' : 'Unread notification'}
              className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium ${
                isRead
                  ? 'border-slate-700 bg-slate-800 text-slate-400'
                  : 'border-sky-500/40 bg-sky-500/10 text-sky-300'
              }`}
            >
              {isRead ? 'Read' : 'Unread'}
            </span>
          </div>

          <p className="text-sm font-medium leading-6 text-slate-100">
            {formatNotificationMessage(notification)}
          </p>

          <dl className="grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Monitor</dt>
              <dd className="mt-1 text-sm text-slate-200">
                <Link
                  to={`/monitors/${notification.monitor_id}`}
                  className="text-sky-400 hover:text-sky-300 focus:outline-none focus:underline"
                >
                  {formatOptional(notification.monitor_name)}
                </Link>
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Happened at</dt>
              <dd className="mt-1 text-sm text-slate-200">{formatTimestamp(notification.created_at)}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-xs uppercase tracking-wide text-slate-500">Related incident</dt>
              <dd className="mt-1 text-sm text-slate-200">
                <Link
                  to={`/incidents/${notification.incident_id}`}
                  className="text-sky-400 hover:text-sky-300 focus:outline-none focus:underline"
                  aria-label={`View incident ${notification.incident_id}`}
                >
                  View incident details
                </Link>
              </dd>
            </div>
            {notification.failure_reason ? (
              <div className="sm:col-span-2">
                <dt className="text-xs uppercase tracking-wide text-slate-500">Failure reason</dt>
                <dd className="mt-1 break-words text-sm text-slate-200">{notification.failure_reason}</dd>
              </div>
            ) : null}
          </dl>
        </div>

        <div className="flex shrink-0 flex-col gap-2 sm:items-end">
          {!isRead && onMarkRead ? (
            <button
              type="button"
              onClick={() => onMarkRead(notification.id)}
              disabled={isMarking}
              className="rounded-lg border border-sky-500/50 px-3 py-2 text-sm font-medium text-sky-300 transition hover:bg-sky-500/10 focus:outline-none focus:ring-2 focus:ring-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
              aria-label={`Mark notification ${notification.id} as read`}
            >
              {isMarking ? 'Marking...' : 'Mark as read'}
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => onViewDetails(notification.id)}
            className="rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
            aria-label={`View notification details ${notification.id}`}
          >
            View details
          </button>
        </div>
      </div>
    </article>
  )
}
