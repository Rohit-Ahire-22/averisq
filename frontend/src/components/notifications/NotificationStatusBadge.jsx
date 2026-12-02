import { formatNotificationDeliveryStatus, formatNotificationEventType } from '../../utils/notificationFormatters'

export default function NotificationStatusBadge({ eventType, deliveryStatus }) {
  const isOpen = eventType === 'INCIDENT_OPENED'
  const eventTone = isOpen
    ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
    : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span
        className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium ${eventTone}`}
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
