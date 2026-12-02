import {
  formatAvailability,
  formatCount,
  formatHealth,
  formatLatency,
  formatTimestamp,
} from '../../utils/formatters'

const HEALTH_TONE = {
  healthy: 'text-emerald-300',
  degraded: 'text-amber-300',
  unhealthy: 'text-rose-300',
  no_data: 'text-slate-400',
  paused: 'text-slate-300',
}

const HEALTH_DOT = {
  healthy: 'bg-emerald-400 shadow-[0_0_8px_2px_rgba(52,211,153,0.4)]',
  degraded: 'bg-amber-400',
  unhealthy: 'bg-rose-400',
  no_data: 'bg-slate-600',
  paused: 'bg-slate-500',
}

export default function MonitorHealthPanel({ monitors = [] }) {
  if (monitors.length === 0) {
    return (
      <p className="rounded-lg border border-slate-800 bg-slate-900/40 p-4 text-sm text-slate-400">
        No monitors are available for this account.
      </p>
    )
  }

  return (
    <ul className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-slate-900/40">
      {monitors.map((monitor) => (
        <li
          key={monitor.monitor_id}
          className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <p className="flex items-center gap-2 text-sm font-medium text-slate-100">
              <span className={`h-1.5 w-1.5 rounded-full ${HEALTH_DOT[monitor.health] || 'bg-slate-600'}`} aria-hidden="true" />
              {monitor.name}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              {formatCount(monitor.total_checks)} checks · Success {formatAvailability(monitor.success_rate_percentage)} · Uptime{' '}
              {formatAvailability(monitor.uptime_percentage)} · Last check {formatTimestamp(monitor.last_check_at)}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              p50 {formatLatency(monitor.p50_response_time_ms)} · p95{' '}
              {formatLatency(monitor.p95_response_time_ms)}
              {monitor.insufficient_history ? ' · Insufficient history' : ''}
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className={`font-semibold ${HEALTH_TONE[monitor.health] || 'text-slate-300'}`}>
              {formatHealth(monitor.health)}
            </span>
            {monitor.open_incidents > 0 ? (
              <span className="rounded-full bg-rose-500/10 px-2 py-1 text-rose-300">
                {formatCount(monitor.open_incidents)} open incident
              </span>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  )
}
