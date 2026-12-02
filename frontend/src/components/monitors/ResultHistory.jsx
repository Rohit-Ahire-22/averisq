import { useState } from 'react'

import { getMonitorResultDetail } from '../../api/monitorResults'
import { formatLatency, formatOptional, formatTimestamp } from '../../utils/formatters'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../common/PanelState'
import HistoryPagination from './HistoryPagination'

const ERROR_CATEGORY_LABELS = {
  timeout: 'Timeout',
  network: 'Network failure',
  server_error: 'Server error',
  client_error: 'Client error',
  unexpected_status: 'Unexpected status',
  unknown: 'Unknown failure',
}

export default function ResultHistory({
  monitorId,
  results,
  total,
  limit,
  offset,
  isLoading,
  error,
  filters,
  onFiltersChange,
  onRetry,
  onPrevious,
  onNext,
}) {
  const [selectedResultId, setSelectedResultId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')
  const hasActiveFilters =
    filters.outcome !== 'all' || Boolean(filters.status_class) || filters.range !== 'all'

  async function openDetail(result) {
    setSelectedResultId(result.id)
    setDetail(null)
    setDetailError('')
    setDetailLoading(true)

    try {
      const response = await getMonitorResultDetail(monitorId, result.id)
      setDetail(response.data)
    } catch {
      setDetailError('Unable to load check details.')
    } finally {
      setDetailLoading(false)
    }
  }

  function closeDetail() {
    setSelectedResultId(null)
    setDetail(null)
    setDetailError('')
    setDetailLoading(false)
  }

  function handleFilterChange(event) {
    onFiltersChange({
      ...filters,
      [event.target.name]: event.target.value,
    })
  }

  return (
    <section aria-labelledby="history-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="history-heading"
          className="text-xl font-semibold tracking-tight text-slate-100"
        >
          Monitoring history
        </h2>
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-xs text-slate-500">Newest checks first</p>
        </div>
      </div>

      <div className="mt-4 grid gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:grid-cols-3">
        <div>
          <label htmlFor="history-outcome" className="block text-xs font-medium text-slate-400">
            Outcome
          </label>
          <select
            id="history-outcome"
            name="outcome"
            value={filters.outcome}
            onChange={handleFilterChange}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500 focus:ring-2 focus:ring-sky-500/30"
          >
            <option value="all">All checks</option>
            <option value="success">Successful only</option>
            <option value="failed">Failed only</option>
          </select>
        </div>
        <div>
          <label htmlFor="history-status" className="block text-xs font-medium text-slate-400">
            Status category
          </label>
          <select
            id="history-status"
            name="status_class"
            value={filters.status_class}
            onChange={handleFilterChange}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500 focus:ring-2 focus:ring-sky-500/30"
          >
            <option value="">All statuses</option>
            <option value="2xx">2xx</option>
            <option value="3xx">3xx</option>
            <option value="4xx">4xx</option>
            <option value="5xx">5xx</option>
            <option value="network">Network / no status</option>
          </select>
        </div>
        <div>
          <label htmlFor="history-range" className="block text-xs font-medium text-slate-400">
            Time range
          </label>
          <select
            id="history-range"
            name="range"
            value={filters.range}
            onChange={handleFilterChange}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500 focus:ring-2 focus:ring-sky-500/30"
          >
            <option value="24h">Last 24 hours</option>
            <option value="7d">Last 7 days</option>
            <option value="30d">Last 30 days</option>
            <option value="all">All time</option>
          </select>
        </div>
      </div>

      <div className="mt-4">
        {isLoading ? <LoadingPanel>Loading monitoring history...</LoadingPanel> : null}

        {!isLoading && error ? (
          <ErrorPanel onRetry={onRetry}>{error}</ErrorPanel>
        ) : null}

        {!isLoading && !error && results.length === 0 ? (
          <EmptyPanel title={hasActiveFilters ? 'No matching checks' : 'No results yet'}>
            {hasActiveFilters
              ? 'No checks match the selected filters.'
              : 'No checks have been recorded for this monitor yet.'}
          </EmptyPanel>
        ) : null}

        {!isLoading && !error && results.length > 0 ? (
          <ul className="space-y-3">
            {results.map((result) => {
              const succeeded = result.is_success === true

              return (
                <li
                  key={result.id}
                  className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5"
                >
                  <div className="flex items-start justify-between gap-4">
                    <div className="min-w-0">
                      <p className="text-xs uppercase tracking-wide text-slate-500">
                        Checked at
                      </p>
                      <p className="mt-1 text-sm font-medium text-slate-100">
                        {formatTimestamp(result.checked_at)}
                      </p>
                    </div>
                    <span
                      aria-label={succeeded ? 'Successful check' : 'Failed check'}
                      className={`shrink-0 rounded-full border px-2.5 py-1 text-xs font-medium ${
                        succeeded
                          ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                          : 'border-rose-500/40 bg-rose-500/10 text-rose-300'
                      }`}
                    >
                      {succeeded ? 'Success' : 'Failed'}
                    </span>
                  </div>

                  <dl className="mt-4 grid gap-3 sm:grid-cols-3">
                    <div>
                      <dt className="text-xs uppercase tracking-wide text-slate-500">
                        Status code
                      </dt>
                      <dd className="mt-1 text-sm text-slate-200">
                        {formatOptional(result.status_code)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs uppercase tracking-wide text-slate-500">
                        Latency
                      </dt>
                      <dd className="mt-1 text-sm text-slate-200">
                        {formatLatency(result.response_time_ms)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs uppercase tracking-wide text-slate-500">
                        Error
                      </dt>
                      <dd className="mt-1 break-words text-sm text-slate-300">
                        {formatOptional(result.error_message)}
                      </dd>
                    </div>
                  </dl>

                  <button
                    type="button"
                    onClick={() => openDetail(result)}
                    className="mt-4 rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
                  >
                    View check details
                  </button>
                </li>
              )
            })}
          </ul>
        ) : null}

        {!isLoading && !error && total > 0 ? (
          <HistoryPagination
            total={total}
            limit={limit}
            offset={offset}
            isLoading={isLoading}
            onPrevious={onPrevious}
            onNext={onNext}
          />
        ) : null}
      </div>

      {selectedResultId ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="check-detail-title"
            className="max-h-[calc(100vh-1.5rem)] w-full max-w-xl overflow-y-auto overscroll-contain rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl supports-[height:100dvh]:max-h-[calc(100dvh-1.5rem)]"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 id="check-detail-title" className="text-xl font-semibold text-slate-50">
                  Check details
                </h3>
                <p className="mt-1 text-xs text-slate-500">
                  Available metadata only. Response bodies and headers are not persisted.
                </p>
              </div>
              <button
                type="button"
                onClick={closeDetail}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-300 transition hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
              >
                Close
              </button>
            </div>

            <div className="mt-5">
              {detailLoading ? <LoadingPanel>Loading check details...</LoadingPanel> : null}
              {!detailLoading && detailError ? (
                <ErrorPanel onRetry={() => openDetail({ id: selectedResultId })}>
                  {detailError}
                </ErrorPanel>
              ) : null}
              {!detailLoading && !detailError && detail ? (
                <dl className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Checked at</dt>
                    <dd className="mt-1 text-sm text-slate-200">{formatTimestamp(detail.checked_at)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Outcome</dt>
                    <dd className="mt-1 text-sm text-slate-200">
                      {detail.is_success ? 'Success' : 'Failed'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Status code</dt>
                    <dd className="mt-1 text-sm text-slate-200">{formatOptional(detail.status_code)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Latency</dt>
                    <dd className="mt-1 text-sm text-slate-200">{formatLatency(detail.response_time_ms)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Error category</dt>
                    <dd className="mt-1 text-sm text-slate-200">
                      {detail.is_success
                        ? 'None'
                        : ERROR_CATEGORY_LABELS[detail.error_category] || 'Unknown failure'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Monitor</dt>
                    <dd className="mt-1 break-words text-sm text-slate-200">{detail.monitor_name}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Endpoint</dt>
                    <dd className="mt-1 break-all text-sm text-slate-200">{detail.monitor_url}</dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-xs uppercase tracking-wide text-slate-500">Error message</dt>
                    <dd className="mt-1 break-words text-sm text-slate-200">
                      {formatOptional(detail.error_message)}
                    </dd>
                  </div>
                </dl>
              ) : null}
            </div>
          </section>
        </div>
      ) : null}
    </section>
  )
}
