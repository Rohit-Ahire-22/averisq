import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { useAuth } from './AuthContext'
import { useNotificationRealtime } from './NotificationRealtimeContext'
import {
  formatNotificationDetails,
  formatNotificationEventType,
  formatNotificationMessage,
  formatNotificationTimestamp,
} from '../utils/notificationFormatters'
import { notificationDebug } from '../utils/notificationDebug'

const TOAST_DURATION_MS = 7000
const MAX_VISIBLE_TOASTS = 4
const PUBLIC_PATHS = new Set(['/login', '/register'])
const TOAST_VARIANTS = {
  opened: {
    article:
      'border-rose-500/40 bg-gradient-to-br from-rose-950/95 via-slate-900/95 to-slate-900/95 shadow-rose-950/50',
    icon: 'bg-rose-500/15 text-rose-300 ring-rose-500/30',
    eyebrow: 'text-rose-300',
    detail: 'border-rose-500/20 bg-rose-500/10 text-rose-100',
    detailLabel: 'text-rose-300/80',
    timestamp: 'text-rose-200/70',
    link: 'border-rose-400/40 text-rose-100 hover:border-rose-300/70 hover:bg-rose-500/10 focus-visible:ring-rose-400',
    iconPath: 'M12 8v5m0 3h.01M10.3 3.9 2.7 17a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
  },
  resolved: {
    article:
      'border-emerald-500/40 bg-gradient-to-br from-emerald-950/95 via-slate-900/95 to-slate-900/95 shadow-emerald-950/50',
    icon: 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/30',
    eyebrow: 'text-emerald-300',
    detail: 'border-emerald-500/20 bg-emerald-500/10 text-emerald-100',
    detailLabel: 'text-emerald-300/80',
    timestamp: 'text-emerald-200/70',
    link: 'border-emerald-400/40 text-emerald-100 hover:border-emerald-300/70 hover:bg-emerald-500/10 focus-visible:ring-emerald-400',
    iconPath: 'm5 13 4 4L19 7',
  },
  default: {
    article:
      'border-sky-500/40 bg-gradient-to-br from-sky-950/95 via-slate-900/95 to-slate-900/95 shadow-sky-950/50',
    icon: 'bg-sky-500/15 text-sky-300 ring-sky-500/30',
    eyebrow: 'text-sky-300',
    detail: 'border-sky-500/20 bg-sky-500/10 text-sky-100',
    detailLabel: 'text-sky-300/80',
    timestamp: 'text-sky-200/70',
    link: 'border-sky-400/40 text-sky-100 hover:border-sky-300/70 hover:bg-sky-500/10 focus-visible:ring-sky-400',
    iconPath: 'M12 8v5m0 3h.01M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z',
  },
}

function toastVariant(eventType) {
  if (eventType === 'INCIDENT_OPENED') return TOAST_VARIANTS.opened
  if (eventType === 'INCIDENT_RESOLVED') return TOAST_VARIANTS.resolved
  return TOAST_VARIANTS.default
}

function isPublicPath(pathname) {
  return (
    PUBLIC_PATHS.has(pathname) ||
    pathname.startsWith('/oauth/') ||
    pathname.startsWith('/status/')
  )
}

