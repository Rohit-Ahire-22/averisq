const TONES = {
  default: {
    text: 'text-slate-50',
    dot: 'bg-sky-500',
    border: 'border-sky-500/40',
  },
  success: {
    text: 'text-emerald-300',
    dot: 'bg-emerald-400',
    border: 'border-emerald-500/40',
  },
  danger: {
    text: 'text-rose-300',
    dot: 'bg-rose-400',
    border: 'border-rose-500/40',
  },
}

export default function KpiCard({ label, value, hint, tone = 'default' }) {
  const palette = TONES[tone] || TONES.default

  return (
    <article
      className={`rounded-xl border border-slate-800 bg-slate-900/60 p-4 ${palette.border} shadow-sm`}
    >
      <dl>
        <dt className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-slate-400">
          <span className={`h-1.5 w-1.5 rounded-full ${palette.dot}`} aria-hidden="true" />
          {label}
        </dt>
        <dd className="mt-2 break-words text-2xl font-semibold tabular-nums ${palette.text}">{value}</dd>
        {hint ? <dd className="mt-1 break-words text-xs text-slate-500">{hint}</dd> : null}
      </dl>
    </article>
  )
}