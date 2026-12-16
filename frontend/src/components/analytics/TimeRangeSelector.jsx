export const ANALYTICS_RANGES = [
  { value: '24h', label: 'Last 24 hours' },
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
]

export default function TimeRangeSelector({ value, onChange, disabled = false }) {
  return (
    <div className="inline-flex items-center gap-2">
      <label className="text-xs font-medium text-slate-400" htmlFor="analytics-range">
        Range
      </label>
      <select
        id="analytics-range"
        aria-label="Analytics time range"
        className="rounded-lg border border-slate-700/90 bg-slate-900 px-3 py-1.5 text-sm font-medium text-slate-100 shadow-sm transition hover:border-slate-600 focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20 disabled:cursor-not-allowed disabled:opacity-60"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      >
        {ANALYTICS_RANGES.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </div>
  )
}
