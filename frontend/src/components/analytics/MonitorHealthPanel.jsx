import { Link } from 'react-router-dom'

import {
  formatAvailability,
  formatCount,
  formatHealth,
  formatLatency,
  formatTimestamp,
} from '../../utils/formatters'

const HEALTH_BADGE = {
  healthy: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300',
  degraded: 'border-amber-500/35 bg-amber-500/10 text-amber-300',
  unhealthy: 'border-rose-500/35 bg-rose-500/10 text-rose-300',
  no_data: 'border-slate-700 bg-slate-800/60 text-slate-400',
  paused: 'border-slate-700 bg-slate-800/60 text-slate-300',
}

const HEALTH_DOT = {
  healthy: 'bg-emerald-400',
  degraded: 'bg-amber-400',
  unhealthy: 'bg-rose-400',
  no_data: 'bg-slate-500',
  paused: 'bg-slate-400',
}

export default function MonitorHealthPanel({ monitors = [] }) {
  if (monitors.length === 0) {
    return (
      <p className="rounded-lg border border-slate-800 bg-slate-950/40 p-4 text-sm text-slate-400">
        No monitors are available for this account.
      </p>
    )
  }

  return (
    <ul className="divide-y divide-slate-800/80 rounded-xl border border-slate-800/90 bg-slate-950/40">
      {monitors.map((monitor) => (
        <li
          key={monitor.monitor_id}
          className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className={`h-2 w-2 shrink-0 rounded-full ${HEALTH_DOT[monitor.health] || 'bg-slate-600'}`} aria-hidden="true" />
              <p className="truncate text-sm font-semibold text-slate-100">
                {monitor.name}
              </p>
              {monitor.open_incidents > 0 ? (
                <span className="rounded-full border border-rose-500/35 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-300">
                  {formatCount(monitor.open_incidents)} open incident
                </span>
              ) : null}
            </div>
            <p className="mt-1.5 text-xs text-slate-400 tabular-nums">
              {formatCount(monitor.total_checks)} checks · Success {formatAvailability(monitor.success_rate_percentage)} · Uptime{' '}
              {formatAvailability(monitor.uptime_percentage)} · Last check {formatTimestamp(monitor.last_check_at)}
            </p>
            <p className="mt-1 text-xs text-slate-500 tabular-nums">
              p50 {formatLatency(monitor.p50_response_time_ms)} · p95{' '}
              {formatLatency(monitor.p95_response_time_ms)}
              {monitor.insufficient_history ? ' · Insufficient history' : ''}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${HEALTH_BADGE[monitor.health] || HEALTH_BADGE.no_data}`}
            >
              {formatHealth(monitor.health)}
            </span>
          </div>
        </li>
      ))}
    </ul>
  )
}
