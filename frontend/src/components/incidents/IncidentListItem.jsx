import { Link } from 'react-router-dom'

import { formatIncidentDuration, formatOptional, formatTimestamp } from '../../utils/formatters'
import IncidentStatusBadge from './IncidentStatusBadge'

const statusTones = {
  open: { bg: 'rose-500/10', text: 'rose-300', border: 'rose-500/40' },
  resolved: { bg: 'emerald-500/10', text: 'emerald-300', border: 'emerald-500/40' },
}

export default function IncidentListItem({ incident, monitorName }) {
  const tone = statusTones[incident.status.toLowerCase()] || statusTones.resolved

  return (
    <li
      className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5"
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <IncidentStatusBadge status={incident.status} />
            <p className="text-sm text-slate-400">
              Monitor:{' '}
              {monitorName ? (
                <Link to={`/monitors/${incident.monitor_id}`} className="text-sky-400 hover:text-sky-300">
                  {monitorName}
                </Link>
              ) : (
                <Link to={`/monitors/${incident.monitor_id}`} className="text-sky-400 hover:text-sky-300">
                  {incident.monitor_id}
                </Link>
              )}
            </p>
          </div>

          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Opened</dt>
              <dd className="mt-1 text-sm text-slate-200">{formatTimestamp(incident.opened_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Resolved</dt>
              <dd className="mt-1 text-sm text-slate-200">{formatTimestamp(incident.resolved_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Duration</dt>
              <dd className="mt-1 text-sm text-slate-200">{formatIncidentDuration(incident.opened_at, incident.resolved_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-slate-500">Failure reason</dt>
              <dd className="mt-1 break-words text-sm text-slate-200">{formatOptional(incident.failure_reason)}</dd>
            </div>
          </dl>
        </div>

        <Link
          to={`/incidents/${incident.id}`}
          className={`shrink-0 rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500 ${tone.border}`}
          aria-label={`View incident ${incident.id}`}
        >
          View details
        </Link>
      </div>
    </li>
  )
}
