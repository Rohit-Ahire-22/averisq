import {
  EmptyPanel,
  ErrorPanel,
  LoadingPanel,
} from '../common/PanelState'
import Notice from '../common/Notice'
import {
  formatAvailability,
  formatBucketLabel,
  formatCount,
  formatLatency,
  formatSuccessRate,
  formatHealth,
  formatRelativeTime,
  formatTimestamp,
} from '../../utils/formatters'
import ChartFrame from './ChartFrame'
import KpiCard from './KpiCard'
import LineChart from './LineChart'
import LiveRecentChecksChart from './LiveRecentChecksChart'
import MonitorHealthPanel from './MonitorHealthPanel'
import StackedBarChart from './StackedBarChart'
import TimeRangeSelector from './TimeRangeSelector'
import { CHART_COLORS, uptimeTone } from './chartVisuals'

const STATUS_SERIES = [
  { key: 'successful_checks', label: 'Successful', color: CHART_COLORS.emerald, shape: 'bar' },
  { key: 'failed_checks', label: 'Failed', color: CHART_COLORS.coral, shape: 'bar' },
]

const UPTIME_SERIES = [
  { label: 'Healthy bucket', color: CHART_COLORS.emerald },
  { label: 'Degraded bucket', color: CHART_COLORS.amber },
  { label: 'Failed bucket', color: CHART_COLORS.coral },
]

const ACTIVITY_SERIES = [
  { label: 'Checks', color: CHART_COLORS.amber, shape: 'bar' },
]

const LIVE_STATUS_SERIES = [
  { label: 'Successful', color: CHART_COLORS.emerald },
  { label: 'Failed', color: CHART_COLORS.coral },
]

const CONNECTION_LABELS = {
  connected: 'Live',
  connecting: 'Connecting',
  reconnecting: 'Reconnecting',
  disconnected: 'Offline',
  unauthorized: 'Session expired',
  closed: 'Offline',
  idle: 'Idle',
}

function connectionClass(status) {
  if (status === 'connected') return 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
  if (status === 'connecting' || status === 'reconnecting') {
    return 'border-amber-500/40 bg-amber-500/10 text-amber-300'
  }
  return 'border-rose-500/40 bg-rose-500/10 text-rose-300'
}

function connectionDot(status) {
  if (status === 'connected') return 'bg-emerald-400 shadow-[0_0_8px_2px_rgba(52,211,153,0.55)]'
  if (status === 'connecting' || status === 'reconnecting') return 'bg-amber-400'
  return 'bg-rose-400'
}

function bucketDetails(item) {
  const rows = [
    `${formatCount(item.total_checks)} checks`,
    `Success ${formatSuccessRate(item.success_rate_percentage)}`,
  ]
  if (item.insufficient_observations) rows.push('Insufficient observations')
  return rows
}

function latencyDetails(item) {
  return [
    `Min ${formatLatency(item.min_response_time_ms)}`,
    `Max ${formatLatency(item.max_response_time_ms)}`,
    `p95 ${formatLatency(item.p95_response_time_ms)}`,
    ...bucketDetails(item),
  ]
}

