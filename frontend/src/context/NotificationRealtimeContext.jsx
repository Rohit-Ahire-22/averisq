import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { useLocation } from 'react-router-dom'

import { AUTH_UNAUTHORIZED_EVENT } from '../api/axios'
import { getUnreadCount } from '../api/notifications'
import {
  INCIDENT_OPENED_MESSAGE,
  INCIDENT_RESOLVED_MESSAGE,
  INCIDENT_UPDATED_MESSAGE,
  MONITOR_CHECK_CREATED_MESSAGE,
  MONITOR_CREATED_MESSAGE,
  MONITOR_DELETED_MESSAGE,
  MONITOR_HEALTH_CHANGED_MESSAGE,
  MONITOR_UPDATED_MESSAGE,
  NOTIFICATIONS_READ_ALL_MESSAGE,
  NOTIFICATION_CREATED_MESSAGE,
  NOTIFICATION_READ_MESSAGE,
  NOTIFICATION_UPDATED_MESSAGE,
  NotificationWebSocketClient,
  REALTIME_EVENT_TYPES,
} from '../api/notificationsWebSocket'
import { getStoredToken, getTokenAccountKey } from '../api/tokenStorage'
import { notificationDebug } from '../utils/notificationDebug'
import { useAuth } from './AuthContext'

const NotificationRealtimeContext = createContext(null)
const PUBLIC_PATHS = new Set(['/login', '/register'])
const CROSS_TAB_CHANNEL_NAME = 'averisq-notifications'
const CROSS_TAB_STORAGE_KEY = 'averisq_notification_sync'
const MAX_SEEN_IDS = 500
const REALTIME_EVENT_TYPE_SET = new Set(REALTIME_EVENT_TYPES)

function isPublicPath(pathname) {
  return (
    PUBLIC_PATHS.has(pathname) ||
    pathname.startsWith('/oauth/') ||
    pathname.startsWith('/status/')
  )
}

function addBounded(set, value) {
  set.add(value)
  while (set.size > MAX_SEEN_IDS) {
    const oldest = set.values().next().value
    set.delete(oldest)
  }
}

