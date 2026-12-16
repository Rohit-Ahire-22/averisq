export default function StatisticsCard({ label, value, hint, tone = 'default' }) {
  const tones = {
    default: {
      text: 'text-slate-400',
      border: 'border-slate-800/50',
    },
    success: {
      text: 'text-emerald-300',
      border: 'border-emerald-500/40 bg-emerald-500/10',
    },
    danger: {
      text: 'text-rose-300',
      border: 'border-rose-500/40 bg-rose-500/10',
    },
  }

  const palette = tones[tone] || tones.default

  return (
    <div
      className={`rounded-xl border ${palette.border} bg-slate-900/60 p-5`}
    >
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
        {label}
      </p>
      <p className={`mt-3 text-2xl font-semibold tracking-tight ${palette.text}`}>
        {value}
      </p>
      {hint ? <p className="mt-2 text-xs text-slate-500">{hint}</p> : null}
    </div>
  )
}