function MonitorComparison({ monitors = [] }) {
  if (monitors.length === 0) return null

  const ordered = [...monitors].sort((left, right) => {
    const leftScore = left.uptime_percentage ?? -1
    const rightScore = right.uptime_percentage ?? -1
    return rightScore - leftScore
  })

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5">
      <h3 className="text-sm font-semibold text-slate-100">Monitor comparison</h3>
      <p className="mt-1 text-xs text-slate-400">
        Ranked by observed uptime in the selected range. Health reflects the latest streaks and open incidents.
      </p>
      <div
        className="mt-4 overflow-x-auto"
        role="region"
        aria-label="Monitor comparison table; scroll horizontally on small screens"
        tabIndex={0}
      >
        <table className="w-full min-w-[640px] border-collapse text-left text-xs">
          <thead className="text-slate-400">
            <tr>
              <th className="border-b border-slate-800 pb-2 font-medium">Monitor</th>
              <th className="border-b border-slate-800 pb-2 font-medium">Health</th>
              <th className="border-b border-slate-800 pb-2 font-medium">Success</th>
              <th className="border-b border-slate-800 pb-2 font-medium">Uptime</th>
              <th className="border-b border-slate-800 pb-2 font-medium">p95</th>
              <th className="border-b border-slate-800 pb-2 font-medium">Last check</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800 text-slate-200">
            {ordered.map((monitor) => (
              <tr key={monitor.monitor_id}>
                <td className="py-2.5 pr-3 font-medium">{monitor.name}</td>
                <td className="py-2.5 pr-3">{formatHealth(monitor.health)}</td>
                <td className="py-2.5 pr-3">{formatSuccessRate(monitor.success_rate_percentage)}</td>
                <td className="py-2.5 pr-3">{formatAvailability(monitor.uptime_percentage)}</td>
                <td className="py-2.5 pr-3">{formatLatency(monitor.p95_response_time_ms)}</td>
                <td className="py-2.5">{formatTimestamp(monitor.last_check_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export default function AnalyticsSection({
  analytics,
  isLoading,
  error,
  refreshError = '',
  onRetry,
  range,
  onRangeChange,
  recentChecks,
  recentLoading = false,
  connectionStatus = 'idle',
  scope = 'global',
  showComparison = scope === 'global',
}) {
  const kpis = analytics?.kpis ?? {}
  const series = Array.isArray(analytics?.series) ? analytics.series : []
  const connectionLabel = CONNECTION_LABELS[connectionStatus] || 'Offline'
  const live = connectionStatus === 'connected'
  const checks = recentChecks ?? analytics?.recent_checks ?? []
  const monitors = analytics?.monitor ? [analytics.monitor] : analytics?.monitors ?? []
  const heading = scope === 'monitor' ? 'Monitor health analytics' : 'API health overview'
  const headingDescription =
    scope === 'monitor'
      ? 'Calculated from persisted checks for this monitor and its incident lifecycle.'
      : 'Calculated from persisted check results for monitors owned by your account.'

  return (
    <section className="mt-10" aria-labelledby="analytics-heading">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-cyan-300">Monitoring analytics</p>
          <h2 id="analytics-heading" className="mt-1 text-xl font-semibold text-slate-50">
            {heading}
          </h2>
          <p className="mt-1 text-sm text-slate-400">{headingDescription}</p>
        </div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <span
            data-testid="analytics-connection"
            aria-live="polite"
            className={`inline-flex items-center gap-2 self-start rounded-full border px-2.5 py-1 text-xs font-medium sm:self-auto ${connectionClass(connectionStatus)}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${connectionDot(connectionStatus)}`} aria-hidden="true" />
            {connectionLabel}
          </span>
          <TimeRangeSelector value={range} onChange={onRangeChange} disabled={isLoading} />
        </div>
      </div>

      <div className="mt-5">
        {isLoading ? <LoadingPanel label="analytics">Loading analytics...</LoadingPanel> : null}
        {!isLoading && error ? <ErrorPanel onRetry={onRetry}>{error}</ErrorPanel> : null}
      </div>

      {!isLoading && !error && analytics ? (
        <div className="mt-5 space-y-5">
          {!live ? (
            <Notice tone="warning">
              Live updates are paused. Values below are the last persisted snapshot, not a live feed.
            </Notice>
          ) : null}
          {refreshError ? <Notice tone="warning">{refreshError}</Notice> : null}
          <Notice tone="info">
            Data freshness: generated {formatRelativeTime(analytics.generated_at)}. Values are persisted measurements, not inferred.
          </Notice>

          {kpis.insufficient_history ? (
            <Notice tone="info">
              Insufficient monitoring history for this range. Only{' '}
              {formatCount(series.filter((point) => point.total_checks > 0).length)} of{' '}
              {formatCount(series.length)} time buckets contain checks ({formatAvailability(kpis.coverage_percentage)} observed).
            </Notice>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-4">
            <KpiCard label="Total monitors" value={formatCount(kpis.total_monitors)} hint={`${formatCount(kpis.enabled_monitors)} active · ${formatCount(kpis.paused_monitors)} paused`} />
            <KpiCard
              label="Healthy monitors"
              value={formatCount(kpis.healthy_monitors)}
              hint={`${formatCount(kpis.degraded_monitors)} degraded · ${formatCount(kpis.unhealthy_monitors)} unhealthy · ${formatCount(kpis.unknown_health_monitors)} unknown`}
              tone={kpis.unhealthy_monitors > 0 ? 'danger' : 'success'}
            />
            <KpiCard label="Total checks" value={formatCount(kpis.total_checks)} hint={`${formatCount(kpis.successful_checks)} successful · ${formatCount(kpis.failed_checks)} failed`} />
            <KpiCard label="Success rate" value={formatSuccessRate(kpis.success_rate_percentage)} hint="Successful checks / total checks" />
            <KpiCard label="Failure rate" value={formatSuccessRate(kpis.failure_rate_percentage)} hint="Complement of success rate" />
            <KpiCard label="Observed uptime" value={formatAvailability(kpis.uptime_percentage)} hint="Buckets with no failures / observed buckets" />
            <KpiCard label="Average response time" value={formatLatency(kpis.average_response_time_ms)} hint="Successful checks only" />
            <KpiCard label="p50 response time" value={formatLatency(kpis.p50_response_time_ms)} hint="Successful checks only" />
            <KpiCard label="p95 response time" value={formatLatency(kpis.p95_response_time_ms)} hint="Successful checks only" />
            <KpiCard label="Last check" value={formatTimestamp(kpis.last_check_at)} hint={formatBucketLabel(analytics.to || analytics.range_end)} />
          </div>

          <ChartFrame
            eyebrow="Live check feed"
            title="Recent check results"
            description="Individual persisted checks in chronological order. Failed checks keep their own marker and are not treated as successful latency measurements."
            legend={LIVE_STATUS_SERIES}
            badge={`Last ${formatCount(checks.length)} checks`}
          >
            <LiveRecentChecksChart checks={checks} isLoading={recentLoading} />
          </ChartFrame>

          {kpis.total_checks === 0 ? (
            <EmptyPanel title="No check history in this range">
              {scope === 'monitor'
                ? 'This monitor has no recorded checks in the selected time range yet.'
                : 'Monitors are listed below, but Averisq has not recorded any checks in the selected time range yet.'}
            </EmptyPanel>
          ) : (
            <div className="grid gap-4 xl:grid-cols-2 xl:gap-5">
              <ChartFrame
                title="Uptime over time"
                description="Share of observed buckets with no failed checks. Empty buckets are excluded; step segments show the observed state of each bucket."
                legend={UPTIME_SERIES}
              >
                <LineChart
                  data={series}
                  valueKey="uptime_percentage"
                  label="Observed uptime"
                  unit="percent"
                  color={CHART_COLORS.emerald}
                  formatValue={(value) => `${value}%`}
                  formatX={formatBucketLabel}
                  details={bucketDetails}
                  variant="step"
                  colorForPoint={(value) => uptimeTone(value).color}
                />
              </ChartFrame>

              <ChartFrame
                title="Response-time trend"
                description="Average response time of successful checks per bucket, with min, max, and p95 available in the tooltip."
              >
                <LineChart
                  data={series}
                  valueKey="average_response_time_ms"
                  label="Average response time"
                  unit="ms"
                  color={CHART_COLORS.cyan}
                  formatValue={(value) => `${Math.round(value)} ms`}
                  formatX={formatBucketLabel}
                  details={latencyDetails}
                />
              </ChartFrame>

              <ChartFrame
                title="Successful vs failed checks"
                description="Check outcomes per time bucket with success rate and observation status in the tooltip."
                legend={STATUS_SERIES}
              >
                <StackedBarChart
                  data={series}
                  series={STATUS_SERIES}
                  label="Checks by status"
                  formatValue={formatCount}
                  formatX={formatBucketLabel}
                  details={bucketDetails}
                />
              </ChartFrame>

              <ChartFrame
                title="Check activity"
                description="Total checks recorded in each time bucket."
                legend={ACTIVITY_SERIES}
              >
                <LineChart
                  data={series}
                  valueKey="total_checks"
                  label="Check volume"
                  unit="checks"
                  color={CHART_COLORS.amber}
                  formatValue={formatCount}
                  formatX={formatBucketLabel}
                  details={bucketDetails}
                  variant="bars"
                />
              </ChartFrame>
            </div>
          )}

          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5">
            <h3 className="text-sm font-semibold text-slate-100">Current monitor health</h3>
            <p className="mt-1 text-xs text-slate-400">
              Derived from checks in the selected range and currently open incidents. Paused monitors are shown explicitly; monitor status only controls scheduling.
            </p>
            <div className="mt-4">
              <MonitorHealthPanel monitors={monitors} />
            </div>
          </section>

          {showComparison ? <MonitorComparison monitors={monitors} /> : null}

          <details className="rounded-xl border border-slate-800 bg-slate-900/40 p-4 text-sm">
            <summary className="cursor-pointer font-medium text-slate-200">
              Metric definitions
            </summary>
            <dl className="mt-3 space-y-3 text-xs leading-5 text-slate-400">
              {Object.entries(analytics.definitions || {}).map(([key, definition]) => (
                <div key={key}>
                  <dt className="font-semibold text-slate-300">
                    {key.replaceAll('_', ' ')}
                  </dt>
                  <dd>{definition}</dd>
                </div>
              ))}
            </dl>
          </details>
        </div>
      ) : null}
    </section>
  )
}
