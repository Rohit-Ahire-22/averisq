import { useCallback, useEffect, useRef, useState } from 'react'

import { getApiErrorMessage } from '../api/axios'
import {
  listNotifications,
  markAllNotificationsAsRead,
  markNotificationAsRead,
} from '../api/notifications'
import { useAuth } from '../context/AuthContext'
import {
  useNotificationRealtime,
} from '../context/NotificationRealtimeContext'
import { getStoredToken } from '../api/tokenStorage'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../components/common/PanelState'
import PageHeader from '../components/common/PageHeader'
import NotificationDetailPanel from '../components/notifications/NotificationDetailPanel'
import NotificationItem from '../components/notifications/NotificationItem'
import NotificationPagination from '../components/notifications/NotificationPagination'
import DashboardLayout from '../layouts/DashboardLayout'

const PAGE_SIZE = 10

function validateNotifications(data) {
  if (
    !data ||
    !Array.isArray(data.items) ||
    typeof data.total !== 'number' ||
    typeof data.limit !== 'number' ||
    typeof data.offset !== 'number'
  ) {
    throw new Error('Unexpected notifications response.')
  }

  const hasInvalidItem = data.items.some((item) =>
    !item ||
    typeof item.id !== 'string' ||
    typeof item.monitor_id !== 'string' ||
    typeof item.incident_id !== 'string' ||
    typeof item.event_type !== 'string' ||
    typeof item.created_at !== 'string' ||
    typeof item.monitor_name !== 'string' ||
    (item.failure_reason !== null && typeof item.failure_reason !== 'string') ||
    typeof item.is_read !== 'boolean' ||
    (item.read_at !== null && typeof item.read_at !== 'string'),
  )

  if (hasInvalidItem) {
    throw new Error('Unexpected notifications response.')
  }

  return data
}

