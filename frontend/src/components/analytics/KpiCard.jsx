const TONES = {
  default: {
    text: 'text-slate-50',
    dot: 'bg-sky-400',
    border: 'border-slate-800/90',
  },
  success: {
    text: 'text-emerald-300',
    dot: 'bg-emerald-400',
    border: 'border-emerald-500/30',
  },
  warning: {
    text: 'text-amber-300',
    dot: 'bg-amber-400',
    border: 'border-amber-500/30',
  },
  danger: {
    text: 'text-rose-300',
    dot: 'bg-rose-400',
    border: 'border-rose-500/35',
  },
}

export default function KpiCard({ label, value, hint, tone = 'default' }) {
  const palette = TONES[tone] || TONES.default

  return (
    <article
      className={`ui-card p-4 ${palette.border}`}
    >
      <dl>
        <dt className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
          <span className={`h-1.5 w-1.5 rounded-full ${palette.dot}`} aria-hidden="true" />
          {label}
        </dt>
        <dd className={`mt-2 break-words text-xl font-semibold tracking-tight tabular-nums sm:text-2xl ${palette.text}`}>
          {value}
        </dd>
        {hint ? <dd className="mt-1 break-words text-xs text-slate-500">{hint}</dd> : null}
      </dl>
    </article>
  )
}
