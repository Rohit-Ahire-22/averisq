const METHOD_BADGE_CLASSES = {
  GET: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-emerald-500/40 bg-emerald-500/10 dark:border-emerald-500/40 dark:bg-emerald-500/10 dark:text-emerald-300',
  POST: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-sky-500/40 bg-sky-500/10 dark:border-sky-500/40 dark:bg-sky-500/10 dark:text-sky-300',
  PUT: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-amber-500/40 bg-amber-500/10 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300',
  PATCH: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-amber-500/40 bg-amber-500/10 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-300',
  DELETE: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-rose-500/40 bg-rose-500/10 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-300',
  HEAD: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-slate-500/40 bg-slate-800/40 dark:border-slate-600 dark:bg-slate-800/60 dark:text-slate-200',
}

const FALLBACK_METHOD_BADGE_CLASSES =
  'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-slate-500/40 bg-slate-800/40 dark:border-slate-600 dark:bg-slate-800/60 dark:text-slate-200'

const METHOD_CARD_CLASSES = {
  GET: 'border-emerald-500/40 bg-emerald-950/20',
  POST: 'border-sky-500/40 bg-sky-950/20',
  PUT: 'border-amber-500/40 bg-amber-950/20',
  PATCH: 'border-amber-500/40 bg-amber-950/20',
  DELETE: 'border-rose-500/40 bg-rose-950/20',
  HEAD: 'border-slate-500/40 bg-slate-800/40',
}

const FALLBACK_METHOD_CARD_CLASSES =
  'border-slate-500/40 bg-slate-800/40'

const PROTOCOL_BADGE_CLASSES = {
  HTTPS: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-emerald-500/40 bg-emerald-500/10 dark:border-emerald-500/40 dark:bg-emerald-500/10 dark:text-emerald-300',
  HTTP: 'shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/40 dark:text-amber-300',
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