export default function Notifications() {
  const { token } = useAuth()
  const {
    unreadCount,
    refreshUnreadCount,
    markReadLocally,
    markAllReadLocally,
    subscribe,
  } = useNotificationRealtime()
  const [notifications, setNotifications] = useState([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [eventTypeFilter, setEventTypeFilter] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [markingIds, setMarkingIds] = useState([])
  const [isMarkingAll, setIsMarkingAll] = useState(false)
  const requestIdRef = useRef(0)
  const actionRequestRef = useRef(0)
  const offsetRef = useRef(0)
  const eventTypeRef = useRef('')
  const mountedRef = useRef(true)
  const tokenRef = useRef(token)

  tokenRef.current = token

  const loadNotifications = useCallback(
    async (
      nextOffset = offsetRef.current,
      nextEventType = eventTypeRef.current,
      { silent = false } = {},
    ) => {
      const requestId = ++requestIdRef.current
      offsetRef.current = nextOffset
      eventTypeRef.current = nextEventType
      if (!silent) setIsLoading(true)
      setError('')

      try {
        const response = await listNotifications({
          limit: PAGE_SIZE,
          offset: nextOffset,
          eventType: nextEventType || undefined,
        })
        if (requestId !== requestIdRef.current || !mountedRef.current) return

        const data = validateNotifications(response.data)
        setNotifications(data.items)
        setTotal(data.total)
        setOffset(data.offset)
        offsetRef.current = data.offset
        setSelectedId((current) =>
          current && data.items.some((item) => item.id === current) ? current : null,
        )

        if (data.items.length === 0 && data.total > 0 && data.offset >= data.total) {
          const lastOffset = Math.max(0, Math.floor((data.total - 1) / PAGE_SIZE) * PAGE_SIZE)
          loadNotifications(lastOffset, nextEventType, { silent })
          return
        }
      } catch (err) {
        if (requestId !== requestIdRef.current || !mountedRef.current) return
        if (err?.message === 'Unexpected notifications response.') setError(err.message)
        else setError(getApiErrorMessage(err, 'Unable to load notifications.'))
      } finally {
        if (requestId === requestIdRef.current && mountedRef.current) setIsLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      requestIdRef.current += 1
    }
  }, [])

  useEffect(() => {
    loadNotifications(0, eventTypeFilter)
  }, [eventTypeFilter, loadNotifications])

  useEffect(
    () =>
      subscribe((event) => {
        if (
          event.type === 'sync' ||
          event.type === 'notification' ||
          event.type === 'notification-updated'
        ) {
          loadNotifications(offsetRef.current, eventTypeRef.current, { silent: true })
          return
        }

        if (event.type === 'read') {
          setNotifications((current) =>
            current.map((item) =>
              item.id === event.notificationId
                ? {
                    ...item,
                    read_at: event.readAt || new Date().toISOString(),
                    is_read: true,
                  }
                : item,
            ),
          )
          return
        }

        if (event.type === 'read-all') {
          const readAt = event.readAt || new Date().toISOString()
          setNotifications((current) =>
            current.map((item) =>
              item.is_read ? item : { ...item, read_at: readAt, is_read: true },
            ),
          )
        }
      }),
    [subscribe, loadNotifications],
  )

  async function handleMarkRead(notificationId) {
    const requestedToken = token
    const requestId = ++actionRequestRef.current
    setActionError('')
    setMarkingIds((current) =>
      current.includes(notificationId) ? current : [...current, notificationId],
    )

    try {
      const response = await markNotificationAsRead(notificationId)
      const updated = response.data
      if (
        typeof updated?.read_at !== 'string' ||
        updated?.is_read !== true
      ) {
        throw new Error('Unexpected notification response.')
      }

      if (
        !mountedRef.current ||
        requestId !== actionRequestRef.current ||
        tokenRef.current !== requestedToken ||
        getStoredToken() !== requestedToken
      ) {
        return
      }

      setNotifications((current) =>
        current.map((item) =>
          item.id === notificationId
            ? { ...item, read_at: updated.read_at, is_read: true }
            : item,
        ),
      )
      const count = await refreshUnreadCount()
      markReadLocally(notificationId, updated.read_at, count)
    } catch (err) {
      if (
        mountedRef.current &&
        requestId === actionRequestRef.current &&
        tokenRef.current === requestedToken
      ) {
        setActionError(getApiErrorMessage(err, 'Unable to mark notification as read.'))
      }
    } finally {
      if (mountedRef.current) {
        setMarkingIds((current) => current.filter((id) => id !== notificationId))
      }
    }
  }

  async function handleMarkAll() {
    const requestedToken = token
    const requestId = ++actionRequestRef.current
    const unreadIds = notifications
      .filter((item) => !item.is_read)
      .map((item) => item.id)

    setActionError('')
    setIsMarkingAll(true)

    try {
      await markAllNotificationsAsRead()
      if (
        !mountedRef.current ||
        requestId !== actionRequestRef.current ||
        tokenRef.current !== requestedToken ||
        getStoredToken() !== requestedToken
      ) {
        return
      }

      await loadNotifications(offsetRef.current, eventTypeRef.current, { silent: true })
      const count = await refreshUnreadCount()
      markAllReadLocally(unreadIds, count)
    } catch (err) {
      if (
        mountedRef.current &&
        requestId === actionRequestRef.current &&
        tokenRef.current === requestedToken
      ) {
        setActionError(getApiErrorMessage(err, 'Unable to mark all notifications as read.'))
      }
    } finally {
      if (mountedRef.current) setIsMarkingAll(false)
    }
  }

  const hasUnread = unreadCount > 0 || notifications.some((item) => !item.is_read)

  return (
    <DashboardLayout>
      <PageHeader
        eyebrow="Notification center"
        title="Notifications"
        description="Review incident notifications and delivery history across monitors you own."
        actions={
          <div className="flex flex-col gap-3 sm:items-end">
            {unreadCount > 0 ? (
              <p className="text-sm text-slate-300">
                <span className="font-semibold text-sky-300">{unreadCount}</span> unread
              </p>
            ) : null}
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={handleMarkAll}
                disabled={isMarkingAll || isLoading || !hasUnread}
                className="rounded-lg border border-slate-700 px-3 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500 disabled:cursor-not-allowed disabled:opacity-40"
              >
                {isMarkingAll ? 'Marking...' : 'Mark all as read'}
              </button>
              <label className="block shrink-0">
                <span className="sr-only">Filter by event type</span>
                <select
                  value={eventTypeFilter}
                  onChange={(event) => {
                    setEventTypeFilter(event.target.value)
                    setOffset(0)
                    offsetRef.current = 0
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2.5 text-sm text-slate-200 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/30"
                >
                  <option value="">All event types</option>
                  <option value="INCIDENT_OPENED">Incident opened</option>
                  <option value="INCIDENT_RESOLVED">Incident resolved</option>
                </select>
              </label>
            </div>
          </div>
        }
      />

      {actionError ? (
        <div className="mt-6">
          <ErrorPanel>{actionError}</ErrorPanel>
        </div>
      ) : null}

      <section className="mt-8">
        {isLoading ? <LoadingPanel>Loading notifications...</LoadingPanel> : null}
        {!isLoading && error ? (
          <ErrorPanel onRetry={() => loadNotifications(offsetRef.current, eventTypeRef.current)}>
            {error}
          </ErrorPanel>
        ) : null}
        {!isLoading && !error && notifications.length === 0 ? (
          <EmptyPanel title="No notifications found">
            {eventTypeFilter
              ? 'No notifications match the selected event type.'
              : 'Notifications will appear here when incidents open or resolve.'}
          </EmptyPanel>
        ) : null}
        {!isLoading && !error && notifications.length > 0 ? (
          <>
            <ul className="space-y-4">
              {notifications.map((notification) => (
                <li key={notification.id}>
                  <NotificationItem
                    notification={notification}
                    onViewDetails={(id) => setSelectedId((current) => (current === id ? null : id))}
                    onMarkRead={handleMarkRead}
                    isMarking={markingIds.includes(notification.id)}
                  />
                  {selectedId === notification.id ? (
                    <NotificationDetailPanel notificationId={notification.id} />
                  ) : null}
                </li>
              ))}
            </ul>
            <NotificationPagination
              total={total}
              limit={PAGE_SIZE}
              offset={offset}
              isLoading={isLoading}
              onPrevious={() => loadNotifications(Math.max(0, offset - PAGE_SIZE), eventTypeFilter)}
              onNext={() => loadNotifications(offset + PAGE_SIZE, eventTypeFilter)}
            />
          </>
        ) : null}
      </section>
    </DashboardLayout>
  )
}
