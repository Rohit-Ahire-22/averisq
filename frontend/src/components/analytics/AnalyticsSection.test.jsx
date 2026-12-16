import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import AnalyticsSection from './AnalyticsSection'

const START = '2026-01-01T12:00:00.000Z'
const END = '2026-01-02T12:00:00.000Z'

function seriesPoint(overrides = {}) {
  return {
    bucket_start: START,
    bucket_end: '2026-01-01T13:00:00.000Z',
    total_checks: 0,
    successful_checks: 0,
    failed_checks: 0,
    success_rate_percentage: null,
    average_response_time_ms: null,
    min_response_time_ms: null,
    max_response_time_ms: null,
    p95_response_time_ms: null,
    uptime_percentage: null,
    insufficient_observations: false,
    ...overrides,
  }
}

function analytics(overrides = {}) {
  return {
    range: '24h',
    from: START,
    to: END,
    bucket_minutes: 5,
    generated_at: END,
    definitions: {},
    kpis: {
      total_monitors: 2,
      enabled_monitors: 2,
      healthy_monitors: 1,
      degraded_monitors: 0,
      unhealthy_monitors: 0,
      monitors_without_data: 1,
      total_checks: 4,
      successful_checks: 3,
      failed_checks: 1,
      success_rate_percentage: 75,
      failure_rate_percentage: 25,
      uptime_percentage: 100,
      coverage_percentage: 8.33,
      average_response_time_ms: 180,
      p50_response_time_ms: 165,
      p95_response_time_ms: 240,
      paused_monitors: 0,
      unknown_health_monitors: 0,
      last_check_at: END,
      insufficient_history: false,
      ...overrides.kpis,
    },
    monitor: overrides.monitor ?? null,
    monitors: overrides.monitors ?? [
      {
        monitor_id: '11111111-1111-1111-1111-111111111111',
        name: 'Primary API',
        enabled: true,
        health: 'healthy',
        open_incidents: 0,
        total_checks: 4,
        successful_checks: 3,
        failed_checks: 1,
        success_rate_percentage: 75,
        uptime_percentage: 100,
        average_response_time_ms: 180,
        p50_response_time_ms: 165,
        p95_response_time_ms: 240,
        insufficient_history: false,
        last_check_at: END,
      },
    ],
    recent_checks: overrides.recent_checks ?? [],
    series: overrides.series ?? [
      seriesPoint(),
      seriesPoint({
        bucket_start: '2026-01-01T13:00:00.000Z',
        bucket_end: '2026-01-01T14:00:00.000Z',
        total_checks: 2,
        successful_checks: 2,
        failed_checks: 0,
        success_rate_percentage: 100,
        average_response_time_ms: 150,
        min_response_time_ms: 120,
        max_response_time_ms: 180,
        p95_response_time_ms: 190,
        uptime_percentage: 100,
      }),
      seriesPoint({
        bucket_start: '2026-01-01T14:00:00.000Z',
        bucket_end: '2026-01-01T15:00:00.000Z',
        total_checks: 2,
        successful_checks: 1,
        failed_checks: 1,
        success_rate_percentage: 50,
        average_response_time_ms: 210,
        min_response_time_ms: 190,
        max_response_time_ms: 230,
        p95_response_time_ms: 240,
        uptime_percentage: 0,
      }),
    ],
  }
}

function renderSection(props = {}) {
  return render(
    <AnalyticsSection
      analytics={analytics()}
      isLoading={false}
      error=""
      onRetry={vi.fn()}
      range="24h"
      onRangeChange={vi.fn()}
      {...props}
    />,
  )
}

const RECENT_CHECKS = [
  {
    check_id: 'check-success',
    monitor_id: '11111111-1111-1111-1111-111111111111',
    monitor_name: 'Primary API',
    checked_at: '2026-01-01T12:00:00.000Z',
    response_time_ms: 120,
    is_success: true,
    status_code: 200,
    endpoint: '/health',
    error_message: null,
  },
  {
    check_id: 'check-failure',
    monitor_id: '11111111-1111-1111-1111-111111111111',
    monitor_name: 'Primary API',
    checked_at: '2026-01-01T12:05:00.000Z',
    response_time_ms: 340,
    is_success: false,
    status_code: 503,
    endpoint: '/health',
    error_message: 'HTTP 503: Service Unavailable',
  },
]

