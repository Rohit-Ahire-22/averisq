import { Link } from 'react-router-dom'

import {
  EditIcon,
  ExternalLinkIcon,
  TrashIcon,
} from '../common/Icons'
import {
  getMonitorMethodCardClasses,
  MonitorMethodBadge,
  MonitorProtocolBadge,
} from './MonitorBadges'

export default function MonitorCardList({ monitors, onEdit, onDelete, busyId }) {
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      {monitors.map((monitor) => (
        <article
          key={monitor.id}
          className={`flex flex-col justify-between rounded-xl border p-5 transition-colors hover:border-emerald-500/40 hover:bg-emerald-500/10 focus-within:ring-1 focus-within:ring-emerald-500/20 border-slate-800 bg-slate-900/60 shadow-[inset_0_1px_0_rgba(148,163,184,0.04)] ${getMonitorMethodCardClasses(monitor.method)}`}
        >
          <div>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0 flex-1">
                <h3 className="truncate text-base font-semibold tracking-tight text-slate-50">
                  {monitor.name}
                </h3>
                <a
                  href={monitor.url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-1 block truncate font-mono text-xs text-sky-400 hover:text-sky-300 focus:outline-none focus:underline"
                  title={monitor.url}
                >
                  {monitor.url}
                </a>
              </div>
              <span className="shrink-0 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium capitalize text-emerald-300">
                {monitor.status}
              </span>
            </div>

            <div className="mt-3.5 flex flex-wrap items-center gap-2">
              <MonitorProtocolBadge url={monitor.url} />
              <MonitorMethodBadge method={monitor.method} />
            </div>

            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-800/80 pt-4">
              <div>
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                  Interval
                </dt>
                <dd className="mt-1 text-sm font-medium tabular-nums text-slate-200">
                  {monitor.interval} seconds
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                  ID
                </dt>
                <dd className="mt-1 truncate font-mono text-xs text-slate-400" title={monitor.id}>
                  {monitor.id}
                </dd>
              </div>
            </dl>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-800/60 pt-4">
            <Link
              to={`/monitors/${monitor.id}`}
              aria-label={`View details for ${monitor.name}`}
              className="inline-flex flex-1 items-center justify-center rounded-lg bg-sky-500 px-3 py-2 text-center text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400"
            >
              <ExternalLinkIcon className="h-4 w-4" aria-hidden="true" />
              <span>View Details</span>
            </Link>
            <button
              type="button"
              onClick={() => onEdit(monitor)}
              className="rounded-lg border border-slate-700 bg-slate-900/70 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
              aria-label={`Edit ${monitor.name}`}
            >
              <EditIcon className="h-4 w-4" aria-hidden="true" />
              <span>Edit</span>
            </button>
            <button
              type="button"
              onClick={() => onDelete(monitor)}
              disabled={busyId === monitor.id}
              className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm font-medium text-rose-300 transition hover:bg-rose-500/20 focus:outline-none focus:ring-2 focus:ring-rose-500 disabled:cursor-not-allowed disabled:opacity-60"
              aria-label={`Delete ${monitor.name}`}
            >
              <TrashIcon className="h-4 w-4" aria-hidden="true" />
              {busyId === monitor.id ? 'Deleting...' : 'Delete'}
            </button>
          </div>
        </article>
      ))}
    </div>
  )
}
