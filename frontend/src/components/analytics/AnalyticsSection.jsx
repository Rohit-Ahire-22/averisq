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
  { key: 'failed_checks', label: 'Failed', color: CHART_COLORS.rose, shape: 'bar' },
]

const UPTIME_SERIES = [
  { label: 'Healthy bucket', color: CHART_COLORS.emerald },
  { label: 'Degraded bucket', color: CHART_COLORS.amber },
  { label: 'Failed bucket', color: CHART_COLORS.rose },
]

const ACTIVITY_SERIES = [
  { label: 'Checks', color: CHART_COLORS.amber, shape: 'bar' },
]

const LIVE_STATUS_SERIES = [
  { label: 'Successful', color: CHART_COLORS.emerald },
  { label: 'Failed', color: CHART_COLORS.rose },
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
  if (status === 'connected') return 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
  if (status === 'connecting' || status === 'reconnecting') {
    return 'border-amber-500/35 bg-amber-500/10 text-amber-300'
  }
  return 'border-rose-500/35 bg-rose-500/10 text-rose-300'
}

function connectionDot(status) {
  if (status === 'connected') return 'bg-emerald-400 shadow-[0_0_8px_1px_rgba(52,211,153,0.6)]'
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

function rangeLabel(range) {
  if (range === '7d') return '7-day'
  if (range === '30d') return '30-day'
  return '24-hour'
}

function formatXAxisTimestamp(value, range, showDate = false) {
  if (typeof value !== 'string' && typeof value !== 'number') return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'

  if (range === '24h' && !showDate) {
    return date.toLocaleTimeString(undefined, {
      hour: '2-digit',
      minute: '2-digit',
    })
  }
  return formatBucketLabel(value)
}

function MonitorComparison({ monitors = [] }) {
  if (monitors.length === 0) return null

  const ordered = [...monitors].sort((left, right) => {
    const leftScore = left.uptime_percentage ?? -1
    const rightScore = right.uptime_percentage ?? -1
    return rightScore - leftScore
  })

  return (
    <section className="ui-card p-5 sm:p-6">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
        <div>
          <h3 className="text-base font-semibold text-slate-100">Monitor comparison</h3>
          <p className="mt-1 text-xs text-slate-400">
            Ranked by observed uptime in the selected range. Health reflects the latest streaks and open incidents.
          </p>
        </div>
      </div>
      <div
        className="mt-4 overflow-x-auto"
        role="region"
        aria-label="Monitor comparison table; scroll horizontally on small screens"
        tabIndex={0}
      >
        <table className="w-full min-w-[640px] border-collapse text-left text-xs">
          <thead className="text-slate-400">
            <tr>
              <th className="border-b border-slate-800 pb-2.5 font-medium">Monitor</th>
              <th className="border-b border-slate-800 pb-2.5 font-medium">Health</th>
              <th className="border-b border-slate-800 pb-2.5 font-medium">Success</th>
              <th className="border-b border-slate-800 pb-2.5 font-medium">Uptime</th>
              <th className="border-b border-slate-800 pb-2.5 font-medium">p95</th>
              <th className="border-b border-slate-800 pb-2.5 font-medium">Last check</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/80 text-slate-200 tabular-nums">
            {ordered.map((monitor) => (
              <tr key={monitor.monitor_id} className="transition hover:bg-slate-800/30">
                <td className="py-3 pr-3 font-medium text-slate-100">{monitor.name}</td>
                <td className="py-3 pr-3">{formatHealth(monitor.health)}</td>
                <td className="py-3 pr-3">{formatSuccessRate(monitor.success_rate_percentage)}</td>
                <td className="py-3 pr-3 font-medium">{formatAvailability(monitor.uptime_percentage)}</td>
                <td className="py-3 pr-3">{formatLatency(monitor.p95_response_time_ms)}</td>
                <td className="py-3 text-slate-400">{formatTimestamp(monitor.last_check_at)}</td>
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

  const observedBuckets = series.filter((point) => point.total_checks > 0).length
  const latencySummary = [
    { label: 'Mean latency', value: formatLatency(kpis.average_response_time_ms), tone: 'text-sky-300' },
    { label: 'Median (p50)', value: formatLatency(kpis.p50_response_time_ms) },
    { label: '95th pct (p95)', value: formatLatency(kpis.p95_response_time_ms) },
    { label: 'Observed buckets', value: `${formatCount(observedBuckets)} / ${formatCount(series.length)}` },
  ]
  const uptimeSummary = [
    {
      label: 'Uptime',
      value: formatAvailability(kpis.uptime_percentage),
      tone:
        typeof kpis.uptime_percentage === 'number'
          ? kpis.uptime_percentage >= 99
            ? 'text-emerald-300'
            : kpis.uptime_percentage > 0
              ? 'text-amber-300'
              : 'text-rose-300'
          : 'text-slate-300',
    },
    { label: 'Pass rate', value: formatSuccessRate(kpis.success_rate_percentage) },
    { label: 'Passed', value: formatCount(kpis.successful_checks), tone: 'text-emerald-300' },
    { label: 'Failures', value: formatCount(kpis.failed_checks), tone: kpis.failed_checks > 0 ? 'text-rose-300' : 'text-slate-300' },
  ]

  return (
    <section className="mt-8" aria-labelledby="analytics-heading">
      <div className="flex flex-col gap-4 border-b border-slate-800/80 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="ui-eyebrow">Monitoring analytics</p>
          <h2 id="analytics-heading" className="mt-1 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl">
            {heading}
          </h2>
          <p className="mt-1 text-sm text-slate-400">{headingDescription}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span
            data-testid="analytics-connection"
            aria-live="polite"
            className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-medium ${connectionClass(connectionStatus)}`}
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
        <div className="mt-5 space-y-6">
          {!live || refreshError || kpis.insufficient_history || analytics.data_complete === false ? (
            <div className="space-y-2.5">
              {!live ? (
                <Notice tone="warning">
                  Live updates are paused. Values below are the last persisted snapshot, not a live feed.
                </Notice>
              ) : null}
              {refreshError ? <Notice tone="warning">{refreshError}</Notice> : null}
              {analytics.data_complete === false ? (
                <Notice tone="info">
                  Partial historical window: some older measurements fall outside the retained window and are shown as available counts only.
                </Notice>
              ) : null}
              {kpis.insufficient_history ? (
                <Notice tone="info">
                  Insufficient monitoring history for this range. Only{' '}
                  {formatCount(observedBuckets)} of{' '}
                  {formatCount(series.length)} time buckets contain checks ({formatAvailability(kpis.coverage_percentage)} observed).
                </Notice>
              ) : null}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800/80 bg-slate-900/45 px-4 py-2.5 text-xs text-slate-400">
            <span className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full bg-sky-400" aria-hidden="true" />
              Data freshness: generated {formatRelativeTime(analytics.generated_at)}. Values are persisted measurements, not inferred.
            </span>
            <span className="text-slate-500 tabular-nums">
              {rangeLabel(range)} window · {formatCount(series.length)} buckets
            </span>
          </div>

          <div className="grid gap-3 grid-cols-2 sm:gap-4 md:grid-cols-3 xl:grid-cols-5">
            <KpiCard
              label="Total monitors"
              value={formatCount(kpis.total_monitors)}
              hint={`${formatCount(kpis.enabled_monitors)} active · ${formatCount(kpis.paused_monitors)} paused`}
            />
            <KpiCard
              label="Healthy monitors"
              value={formatCount(kpis.healthy_monitors)}
              hint={`${formatCount(kpis.degraded_monitors)} degraded · ${formatCount(kpis.unhealthy_monitors)} unhealthy · ${formatCount(kpis.unknown_health_monitors)} unknown`}
              tone={kpis.unhealthy_monitors > 0 ? 'danger' : kpis.degraded_monitors > 0 ? 'warning' : 'success'}
            />
            <KpiCard
              label="Observed uptime"
              value={formatAvailability(kpis.uptime_percentage)}
              hint="Buckets with no failures / observed buckets"
              tone={
                typeof kpis.uptime_percentage === 'number'
                  ? kpis.uptime_percentage >= 99
                    ? 'success'
                    : kpis.uptime_percentage > 0
                      ? 'warning'
                      : 'danger'
                  : 'default'
              }
            />
            <KpiCard
              label="Success rate"
              value={formatSuccessRate(kpis.success_rate_percentage)}
              hint="Successful checks / total checks"
            />
            <KpiCard
              label="Failure rate"
              value={formatSuccessRate(kpis.failure_rate_percentage)}
              hint="Complement of success rate"
              tone={kpis.failed_checks > 0 ? 'danger' : 'default'}
            />
            <KpiCard
              label="Total checks"
              value={formatCount(kpis.total_checks)}
              hint={`${formatCount(kpis.successful_checks)} successful · ${formatCount(kpis.failed_checks)} failed`}
            />
            <KpiCard
              label="Average response time"
              value={formatLatency(kpis.average_response_time_ms)}
              hint="Successful checks only"
            />
            <KpiCard
              label="p50 response time"
              value={formatLatency(kpis.p50_response_time_ms)}
              hint="Successful checks only"
            />
            <KpiCard
              label="p95 response time"
              value={formatLatency(kpis.p95_response_time_ms)}
              hint="Successful checks only"
            />
            <KpiCard
              label="Last check"
              value={formatTimestamp(kpis.last_check_at)}
              hint={formatBucketLabel(analytics.to || analytics.range_end)}
            />
          </div>

          {kpis.total_checks === 0 ? (
            <EmptyPanel title="No check history in this range">
              {scope === 'monitor'
                ? 'This monitor has no recorded checks in the selected time range yet.'
                : 'Monitors are listed below, but Averisq has not recorded any checks in the selected time range yet.'}
            </EmptyPanel>
          ) : (
            <div className="space-y-5">
              <div className="grid gap-5 xl:grid-cols-2">
                <ChartFrame
                  eyebrow={`${rangeLabel(range)} availability`}
                  title="Uptime over time"
                  description="Share of observed buckets with no failed checks. Empty buckets are shown as baseline markers rather than interpolated."
                  legend={UPTIME_SERIES}
                  summary={uptimeSummary}
                  className={scope === 'monitor' ? 'xl:col-span-2' : ''}
                >
                  <LineChart
                    data={series}
                    valueKey="uptime_percentage"
                    label="Observed uptime"
                    unit="percent"
                    color={CHART_COLORS.emerald}
                    formatValue={(value) => `${Math.round(value)}%`}
                    formatX={(value) => formatXAxisTimestamp(value, range)}
                    details={bucketDetails}
                    variant="step"
                    colorForPoint={(value) => uptimeTone(value).color}
                    fixedDomain={[0, 100]}
                    heightClass={scope === 'monitor' ? 'h-72 sm:h-80' : 'h-64 sm:h-72'}
                  />
                </ChartFrame>

                <ChartFrame
                  eyebrow={`${rangeLabel(range)} latency`}
                  title="Response-time trend"
                  description="Average response time of successful checks per bucket. Buckets with failures are marked in red; hover for min, max, and p95."
                  summary={latencySummary}
                  className={scope === 'monitor' ? 'xl:col-span-2' : ''}
                >
                  <LineChart
                    data={series}
                    valueKey="average_response_time_ms"
                    label="Average response time"
                    unit="ms"
                    color={CHART_COLORS.cyan}
                    formatValue={(value) => `${Math.round(value)} ms`}
                    formatX={(value) => formatXAxisTimestamp(value, range)}
                    details={latencyDetails}
                    heightClass={scope === 'monitor' ? 'h-72 sm:h-80' : 'h-64 sm:h-72'}
                  />
                </ChartFrame>
              </div>

              <div className="grid gap-5 xl:grid-cols-2">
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
                    formatX={(value) => formatXAxisTimestamp(value, range)}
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
                    formatValue={(value) => formatCount(Math.round(value))}
                    formatX={(value) => formatXAxisTimestamp(value, range)}
                    details={bucketDetails}
                    variant="bars"
                  />
                </ChartFrame>
              </div>
            </div>
          )}

          <ChartFrame
            eyebrow="Live check feed"
            title="Recent check results"
            description="Individual persisted checks in chronological order. Failed checks keep their own diamond marker and are not treated as successful latency measurements."
            legend={LIVE_STATUS_SERIES}
            badge={`Last ${formatCount(checks.length)} checks`}
          >
            <LiveRecentChecksChart checks={checks} isLoading={recentLoading} />
          </ChartFrame>

          <section className="ui-card p-5 sm:p-6">
            <h3 className="text-base font-semibold text-slate-100">Current monitor health</h3>
            <p className="mt-1 text-xs text-slate-400">
              Derived from checks in the selected range and currently open incidents. Paused monitors are shown explicitly; monitor status only controls scheduling.
            </p>
            <div className="mt-4">
              <MonitorHealthPanel monitors={monitors} />
            </div>
          </section>

          {showComparison ? <MonitorComparison monitors={monitors} /> : null}

          <details className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-4 text-sm">
            <summary className="cursor-pointer font-medium text-slate-200 hover:text-slate-50">
              Metric definitions
            </summary>
            <dl className="mt-3 grid gap-3 text-xs leading-5 text-slate-400 sm:grid-cols-2">
              {Object.entries(analytics.definitions || {}).map(([key, definition]) => (
                <div key={key} className="rounded-lg border border-slate-800/70 bg-slate-950/40 p-3">
                  <dt className="font-semibold capitalize text-slate-200">
                    {key.replaceAll('_', ' ')}
                  </dt>
                  <dd className="mt-1">{definition}</dd>
                </div>
              ))}
            </dl>
          </details>
        </div>
      ) : null}
    </section>
  )
}