describe('AnalyticsSection', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('renders persisted-data KPIs, charts, and monitor health', () => {
    renderSection()

    expect(screen.getByRole('heading', { name: 'API health overview' })).toBeInTheDocument()
    expect(screen.getByText('Total checks')).toBeInTheDocument()
    expect(screen.getByText('Observed uptime')).toBeInTheDocument()
    expect(screen.getAllByText('75%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('100%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('180 ms').length).toBeGreaterThan(0)
    expect(screen.getByText('Failure rate')).toBeInTheDocument()
    expect(screen.getByText('p50 response time')).toBeInTheDocument()
    expect(screen.getByText(/Data freshness: generated/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Monitor comparison' })).toBeInTheDocument()
    expect(screen.getAllByText('Primary API').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Healthy').length).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: 'Observed uptime trend with 3 data points' }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: 'Checks by status with 3 buckets' }),
    ).toBeInTheDocument()
  })

  it('uses discrete step and bar visuals for bucket-based charts', () => {
    renderSection()

    const uptime = screen.getByRole('img', {
      name: 'Observed uptime trend with 3 data points',
    })
    expect(uptime.querySelector('[data-chart-line="step"]')).not.toBeNull()

    const activity = screen.getByRole('img', {
      name: 'Check volume trend with 3 data points',
    })
    expect(activity.querySelectorAll('[data-chart-bar="true"]').length).toBeGreaterThan(0)
  })

  it('renders individual recent checks and marks the latest point', () => {
    const { container } = renderSection({ recentChecks: RECENT_CHECKS })

    expect(
      screen.getByRole('img', { name: 'Recent check activity with 2 checks' }),
    ).toBeInTheDocument()
    const titles = Array.from(container.querySelectorAll('title')).map(
      (node) => node.textContent || '',
    )
    expect(titles.some((title) => title.includes('Failed · HTTP 503'))).toBe(true)
    expect(titles.some((title) => title.includes('Endpoint /health'))).toBe(true)
    expect(titles.some((title) => title.includes('HTTP 503: Service Unavailable'))).toBe(true)
    expect(container.querySelectorAll('.live-check-point')).toHaveLength(1)
  })

  it('warns when live updates are paused without hiding the snapshot', () => {
    const { rerender } = renderSection({ connectionStatus: 'connected' })

    expect(screen.queryByText(/Live updates are paused/)).toBeNull()

    rerender(
      <AnalyticsSection
        analytics={analytics()}
        isLoading={false}
        error=""
        onRetry={vi.fn()}
        range="24h"
        onRangeChange={vi.fn()}
        recentChecks={RECENT_CHECKS}
        connectionStatus="reconnecting"
      />,
    )

    expect(screen.getByText(/Live updates are paused/)).toBeInTheDocument()
    expect(screen.getByText('API health overview')).toBeInTheDocument()
  })

  it('uses unavailable labels instead of zeroing out empty history', () => {
    renderSection({
      analytics: analytics({
        kpis: {
          total_checks: 0,
          successful_checks: 0,
          failed_checks: 0,
          success_rate_percentage: null,
          failure_rate_percentage: null,
          uptime_percentage: null,
          coverage_percentage: 0,
          average_response_time_ms: null,
          p50_response_time_ms: null,
          p95_response_time_ms: null,
          paused_monitors: 0,
          unknown_health_monitors: 0,
          last_check_at: null,
          insufficient_history: true,
        },
        monitors: [],
        series: [],
      }),
    })

    expect(screen.getByText('No check history in this range')).toBeInTheDocument()
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(0)
    expect(screen.getByText(/Insufficient monitoring history/)).toBeInTheDocument()
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('handles incomplete analytics payloads without crashing', () => {
    renderSection({ analytics: { generated_at: END } })

    expect(screen.getByRole('heading', { name: 'API health overview' })).toBeInTheDocument()
    expect(screen.getByText('Total checks')).toBeInTheDocument()
  })

  it('shows loading and error states with retry', async () => {
    const onRetry = vi.fn()
    const { rerender } = renderSection({ isLoading: true })

    expect(screen.getByRole('status', { name: 'analytics' })).toHaveTextContent(
      'Loading analytics...',
    )

    rerender(
      <AnalyticsSection
        analytics={null}
        isLoading={false}
        error="Unable to load analytics."
        onRetry={onRetry}
        range="24h"
        onRangeChange={vi.fn()}
      />,
    )

    expect(screen.getByRole('alert')).toHaveTextContent('Unable to load analytics.')
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('requests a different range from the selector', async () => {
    const onRangeChange = vi.fn()
    const user = userEvent.setup()
    renderSection({ onRangeChange })

    await user.selectOptions(screen.getByLabelText('Analytics time range'), '7d')

    expect(onRangeChange).toHaveBeenCalledWith('7d')
  })

  it('includes min, max, and p95 context in response-time tooltips', () => {
    const { container } = renderSection()

    const titles = Array.from(container.querySelectorAll('title')).map(
      (node) => node.textContent || '',
    )
    expect(titles.some((title) => title.includes('Min 120 ms'))).toBe(true)
    expect(titles.some((title) => title.includes('Max 180 ms'))).toBe(true)
    expect(titles.some((title) => title.includes('p95 190 ms'))).toBe(true)
  })

  it('renders monitor scope with paused health and scoped recent checks', () => {
    renderSection({
      scope: 'monitor',
      analytics: analytics({
        kpis: {
          total_monitors: 1,
          enabled_monitors: 0,
          healthy_monitors: 0,
          degraded_monitors: 0,
          unhealthy_monitors: 0,
          paused_monitors: 1,
          unknown_health_monitors: 0,
          total_checks: 2,
          successful_checks: 1,
          failed_checks: 1,
          success_rate_percentage: 50,
          failure_rate_percentage: 50,
          uptime_percentage: 0,
          coverage_percentage: 100,
          average_response_time_ms: 120,
          p50_response_time_ms: 120,
          p95_response_time_ms: 120,
          last_check_at: END,
          insufficient_history: false,
        },
        monitors: [],
        monitor: {
          monitor_id: '11111111-1111-1111-1111-111111111111',
          name: 'Primary API',
          status: 'paused',
          health: 'paused',
          open_incidents: 0,
          total_checks: 2,
          successful_checks: 1,
          failed_checks: 1,
          success_rate_percentage: 50,
          uptime_percentage: 0,
          average_response_time_ms: 120,
          p50_response_time_ms: 120,
          p95_response_time_ms: 120,
          insufficient_history: false,
          last_check_at: END,
        },
        series: [],
        recent_checks: RECENT_CHECKS,
      }),
    })

    expect(screen.getByRole('heading', { name: 'Monitor health analytics' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Monitor comparison' })).toBeNull()
    expect(screen.getAllByText('Paused').length).toBeGreaterThan(0)
    expect(
      screen.getByRole('img', { name: 'Recent check activity with 2 checks' }),
    ).toBeInTheDocument()
  })

})
