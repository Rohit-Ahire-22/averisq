const METHOD_BADGE_CLASSES = {
  GET: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-green-300 bg-green-50 text-green-800 dark:border-green-500/40 dark:bg-green-500/10 dark:text-green-300',
  POST: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-blue-300 bg-blue-50 text-blue-800 dark:border-blue-500/40 dark:bg-blue-500/10 dark:text-blue-300',
  PUT: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-purple-300 bg-purple-50 text-purple-800 dark:border-purple-500/40 dark:bg-purple-500/10 dark:text-purple-300',
  PATCH: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300',
  DELETE: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-red-300 bg-red-50 text-red-800 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300',
  HEAD: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-slate-300 bg-slate-100 text-slate-700 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200',
}

const FALLBACK_METHOD_BADGE_CLASSES =
  'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-slate-300 bg-slate-100 text-slate-700 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200'

const METHOD_CARD_CLASSES = {
  GET: 'border-green-500/40 bg-green-950/20 shadow-[inset_4px_0_0_rgba(34,197,94,0.85)] dark:border-green-500/50 dark:bg-green-500/10',
  POST: 'border-blue-500/40 bg-blue-950/20 shadow-[inset_4px_0_0_rgba(59,130,246,0.85)] dark:border-blue-500/50 dark:bg-blue-500/10',
  PUT: 'border-purple-500/40 bg-purple-950/20 shadow-[inset_4px_0_0_rgba(168,85,247,0.85)] dark:border-purple-500/50 dark:bg-purple-500/10',
  PATCH: 'border-amber-500/40 bg-amber-950/20 shadow-[inset_4px_0_0_rgba(245,158,11,0.9)] dark:border-amber-500/50 dark:bg-amber-500/10',
  DELETE: 'border-red-500/40 bg-red-950/20 shadow-[inset_4px_0_0_rgba(239,68,68,0.85)] dark:border-red-500/50 dark:bg-red-500/10',
  HEAD: 'border-slate-500/40 bg-slate-800/40 shadow-[inset_4px_0_0_rgba(148,163,184,0.7)] dark:border-slate-500/60 dark:bg-slate-800/60',
}

const FALLBACK_METHOD_CARD_CLASSES =
  'border-slate-500/40 bg-slate-800/40 shadow-[inset_4px_0_0_rgba(148,163,184,0.7)] dark:border-slate-500/60 dark:bg-slate-800/60'

const PROTOCOL_BADGE_CLASSES = {
  HTTPS: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-green-300 bg-green-50 text-green-800 dark:border-green-500/40 dark:bg-green-500/10 dark:text-green-300',
  HTTP: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300',
}

export function getMonitorProtocolLabel(url) {
  if (typeof url !== 'string' || !url.trim()) return null

  try {
    const protocol = new URL(url).protocol.replace(':', '').toUpperCase()
    return ['HTTP', 'HTTPS'].includes(protocol) ? protocol : null
  } catch {
    return null
  }
}

export function getMonitorMethodLabel(method) {
  if (typeof method !== 'string') return 'UNKNOWN'

  const label = method.trim().toUpperCase()
  return Object.hasOwn(METHOD_BADGE_CLASSES, label) ? label : 'UNKNOWN'
}

export function getMonitorMethodBadgeClasses(method) {
  const label = getMonitorMethodLabel(method)
  return label === 'UNKNOWN'
    ? FALLBACK_METHOD_BADGE_CLASSES
    : METHOD_BADGE_CLASSES[label]
}

export function getMonitorMethodCardClasses(method) {
  const label = getMonitorMethodLabel(method)
  return label === 'UNKNOWN'
    ? FALLBACK_METHOD_CARD_CLASSES
    : METHOD_CARD_CLASSES[label]
}

export function MonitorProtocolBadge({ url }) {
  const protocol = getMonitorProtocolLabel(url)
  if (!protocol) return null

  return (
    <span aria-label={`Protocol: ${protocol}`} className={PROTOCOL_BADGE_CLASSES[protocol]}>
      {protocol}
    </span>
  )
}

export function MonitorMethodBadge({ method }) {
  const label = getMonitorMethodLabel(method)

  return (
    <span aria-label={`Method: ${label}`} className={getMonitorMethodBadgeClasses(method)}>
      {label}
    </span>
  )
}
