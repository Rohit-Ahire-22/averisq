import { Link } from 'react-router-dom'

import { ExternalLinkIcon } from '../common/Icons'
import { formatIncidentDuration, formatOptional, formatTimestamp } from '../../utils/formatters'
import IncidentStatusBadge from './IncidentStatusBadge'

const statusTones = {
  open: { border: 'border-rose-500/35' },
  resolved: { border: 'border-slate-800/90' },
}

export default function IncidentListItem({ incident, monitorName }) {
  const tone = statusTones[incident.status.toLowerCase()] || statusTones.resolved

  return (
    <li
      className={`ui-card p-4 sm:p-5 transition hover:border-slate-700 ${tone.border}`}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1 space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <IncidentStatusBadge status={incident.status} />
            <p className="text-sm text-slate-400">
              Monitor:{' '}
              <Link
                to={`/monitors/${incident.monitor_id}`}
                className="font-medium text-sky-400 hover:text-sky-300 focus:outline-none focus:underline"
              >
                {monitorName || incident.monitor_id}
              </Link>
            </p>
          </div>

          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                Opened
              </dt>
              <dd className="mt-1 text-sm tabular-nums text-slate-200">
                {formatTimestamp(incident.opened_at)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                Resolved
              </dt>
              <dd className="mt-1 text-sm tabular-nums text-slate-200">
                {formatTimestamp(incident.resolved_at)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                Duration
              </dt>
              <dd className="mt-1 text-sm font-medium tabular-nums text-slate-200">
                {formatIncidentDuration(incident.opened_at, incident.resolved_at)}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                Failure reason
              </dt>
              <dd className="mt-1 break-words text-sm text-slate-200">
                {formatOptional(incident.failure_reason)}
              </dd>
            </div>
          </dl>
        </div>

        <Link
          to={`/incidents/${incident.id}`}
          className="btn-secondary shrink-0 px-3 py-2"
          aria-label={`View incident ${incident.id}`}
        >
          <ExternalLinkIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
          View details
        </Link>
      </div>
    </li>
  )
}
