import { formatCount, formatLatency, formatSuccessRate } from '../../utils/formatters'
import { ErrorPanel, LoadingPanel } from '../common/PanelState'
import StatisticsCard from './StatisticsCard'

export default function MonitorStatistics({ statistics, isLoading, error, onRetry }) {
  return (
    <section aria-labelledby="statistics-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="ui-eyebrow">All-time summary</p>
          <h2
            id="statistics-heading"
            className="mt-1 text-xl font-semibold tracking-tight text-slate-50"
          >
            Statistics
          </h2>
        </div>
        <p className="text-xs text-slate-400">All checks recorded for this monitor</p>
      </div>

      <div className="mt-4">
        {isLoading ? <LoadingPanel>Loading statistics...</LoadingPanel> : null}

        {!isLoading && error ? (
          <ErrorPanel onRetry={onRetry}>{error}</ErrorPanel>
        ) : null}

        {!isLoading && !error && statistics ? (
          <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-5">
            <StatisticsCard label="Total checks" value={formatCount(statistics.total_checks)} />
            <StatisticsCard
              label="Successful checks"
              value={formatCount(statistics.successful_checks)}
              tone="success"
            />
            <StatisticsCard
              label="Failed checks"
              value={formatCount(statistics.failed_checks)}
              tone="danger"
            />
            <StatisticsCard
              label="Success rate"
              value={formatSuccessRate(statistics.success_rate_percentage)}
              hint="Backend-calculated percentage"
            />
            <StatisticsCard
              label="Average latency"
              value={formatLatency(statistics.average_response_time_ms)}
              hint="Mean response time across all checks"
            />
          </div>
        ) : null}
      </div>
    </section>
  )
}
