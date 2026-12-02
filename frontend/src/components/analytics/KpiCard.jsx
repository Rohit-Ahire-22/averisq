const TONES = {
  default: {
    text: 'text-slate-50',
    dot: 'bg-cyan-400',
    glow: 'from-cyan-500/10',
  },
  success: {
    text: 'text-emerald-300',
    dot: 'bg-emerald-400',
    glow: 'from-emerald-500/10',
  },
  danger: {
    text: 'text-rose-300',
    dot: 'bg-rose-400',
    glow: 'from-rose-500/10',
  },
}

export default function KpiCard({ label, value, hint, tone = 'default' }) {
  const palette = TONES[tone] || TONES.default

  return (
    <article className={`relative overflow-hidden rounded-xl border border-slate-800 bg-gradient-to-br ${palette.glow} via-slate-900/80 to-slate-900/60 p-4 shadow-[0_0_22px_-18px_rgba(34,211,238,0.8)]`}>
      <dl>
        <dt className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-slate-400">
          <span className={`h-1.5 w-1.5 rounded-full ${palette.dot}`} aria-hidden="true" />
          {label}
        </dt>
        <dd className={`mt-2 break-words text-2xl font-semibold tabular-nums ${palette.text}`}>{value}</dd>
        {hint ? <dd className="mt-1 break-words text-xs text-slate-500">{hint}</dd> : null}
      </dl>
    </article>
  )
}