function NotificationToastViewport({ toasts, onDismiss }) {
  useEffect(() => {
    toasts.forEach((toast) => {
      notificationDebug('toast_rendered', {
        notificationId: toast.notificationId,
        eventType: toast.notification.event_type,
      })
    })
  }, [toasts])

  if (toasts.length === 0) return null

  return (
    <div
      aria-label="Live notifications"
      className="pointer-events-none fixed top-4 right-4 z-40 flex w-[min(26rem,calc(100vw-2rem))] flex-col gap-3 sm:top-6 sm:right-6"
    >
      {toasts.map((toast) => {
        const notification = toast.notification
        const variant = toastVariant(notification.event_type)
        const titleId = `notification-toast-title-${toast.key}`
        const details = formatNotificationDetails(notification)
        const timestampLabel =
          notification.event_type === 'INCIDENT_OPENED'
            ? 'Opened'
            : notification.event_type === 'INCIDENT_RESOLVED'
              ? 'Resolved'
              : 'Received'
        const timestamp = formatNotificationTimestamp(
          notification.created_at,
          timestampLabel,
        )

        return (
          <article
            key={toast.key}
            role="status"
            aria-live="polite"
            aria-atomic="true"
            aria-labelledby={titleId}
            className={`pointer-events-auto rounded-2xl border p-4 shadow-xl backdrop-blur-sm transition duration-200 motion-reduce:transition-none ${variant.article}`}
          >
            <div className="flex items-start gap-3">
              <span
                aria-hidden="true"
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ring-1 ${variant.icon}`}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  className="h-4 w-4"
                >
                  <path d={variant.iconPath} />
                </svg>
              </span>
              <div className="min-w-0 flex-1">
                <h2
                  id={titleId}
                  className={`text-xs font-bold uppercase tracking-[0.16em] ${variant.eyebrow}`}
                >
                  {formatNotificationEventType(notification.event_type)}
                </h2>
                <p className="mt-2 break-words text-sm font-medium leading-6 text-slate-50">
                  {formatNotificationMessage(notification)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onDismiss(toast.key, 'manual')}
                aria-label={`Dismiss notification ${notification.id}`}
                className="shrink-0 rounded-lg px-2 py-1 text-slate-400 transition hover:bg-white/10 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-300 motion-reduce:transition-none"
              >
                ×
              </button>
            </div>
            {details.length > 0 && (
              <dl className="mt-3 flex flex-wrap gap-2">
                {details.map((detail) => (
                  <div
                    key={detail.label}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs ${variant.detail}`}
                  >
                    <dt className={`font-medium uppercase tracking-wide ${variant.detailLabel}`}>
                      {detail.label}
                    </dt>
                    <dd className="mt-0.5 font-semibold text-slate-50">{detail.value}</dd>
                  </div>
                ))}
              </dl>
            )}
            {timestamp && <p className={`mt-3 text-xs ${variant.timestamp}`}>{timestamp}</p>}
            <div className="mt-3 flex items-center justify-between gap-3">
              <Link
                to={`/incidents/${notification.incident_id}`}
                onClick={() => onDismiss(toast.key, 'navigation')}
                className={`inline-flex rounded-lg border px-3 py-1.5 text-xs font-semibold transition focus-visible:outline-none focus-visible:ring-2 motion-reduce:transition-none ${variant.link}`}
              >
                View incident
              </Link>
            </div>
          </article>
        )
      })}
    </div>
  )
}

export function NotificationToastProvider({ children }) {
  const { token, isAuthenticated } = useAuth()
  const location = useLocation()
  const { subscribe } = useNotificationRealtime()
  const canToast =
    Boolean(token) && isAuthenticated && !isPublicPath(location.pathname)
  const canToastRef = useRef(canToast)

  const [toasts, setToasts] = useState([])
  const nextKeyRef = useRef(0)
  const timersRef = useRef(new Map())

  canToastRef.current = canToast

  const clearToasts = useCallback(() => {
    timersRef.current.forEach((timer) => clearTimeout(timer))
    timersRef.current.clear()
    notificationDebug('toasts_cleared', { reason: 'unavailable' })
    setToasts([])
  }, [])

  const dismiss = useCallback((key, reason = 'manual') => {
    const timer = timersRef.current.get(key)
    if (timer) clearTimeout(timer)
    timersRef.current.delete(key)
    notificationDebug('toast_dismissed', { toastKey: key, reason })
    setToasts((current) => current.filter((toast) => toast.key !== key))
  }, [])

  useEffect(() => {
    if (!canToast) clearToasts()
  }, [canToast, clearToasts])

  useEffect(
    () =>
      subscribe((event) => {
        if (event.type !== 'notification' || !canToastRef.current) return
        const notification = event.notification
        if (!notification || typeof notification.id !== 'string') return

        notificationDebug('toast_event_received', {
          notificationId: notification.id,
          eventType: notification.event_type,
        })

        setToasts((current) => {
          if (current.some((toast) => toast.notificationId === notification.id)) {
            notificationDebug('toast_deduplicated', {
              notificationId: notification.id,
            })
            return current
          }

          nextKeyRef.current += 1
          notificationDebug('toast_accepted', {
            notificationId: notification.id,
            toastKey: nextKeyRef.current,
          })
          const next = [
            ...current,
            {
              key: nextKeyRef.current,
              notificationId: notification.id,
              notification,
            },
          ]
          return next.length > MAX_VISIBLE_TOASTS
            ? next.slice(next.length - MAX_VISIBLE_TOASTS)
            : next
        })
      }),
    [subscribe],
  )

  useEffect(() => {
    const activeKeys = new Set(toasts.map((toast) => toast.key))
    timersRef.current.forEach((timer, key) => {
      if (activeKeys.has(key)) return
      clearTimeout(timer)
      timersRef.current.delete(key)
    })

    toasts.forEach((toast) => {
      if (timersRef.current.has(toast.key)) return
      timersRef.current.set(
        toast.key,
        setTimeout(() => dismiss(toast.key, 'timeout'), TOAST_DURATION_MS),
      )
    })
  }, [toasts, dismiss])

  useEffect(
    () => () => {
      timersRef.current.forEach((timer) => clearTimeout(timer))
      timersRef.current.clear()
    },
    [],
  )

  return (
    <>
      {children}
      <NotificationToastViewport toasts={toasts} onDismiss={dismiss} />
    </>
  )
}
