import { formatIncidentStatus } from '../../utils/formatters'

export default function IncidentStatusBadge({ status }) {
  const isOpen = status === 'OPEN'
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium ${
        isOpen
          ? 'border-rose-500/40 bg-rose-500/10 text-rose-300'
          : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
      }`}
      aria-label={`Incident status: ${formatIncidentStatus(status)}`}
    >
      <span aria-hidden="true" className={`mr-1.5 h-1.5 w-1.5 rounded-full ${isOpen ? 'bg-rose-400' : 'bg-emerald-400'}`} />
      {formatIncidentStatus(status)}
    </span>
  )
}
