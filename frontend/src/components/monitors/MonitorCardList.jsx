import { Link } from 'react-router-dom'

import {
  getMonitorMethodCardClasses,
  MonitorMethodBadge,
  MonitorProtocolBadge,
} from './MonitorBadges'

export default function MonitorCardList({ monitors, onEdit, onDelete, busyId }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {monitors.map((monitor) => (
        <article
          key={monitor.id}
          className={`rounded-xl border p-5 transition transition-colors hover:border-emerald-500/40 hover:bg-emerald-500/10 focus-within:ring-1 focus-within:ring-emerald-500/20 hover:ring-1 hover:ring-slate-600/60 border-slate-800 bg-slate-900/60 ${getMonitorMethodCardClasses(monitor.method)}`}
        >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <h3 className="truncate text-base font-semibold text-slate-100">
                {monitor.name}
              </h3>
              <a
                href={monitor.url}
                target="_blank"
                rel="noreferrer"
                className="mt-1 block break-all text-sm text-sky-400 hover:text-sky-300 focus:outline-none focus:underline"
              >
                {monitor.url}
              </a>
            </div>
            <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
              <MonitorProtocolBadge url={monitor.url} />
              <MonitorMethodBadge method={monitor.method} />
              <span className="shrink-0 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium capitalize text-emerald-300">
                {monitor.status}
              </span>
            </div>
          </div>

          <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-slate-800 pt-4">
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Interval</dt>
              <dd className="mt-1 text-sm text-slate-200">{monitor.interval} seconds</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">ID</dt>
              <dd className="mt-1 truncate text-sm text-slate-400" title={monitor.id}>
                {monitor.id}
              </dd>
            </div>
          </dl>

          <div className="mt-5 flex flex-wrap gap-3">
            <Link
              to={`/monitors/${monitor.id}`}
              aria-label={`View details for ${monitor.name}`}
              className="rounded-lg bg-sky-500 px-3 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400"
            >
              View Details
            </Link>
            <button
              type="button"
              onClick={() => onEdit(monitor)}
              className="rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
              aria-label={`Edit ${monitor.name}`}
            >
              Edit
            </button>
            <button
              type="button"
              onClick={() => onDelete(monitor)}
              disabled={busyId === monitor.id}
              className="rounded-lg border border-rose-500/40 px-3 py-2 text-sm font-medium text-rose-300 transition hover:bg-rose-500/10 focus:outline-none focus:ring-2 focus:ring-rose-500 disabled:cursor-not-allowed disabled:opacity-60"
              aria-label={`Delete ${monitor.name}`}
            >
              {busyId === monitor.id ? 'Deleting...' : 'Delete'}
            </button>
          </div>
        </article>
      ))}
    </div>
  )
}