function isValidCount(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

export function NotificationRealtimeProvider({ children }) {
  const { token, isAuthenticated, isRestoring } = useAuth()
  const location = useLocation()
  const canConnect =
    isAuthenticated && !isRestoring && !isPublicPath(location.pathname)
  const accountKey = useMemo(() => getTokenAccountKey(token), [token])

  const [unreadCount, setUnreadCount] = useState(0)
  const [syncVersion, setSyncVersion] = useState(0)
  const [connectionStatus, setConnectionStatus] = useState('idle')
  const listenersRef = useRef(new Set())
  const clientRef = useRef(null)
  const tokenRef = useRef(token)
  const accountKeyRef = useRef(accountKey)
  const countRequestRef = useRef(0)
  const seenNotificationIdsRef = useRef(new Set())
  const seenReadKeysRef = useRef(new Set())
  const seenRealtimeIdsRef = useRef(new Set())
  const channelRef = useRef(null)

  tokenRef.current = token
  accountKeyRef.current = accountKey

  const refreshUnreadCount = useCallback(async () => {
    const requestedToken = tokenRef.current
    if (!requestedToken || getStoredToken() !== requestedToken) return null

    const requestId = ++countRequestRef.current
    try {
      const response = await getUnreadCount()
      const value = response?.data?.unread_count
      if (!isValidCount(value)) return null

      if (
        requestId === countRequestRef.current &&
        tokenRef.current === requestedToken &&
        getStoredToken() === requestedToken
      ) {
        setUnreadCount(value)
        return value
      }
      return null
    } catch {
      return null
    }
  }, [])

  const applyUnreadCount = useCallback((value) => {
    if (!isValidCount(value)) return
    countRequestRef.current += 1
    setUnreadCount(value)
  }, [])

  const emit = useCallback((event) => {
    listenersRef.current.forEach((listener) => {
      try {
        listener(event)
      } catch {
        return
      }
    })
  }, [])

  const subscribe = useCallback((listener) => {
    listenersRef.current.add(listener)
    return () => {
      listenersRef.current.delete(listener)
    }
  }, [])

  const publishToOtherTabs = useCallback((message) => {
    const payload = {
      ...message,
      accountKey: accountKeyRef.current,
      nonce: `${Date.now()}-${Math.random()}`,
    }

    try {
      if (channelRef.current) {
        channelRef.current.postMessage(payload)
      } else if (typeof localStorage !== 'undefined') {
        localStorage.setItem(CROSS_TAB_STORAGE_KEY, JSON.stringify(payload))
      }
    } catch {
      return
    }
  }, [])

  const handleIncomingNotification = useCallback(
    (notification, { fromOtherTab = false } = {}) => {
      if (!notification || typeof notification.id !== 'string') return
      if (fromOtherTab && seenNotificationIdsRef.current.has(notification.id)) return

      addBounded(seenNotificationIdsRef.current, notification.id)
      notificationDebug('notification_dispatched', {
        notificationId: notification.id,
        fromOtherTab,
      })
      refreshUnreadCount()
      emit({ type: 'notification', notification })
      if (!fromOtherTab) {
        publishToOtherTabs({
          type: NOTIFICATION_CREATED_MESSAGE,
          notification,
        })
      }
    },
    [emit, publishToOtherTabs, refreshUnreadCount],
  )

  const applyReadState = useCallback(
    ({
      type,
      notificationId = null,
      notificationIds = [],
      readAt = null,
      unreadCount: count = null,
      fromOtherTab = false,
    }) => {
      const key =
        type === NOTIFICATION_READ_MESSAGE
          ? `one:${notificationId}:${readAt || ''}`
          : `all:${readAt || ''}:${count || ''}`
      if (seenReadKeysRef.current.has(key)) return

      addBounded(seenReadKeysRef.current, key)
      applyUnreadCount(count)
      emit({
        type: type === NOTIFICATION_READ_MESSAGE ? 'read' : 'read-all',
        notificationId,
        notificationIds,
        readAt,
        unreadCount: count,
      })

      if (!fromOtherTab) {
        publishToOtherTabs({
          type,
          notificationId,
          notificationIds,
          readAt,
          unreadCount: count,
        })
      }
    },
    [applyUnreadCount, emit, publishToOtherTabs],
  )

  const markReadLocally = useCallback(
    (notificationId, readAt, unreadCount = null) => {
      applyReadState({
        type: NOTIFICATION_READ_MESSAGE,
        notificationId,
        readAt,
        unreadCount,
      })
    },
    [applyReadState],
  )

  const markAllReadLocally = useCallback(
    (notificationIds, unreadCount = null) => {
      applyReadState({
        type: NOTIFICATIONS_READ_ALL_MESSAGE,
        notificationIds,
        unreadCount,
      })
    },
    [applyReadState],
  )

  const handleRealtimeEvent = useCallback(
    (event, { fromOtherTab = false } = {}) => {
      if (
        !event ||
        !REALTIME_EVENT_TYPE_SET.has(event.type) ||
        typeof event.eventId !== 'string' ||
        !event.data ||
        typeof event.data !== 'object'
      ) {
        return
      }

      if (seenRealtimeIdsRef.current.has(event.eventId)) return
      addBounded(seenRealtimeIdsRef.current, event.eventId)

      const data = event.data

      if (event.type === MONITOR_CHECK_CREATED_MESSAGE) {
        emit({ type: 'monitor-check', check: data })
      } else if (
        event.type === MONITOR_CREATED_MESSAGE ||
        event.type === MONITOR_UPDATED_MESSAGE ||
        event.type === MONITOR_DELETED_MESSAGE
      ) {
        const action = event.type.slice('monitor.'.length)
        emit({ type: 'monitor-config', action, monitor: data })
      } else if (event.type === MONITOR_HEALTH_CHANGED_MESSAGE) {
        emit({ type: 'monitor-health', health: data })
      } else if (
        event.type === INCIDENT_OPENED_MESSAGE ||
        event.type === INCIDENT_RESOLVED_MESSAGE ||
        event.type === INCIDENT_UPDATED_MESSAGE
      ) {
        const action = event.type.slice('incident.'.length)
        emit({ type: 'incident-changed', action, incident: data })
      } else if (event.type === NOTIFICATION_UPDATED_MESSAGE) {
        emit({ type: 'notification-updated', update: data })
      }

      if (!fromOtherTab) {
        publishToOtherTabs({
          type: event.type,
          eventId: event.eventId,
          occurredAt: event.occurredAt,
          schemaVersion: event.schemaVersion,
          data,
        })
      }
    },
    [emit, publishToOtherTabs],
  )

  const handleCrossTabMessage = useCallback(
    (message) => {
      if (!message || message.accountKey !== accountKeyRef.current) return

      if (REALTIME_EVENT_TYPE_SET.has(message.type)) {
        handleRealtimeEvent(message, { fromOtherTab: true })
        return
      }

      if (message.type === NOTIFICATION_CREATED_MESSAGE) {
        handleIncomingNotification(message.notification, { fromOtherTab: true })
        return
      }

      if (
        message.type === NOTIFICATION_READ_MESSAGE ||
        message.type === NOTIFICATIONS_READ_ALL_MESSAGE
      ) {
        applyReadState({ ...message, fromOtherTab: true })
      }
    },
    [applyReadState, handleIncomingNotification, handleRealtimeEvent],
  )

  const handlePermanentAuthFailure = useCallback(() => {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent(AUTH_UNAUTHORIZED_EVENT))
    }
  }, [])

  useEffect(() => {
    seenNotificationIdsRef.current.clear()
    seenReadKeysRef.current.clear()
    seenRealtimeIdsRef.current.clear()
  }, [token, accountKey])

  useEffect(() => {
    if (!canConnect || !token) return
    refreshUnreadCount()
  }, [canConnect, token, refreshUnreadCount])

  useEffect(() => {
    if (!canConnect || !token) return undefined

    let channel = null
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel(CROSS_TAB_CHANNEL_NAME)
      channel.onmessage = (event) => handleCrossTabMessage(event.data)
      channelRef.current = channel
    }

    function handleStorage(event) {
      if (event.key !== CROSS_TAB_STORAGE_KEY || !event.newValue) return
      try {
        handleCrossTabMessage(JSON.parse(event.newValue))
      } catch {
        return
      }
    }

    if (!channel) window.addEventListener('storage', handleStorage)

    return () => {
      if (channel) {
        channel.onmessage = null
        channel.close()
        channelRef.current = null
      } else {
        window.removeEventListener('storage', handleStorage)
      }
    }
  }, [canConnect, token, handleCrossTabMessage])

  useEffect(() => {
    if (!canConnect || !token) return undefined

    function refreshOnVisibility() {
      if (!document.hidden) refreshUnreadCount()
    }

    window.addEventListener('focus', refreshUnreadCount)
    document.addEventListener('visibilitychange', refreshOnVisibility)
    return () => {
      window.removeEventListener('focus', refreshUnreadCount)
      document.removeEventListener('visibilitychange', refreshOnVisibility)
    }
  }, [canConnect, token, refreshUnreadCount])

  useEffect(() => {
    if (!canConnect || !token) {
      if (clientRef.current) {
        clientRef.current.close({ notify: false })
        clientRef.current = null
      }
      setUnreadCount(0)
      setConnectionStatus('idle')
      return undefined
    }

    const client = new NotificationWebSocketClient({
      token,
      seenNotificationIds: seenNotificationIdsRef.current,
      seenEventKeys: seenReadKeysRef.current,
      onAuthenticated: () => {
        refreshUnreadCount()
        setSyncVersion((current) => current + 1)
        emit({ type: 'sync', reason: 'connected' })
      },
      onNotification: (notification) => {
        handleIncomingNotification(notification)
      },
      onNotificationRead: (notification) => {
        applyReadState({
          type: NOTIFICATION_READ_MESSAGE,
          notificationId: notification.id,
          readAt: notification.read_at,
          unreadCount: notification.unread_count,
        })
      },
      onNotificationsReadAll: (payload) => {
        applyReadState({
          type: NOTIFICATIONS_READ_ALL_MESSAGE,
          notificationIds: payload.notification_ids,
          readAt: payload.read_at,
          unreadCount: payload.unread_count,
        })
      },
      onMonitorCheck: (check) => {
        handleRealtimeEvent({
          type: MONITOR_CHECK_CREATED_MESSAGE,
          eventId: check.event_id,
          occurredAt: check.checked_at,
          schemaVersion: check.schema_version || 1,
          data: check,
        })
      },
      onRealtimeEvent: (event) => {
        handleRealtimeEvent(event)
      },
      onAuthTimeout: () => {
        refreshUnreadCount()
      },
      onStatusChange: setConnectionStatus,
      onPermanentAuthFailure: handlePermanentAuthFailure,
    })

    clientRef.current = client
    client.connect()

    return () => {
      client.close({ notify: false })
      if (clientRef.current === client) clientRef.current = null
    }
  }, [
    canConnect,
    token,
    refreshUnreadCount,
    emit,
    handleIncomingNotification,
    handleRealtimeEvent,
    applyReadState,
    handlePermanentAuthFailure,
  ])

  const value = useMemo(
    () => ({
      unreadCount,
      syncVersion,
      connectionStatus,
      refreshUnreadCount,
      applyUnreadCount,
      markReadLocally,
      markAllReadLocally,
      subscribe,
    }),
    [
      unreadCount,
      syncVersion,
      connectionStatus,
      refreshUnreadCount,
      applyUnreadCount,
      markReadLocally,
      markAllReadLocally,
      subscribe,
    ],
  )

  return (
    <NotificationRealtimeContext.Provider value={value}>
      {children}
    </NotificationRealtimeContext.Provider>
  )
}

export function useNotificationRealtime() {
  const context = useContext(NotificationRealtimeContext)
  if (!context) {
    throw new Error(
      'useNotificationRealtime must be used within a NotificationRealtimeProvider',
    )
  }
  return context
}
