import { useId, useState } from 'react'

import {
  CHART_COLORS,
  CHART_DIMENSIONS,
  ChartEmptyState,
  ChartGlowFilter,
  ChartSurface,
  ChartTooltip,
  clamp,
  computeXTickIndices,
} from './chartVisuals'
import { LoadingPanel } from '../common/PanelState'
import { formatLatency, formatTimestamp } from '../../utils/formatters'

const {
  width: WIDTH,
  height: HEIGHT,
  left: LEFT,
  right: RIGHT,
  top: TOP,
  bottom: BOTTOM,
} = CHART_DIMENSIONS

function statusLabel(check) {
  if (check.is_success) return 'Success'
  return check.status_code ? `Failed · HTTP ${check.status_code}` : 'Failed'
}

function checkDetails(check) {
  const rows = [`Endpoint ${check.endpoint || '—'}`]
  if (check.error_message) rows.push(`Error ${check.error_message}`)
  return rows
}

export default function LiveRecentChecksChart({ checks = [], isLoading = false }) {
  const [hovered, setHovered] = useState(null)
  const id = useId().replace(/:/g, '')
  const glowId = `recent-glow-${id}`

  if (isLoading) {
    return (
      <LoadingPanel label="recent-checks">
        Loading recent checks...
      </LoadingPanel>
    )
  }

  if (checks.length === 0) {
    return (
      <ChartEmptyState title="No recent checks yet">
        Completed checks will appear here as soon as the backend records them.
      </ChartEmptyState>
    )
  }

  const values = checks.map((check) => Number(check.response_time_ms) || 0)
  let domainMin = Math.min(...values)
  let domainMax = Math.max(...values)
  if (domainMin === domainMax) {
    domainMin = Math.max(0, domainMin - 10)
    domainMax += 10
  } else {
    const padding = (domainMax - domainMin) * 0.14
    domainMin = Math.max(0, domainMin - padding)
    domainMax += padding
  }

  const plotWidth = WIDTH - LEFT - RIGHT
  const plotHeight = HEIGHT - TOP - BOTTOM
  const baseline = TOP + plotHeight
  const xFor = (index) =>
    checks.length === 1
      ? LEFT + plotWidth / 2
      : LEFT + (index / (checks.length - 1)) * plotWidth
  const yFor = (value) =>
    TOP + ((domainMax - value) / Math.max(domainMax - domainMin, 1)) * plotHeight
  const slot = plotWidth / Math.max(checks.length, 1)
  const xTickIndices = computeXTickIndices(checks.length, 4)

  const tooltipWidth = 280
  const tooltipRows = hovered ? checkDetails(hovered.check) : []
  const tooltipHeight = 102 + Math.max(tooltipRows.length - 1, 0) * 16 + 16
  const hoveredX = hovered ? xFor(hovered.index) : 0
  const tooltipX = hovered
    ? clamp(
        hoveredX + 14 + tooltipWidth <= WIDTH - RIGHT
          ? hoveredX + 14
          : hoveredX - tooltipWidth - 14,
        LEFT,
        WIDTH - RIGHT - tooltipWidth,
      )
    : 0
  const tooltipY = hovered
    ? clamp(yFor(hovered.value) - tooltipHeight / 2, TOP, baseline - tooltipHeight - 4)
    : 0

  function handleKeyDown(event) {
    if (event.key === 'Escape') {
      setHovered(null)
      return
    }
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const current = hovered
      ? checks.findIndex((check) => check.check_id === hovered.check.check_id)
      : checks.length - 1
    const delta = event.key === 'ArrowRight' ? 1 : -1
    const next = clamp(current + delta, 0, checks.length - 1)
    const check = checks[next]
    setHovered({ check, index: next, value: Number(check.response_time_ms) || 0 })
  }

  return (
    <ChartSurface>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="chart-svg h-64 w-full min-w-[540px] sm:h-72 sm:min-w-0"
        role="img"
        aria-label={`Recent check activity with ${checks.length} checks`}
        tabIndex={0}
        onFocus={() => {
          if (!hovered) {
            const index = checks.length - 1
            const check = checks[index]
            setHovered({ check, index, value: Number(check.response_time_ms) || 0 })
          }
        }}
        onBlur={() => setHovered(null)}
        onKeyDown={handleKeyDown}
        onPointerLeave={() => setHovered(null)}
      >
        <desc>
          {`${checks.length} persisted check results. Use the left and right arrow keys to inspect checks.`}
        </desc>
        <defs>
          <ChartGlowFilter id={glowId} stdDeviation="3" opacity="0.28" />
        </defs>

        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => {
          const y = TOP + plotHeight * fraction
          const value = domainMax - (domainMax - domainMin) * fraction
          return (
            <g key={fraction}>
              <line
                x1={LEFT}
                x2={WIDTH - RIGHT}
                y1={y}
                y2={y}
                stroke={fraction === 1 ? CHART_COLORS.gridStrong : CHART_COLORS.grid}
                strokeOpacity={fraction === 1 ? 0.95 : 0.6}
                strokeWidth="1"
                strokeDasharray={fraction === 1 ? undefined : '3 5'}
                vectorEffect="non-scaling-stroke"
              />
              <text
                x={LEFT - 10}
                y={y + 4}
                fill={CHART_COLORS.axisStrong}
                fontSize="11"
                fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
                textAnchor="end"
              >
                {formatLatency(value)}
              </text>
            </g>
          )
        })}

        {xTickIndices.map((tickIndex) => {
          const check = checks[tickIndex]
          if (!check) return null
          const x = xFor(tickIndex)
          const isFirst = tickIndex === 0
          const isLast = tickIndex === checks.length - 1
          const anchor =
            checks.length === 1
              ? 'middle'
              : isFirst
                ? 'start'
                : isLast
                  ? 'end'
                  : 'middle'
          return (
            <g key={`xtick-${check.check_id || tickIndex}`}>
              {!isFirst && !isLast ? (
                <line
                  x1={x}
                  x2={x}
                  y1={TOP}
                  y2={baseline}
                  stroke={CHART_COLORS.grid}
                  strokeOpacity="0.4"
                  strokeWidth="1"
                  strokeDasharray="2 6"
                  vectorEffect="non-scaling-stroke"
                />
              ) : null}
              <text
                x={x}
                y={HEIGHT - 12}
                fill={isLast ? CHART_COLORS.axisStrong : CHART_COLORS.axis}
                fontSize="11"
                textAnchor={anchor}
              >
                {formatTimestamp(check.checked_at)}
              </text>
            </g>
          )
        })}

        {hovered ? (
          <line
            x1={xFor(hovered.index)}
            x2={xFor(hovered.index)}
            y1={TOP}
            y2={baseline}
            stroke={CHART_COLORS.axisStrong}
            strokeOpacity="0.4"
            strokeWidth="1"
            strokeDasharray="3 4"
            vectorEffect="non-scaling-stroke"
          />
        ) : null}

        {checks.map((check, index) => {
          const x = xFor(index)
          const y = yFor(Number(check.response_time_ms) || 0)
          const isLatest = index === checks.length - 1
          const isHovered = hovered?.check.check_id === check.check_id
          const color = check.is_success ? CHART_COLORS.emerald : CHART_COLORS.rose

          return (
            <g
              key={check.check_id}
              className={isLatest ? 'live-check-point' : undefined}
              data-latest-check={isLatest ? 'true' : undefined}
              data-active-check={isHovered ? 'true' : undefined}
            >
              <line
                x1={x}
                x2={x}
                y1={baseline}
                y2={y}
                stroke={color}
                strokeOpacity={isHovered || isLatest || !check.is_success ? 0.48 : 0.24}
                strokeWidth={isHovered || !check.is_success ? '1.8' : '1.4'}
                vectorEffect="non-scaling-stroke"
              />
              {isHovered || isLatest || !check.is_success ? (
                <circle
                  cx={x}
                  cy={y}
                  r={isHovered ? 11 : 8.5}
                  fill={color}
                  fillOpacity={isHovered ? 0.18 : 0.1}
                />
              ) : null}
              {check.is_success ? (
                <g filter={isLatest ? `url(#${glowId})` : undefined}>
                  <circle
                    cx={x}
                    cy={y}
                    r={isLatest ? 5.8 : isHovered ? 5.5 : 4.2}
                    fill={CHART_COLORS.surface}
                    stroke={color}
                    strokeWidth={isLatest || isHovered ? 2.2 : 1.8}
                    vectorEffect="non-scaling-stroke"
                  />
                  <circle cx={x} cy={y} r="1.9" fill={color} />
                </g>
              ) : (
                <g filter={isLatest ? `url(#${glowId})` : undefined}>
                  <path
                    d={`M ${x} ${y - (isLatest ? 7 : 5.8)} L ${x + (isLatest ? 7 : 5.8)} ${y} L ${x} ${y + (isLatest ? 7 : 5.8)} L ${x - (isLatest ? 7 : 5.8)} ${y} Z`}
                    fill={CHART_COLORS.surface}
                    stroke={color}
                    strokeWidth={isLatest || isHovered ? 2.2 : 1.9}
                    strokeLinejoin="round"
                    vectorEffect="non-scaling-stroke"
                  />
                  <circle cx={x} cy={y} r="1.7" fill={color} />
                </g>
              )}
              <title>
                {[
                  `${formatTimestamp(check.checked_at)} · ${check.monitor_name}: ${statusLabel(check)} in ${formatLatency(check.response_time_ms)}`,
                  ...checkDetails(check),
                ].join(' · ')}
              </title>
              <rect
                className="chart-hit-area"
                x={clamp(x - Math.max(slot / 2, 9), LEFT, WIDTH - RIGHT - Math.max(slot, 18))}
                y={TOP}
                width={Math.max(slot, 18)}
                height={plotHeight}
                fill="transparent"
                onPointerEnter={() =>
                  setHovered({
                    check,
                    index,
                    value: Number(check.response_time_ms) || 0,
                  })
                }
                onPointerDown={() =>
                  setHovered({
                    check,
                    index,
                    value: Number(check.response_time_ms) || 0,
                  })
                }
              />
            </g>
          )
        })}

        {hovered ? (
          <ChartTooltip
            x={tooltipX}
            y={tooltipY}
            width={tooltipWidth}
            height={tooltipHeight}
            accent={hovered.check.is_success ? CHART_COLORS.emerald : CHART_COLORS.rose}
          >
            <text x="16" y="22" fill={CHART_COLORS.axisStrong} fontSize="12" fontWeight="600">
              {formatTimestamp(hovered.check.checked_at)}
            </text>
            <text x="16" y="42" fill={CHART_COLORS.text} fontSize="12" fontWeight="600">
              {hovered.check.monitor_name}
            </text>
            <text
              x="16"
              y="66"
              fill={hovered.check.is_success ? CHART_COLORS.emerald : CHART_COLORS.rose}
              fontSize="13"
              fontWeight="700"
            >
              {`${statusLabel(hovered.check)} · ${formatLatency(hovered.value)}`}
            </text>
            <text x="16" y="86" fill={CHART_COLORS.axis} fontSize="10" letterSpacing="0.08em">
              PERSISTED RESULT
            </text>
            {tooltipRows.map((row, index) => (
              <text
                key={`${row}-${index}`}
                x="16"
                y={102 + index * 16}
                fill={CHART_COLORS.muted}
                fontSize="10"
              >
                {row}
              </text>
            ))}
          </ChartTooltip>
        ) : null}
      </svg>
    </ChartSurface>
  )
}
