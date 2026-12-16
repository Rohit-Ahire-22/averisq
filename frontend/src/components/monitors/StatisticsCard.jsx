export default function StatisticsCard({ label, value, hint, tone = 'default' }) {
  const tones = {
    default: {
      text: 'text-slate-100',
      border: 'border-slate-800/90',
      dot: 'bg-sky-400',
    },
    success: {
      text: 'text-emerald-300',
      border: 'border-emerald-500/35',
      dot: 'bg-emerald-400',
    },
    danger: {
      text: 'text-rose-300',
      border: 'border-rose-500/35',
      dot: 'bg-rose-400',
    },
  }

  const palette = tones[tone] || tones.default

  return (
    <div className={`ui-card p-4 sm:p-5 ${palette.border}`}>
      <p className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
        <span className={`h-1.5 w-1.5 rounded-full ${palette.dot}`} aria-hidden="true" />
        {label}
      </p>
      <p className={`mt-2.5 text-2xl font-semibold tracking-tight tabular-nums ${palette.text}`}>
        {value}
      </p>
      {hint ? <p className="mt-1.5 text-xs text-slate-500">{hint}</p> : null}
    </div>
  )
}
