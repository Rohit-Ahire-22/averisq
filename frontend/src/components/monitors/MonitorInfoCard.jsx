import { formatOptional } from '../../utils/formatters'
import {
  getMonitorMethodCardClasses,
  MonitorMethodBadge,
  MonitorProtocolBadge,
} from './MonitorBadges'

export default function MonitorInfoCard({ monitor }) {
  const isActive = monitor.status === 'active'

  return (
    <section
      aria-labelledby="monitor-info-heading"
      className={`rounded-xl border p-5 sm:p-6 shadow-[inset_4px_0_0_rgba(245,158,11,0.9)] ${getMonitorMethodCardClasses(monitor.method)}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm font-medium text-sky-400">Monitor</p>
          <h2
            id="monitor-info-heading"
            className="mt-2 break-words text-2xl font-semibold tracking-tight text-slate-50"
          >
            {monitor.name}
          </h2>
          <a
            href={monitor.url}
            target="_blank"
            rel="noreferrer"
            className="mt-2 block break-all text-sm text-sky-400 hover:text-sky-300 focus:outline-none focus:underline"
          >
            {monitor.url}
          </a>
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          <MonitorProtocolBadge url={monitor.url} />
          <MonitorMethodBadge method={monitor.method} />
          <span
            className={`shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium ${
              isActive
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                : 'border-slate-600 bg-slate-800 text-slate-300'
            }`}
          >
            {formatOptional(monitor.status)}
          </span>
        </div>
      </div>

      <dl className="mt-6 grid gap-4 border-t border-slate-800 pt-5 sm:grid-cols-2">
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Interval</dt>
          <dd className="mt-1 text-sm text-slate-200">{monitor.interval} seconds</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Monitor ID</dt>
          <dd className="mt-1 break-all text-sm text-slate-400">{monitor.id}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Request</dt>
          <dd className="mt-1 text-sm text-slate-200">
            {formatOptional(monitor.method)} · {formatOptional(monitor.timeout_seconds)}s timeout
          </dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Expected status</dt>
          <dd className="mt-1 text-sm text-slate-200">
            {formatOptional(monitor.expected_status_code)}
          </dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Custom headers</dt>
          <dd className="mt-1 text-sm text-slate-200">
            {Object.keys(monitor.request_headers || {}).length}
          </dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Request body</dt>
          <dd className="mt-1 text-sm text-slate-200">
            {monitor.has_request_body ? 'Configured (hidden)' : 'None'}
          </dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Failure threshold</dt>
          <dd className="mt-1 text-sm text-slate-200">
            {formatOptional(monitor.failure_threshold)} consecutive failures
          </dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-slate-500">Recovery threshold</dt>
          <dd className="mt-1 text-sm text-slate-200">
            {formatOptional(monitor.recovery_threshold)} consecutive successes
          </dd>
        </div>
      </dl>
    </section>
  )
}
