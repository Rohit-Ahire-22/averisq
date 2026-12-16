import { formatNotificationDeliveryStatus, formatNotificationEventType } from '../../utils/notificationFormatters'

// Inline SVG icons for notification event types
const eventIcons = {
  INCIDENT_OPENED: {
    path: 'M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9',
    color: 'rose-400',
    title: 'Incident opened',
  },
  INCIDENT_RESOLVED: {
    path: 'M13.73 21a2 2 0 0 1-3.46 0',
    color: 'emerald-400',
    title: 'Incident resolved',
  },
  default: {
    path: 'M4 38 H128',
    color: 'slate-500',
    title: 'Notification',
  },
}

export default function NotificationStatusBadge({ eventType, deliveryStatus }) {
  const eventInfo = eventIcons[eventType] || eventIcons.default
  const isOpen = eventType === 'INCIDENT_OPENED'

  return (
    <div className="flex flex-wrap items-center gap-2">
      <svg
        aria-hidden="true"
        className={`h-3.5 w-3.5 shrink-0 ${isOpen ? 'text-rose-400' : 'text-emerald-400'}`}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        title={eventInfo.title}
      >
        <path d={eventInfo.path} />
      </svg>
      <span
        className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium ${isOpen ? 'border-rose-500/40 bg-rose-500/10 text-rose-300' : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'}`}
        aria-label={`Notification event: ${formatNotificationEventType(eventType)}`}
      >
        {formatNotificationEventType(eventType)}
      </span>
      {deliveryStatus ? (
        <DeliveryStatusBadge status={deliveryStatus} />
      ) : null}
    </div>
  )
}

export function DeliveryStatusBadge({ status }) {
  const normalized = String(status || '').toUpperCase()
  const tone =
    normalized === 'DELIVERED'
      ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
      : normalized === 'FAILED' || normalized === 'PERMANENT_FAILED'
        ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
        : normalized === 'PROCESSING'
          ? 'border-sky-500/40 bg-sky-500/10 text-sky-300'
          : 'border-slate-600 bg-slate-800 text-slate-300'

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium ${tone}`}
      aria-label={`Delivery status: ${formatNotificationDeliveryStatus(status)}`}
    >
      {formatNotificationDeliveryStatus(status)}
    </span>
  )
}
