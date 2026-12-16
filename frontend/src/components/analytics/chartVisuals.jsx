import { useId } from 'react'

export const CHART_COLORS = Object.freeze({
  background: '#050a14',
  surface: '#070e1b',
  grid: '#1e293b',
  gridStrong: '#334155',
  axis: '#64748b',
  axisStrong: '#94a3b8',
  text: '#f1f5f9',
  muted: '#cbd5e1',
  cyan: '#38bdf8',
  blue: '#60a5fa',
  emerald: '#10b981',
  teal: '#2dd4bf',
  amber: '#f59e0b',
  rose: '#ef4444',
})

export const CHART_DIMENSIONS = Object.freeze({
  width: 880,
  height: 300,
  left: 64,
  right: 24,
  top: 24,
  bottom: 44,
})

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value))
}

export function withUnit(valueText, unit) {
  const text = String(valueText)
  if (!unit) return text
  if (unit === 'percent' && text.includes('%')) return text
  if (text.toLowerCase().includes(unit.toLowerCase())) return text
  return `${text} ${unit}`
}

export function uptimeTone(value) {
  if (value >= 99.999) {
    return { color: CHART_COLORS.emerald, label: 'Healthy bucket' }
  }
  if (value > 0) {
    return { color: CHART_COLORS.amber, label: 'Degraded bucket' }
  }
  return { color: CHART_COLORS.rose, label: 'Failed bucket' }
}

export function computeXTickIndices(length, maxTicks = 6) {
  if (length <= 0) return []
  if (length === 1) return [0]
  if (length <= maxTicks) return Array.from({ length }, (_, index) => index)

  const indices = new Set([0, length - 1])
  const steps = maxTicks - 1
  for (let step = 1; step < steps; step += 1) {
    indices.add(Math.round((step / steps) * (length - 1)))
  }
  return Array.from(indices).sort((a, b) => a - b)
}

export function ChartGlowFilter({ id, stdDeviation = 3, opacity = 0.35 }) {
  return (
    <filter id={id} x="-25%" y="-60%" width="150%" height="220%">
      <feGaussianBlur stdDeviation={stdDeviation} result="blur" />
      <feComponentTransfer in="blur" result="softBlur">
        <feFuncA type="linear" slope={opacity} />
      </feComponentTransfer>
      <feMerge>
        <feMergeNode in="softBlur" />
        <feMergeNode in="SourceGraphic" />
      </feMerge>
    </filter>
  )
}

export function ChartSurface({ children }) {
  return (
    <div className="chart-surface w-full">
      <div
        className="chart-scroll"
        role="region"
        aria-label="Chart; scroll horizontally on small screens"
        tabIndex={0}
      >
        {children}
      </div>
    </div>
  )
}

export function ChartTooltip({
  x,
  y,
  width,
  height,
  children,
  accent = CHART_COLORS.cyan,
}) {
  const id = useId().replace(/:/g, '')
  const fillId = `chart-tooltip-fill-${id}`
  const shadowId = `chart-tooltip-shadow-${id}`

  return (
    <g transform={`translate(${x} ${y})`} role="tooltip" className="chart-tooltip">
      <defs>
        <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#0f172a" stopOpacity="0.98" />
          <stop offset="100%" stopColor="#060b14" stopOpacity="0.98" />
        </linearGradient>
        <filter id={shadowId} x="-25%" y="-25%" width="150%" height="160%">
          <feDropShadow dx="0" dy="10" stdDeviation="10" floodColor="#020617" floodOpacity="0.8" />
        </filter>
      </defs>
      <rect
        width={width}
        height={height}
        rx="10"
        fill={`url(#${fillId})`}
        filter={`url(#${shadowId})`}
      />
      <rect
        x="0.5"
        y="0.5"
        width={width - 1}
        height={height - 1}
        rx="9.5"
        fill="none"
        stroke={CHART_COLORS.gridStrong}
        strokeOpacity="0.95"
      />
      <rect x="0" y="10" width="3" height={height - 20} rx="1.5" fill={accent} opacity="0.9" />
      {children}
    </g>
  )
}

export function ChartEmptyState({ title, children }) {
  return (
    <div className="chart-empty">
      <svg viewBox="0 0 132 48" className="h-12 w-32" aria-hidden="true">
        <path
          d="M4 38 H128"
          stroke={CHART_COLORS.gridStrong}
          strokeWidth="1"
          strokeDasharray="3 5"
        />
        <path
          d="M4 30 L28 22 L52 27 L76 14 L100 20 L128 8"
          fill="none"
          stroke={CHART_COLORS.cyan}
          strokeOpacity="0.55"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="28" cy="22" r="2" fill={CHART_COLORS.surface} stroke={CHART_COLORS.cyan} strokeWidth="1.5" />
        <circle cx="76" cy="14" r="2" fill={CHART_COLORS.surface} stroke={CHART_COLORS.cyan} strokeWidth="1.5" />
        <circle cx="128" cy="8" r="3" fill={CHART_COLORS.surface} stroke={CHART_COLORS.cyan} strokeWidth="1.5" />
      </svg>
      <h3 className="mt-4 text-sm font-semibold text-slate-100">{title}</h3>
      {children ? <p className="mt-1 max-w-sm text-xs leading-5 text-slate-400">{children}</p> : null}
    </div>
  )
}
