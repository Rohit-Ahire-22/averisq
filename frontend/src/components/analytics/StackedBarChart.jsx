import { useId, useState } from 'react'

import {
  CHART_COLORS,
  CHART_DIMENSIONS,
  ChartEmptyState,
  ChartSurface,
  ChartTooltip,
  clamp,
  computeXTickIndices,
} from './chartVisuals'

const {
  width: WIDTH,
  height: HEIGHT,
  left: LEFT,
  right: RIGHT,
  top: TOP,
  bottom: BOTTOM,
} = CHART_DIMENSIONS

export default function StackedBarChart({
  data = [],
  series = [],
  label,
  formatValue = (value) => String(value),
  formatX = (value) => String(value),
  details = () => [],
  heightClass = 'h-64 sm:h-72',
}) {
  const [hovered, setHovered] = useState(null)
  const id = useId().replace(/:/g, '')

  const points = data.map((item, index) => {
    const segments = series.map((entry) => ({
      ...entry,
      value: Math.max(0, Number(item?.[entry.key]) || 0),
    }))
    return {
      item,
      index,
      segments,
      total: segments.reduce((sum, segment) => sum + segment.value, 0),
    }
  })

  if (points.length === 0) {
    return (
      <ChartEmptyState title="No checks in this range">
        Check activity will appear here once checks are recorded.
      </ChartEmptyState>
    )
  }

  const max = Math.max(1, ...points.map((point) => point.total))
  const plotWidth = WIDTH - LEFT - RIGHT
  const plotHeight = HEIGHT - TOP - BOTTOM
  const baseY = TOP + plotHeight
  const slot = plotWidth / Math.max(data.length, 1)
  const barWidth = slot < 5 ? Math.max(1.5, slot * 0.78) : clamp(slot * 0.62, 4, 28)
  const xTickIndices = computeXTickIndices(points.length, 6)

  const focusX = hovered ? LEFT + hovered.index * slot + slot / 2 : 0
  const tooltipWidth = 252
  const tooltipRows = hovered ? details(hovered.item).filter(Boolean) : []
  const detailStart = 108
  const tooltipLineCount = hovered ? hovered.segments.length + tooltipRows.length : 0
  const tooltipHeight = detailStart + Math.max(tooltipLineCount - 1, 0) * 18 + 20
  const tooltipX = hovered
    ? clamp(
        focusX + 14 + tooltipWidth <= WIDTH - RIGHT ? focusX + 14 : focusX - tooltipWidth - 14,
        LEFT,
        WIDTH - RIGHT - tooltipWidth,
      )
    : 0
  const tooltipY = hovered ? clamp(TOP + 12, TOP, baseY - tooltipHeight - 4) : 0

  function handleKeyDown(event) {
    if (event.key === 'Escape') {
      setHovered(null)
      return
    }
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const current = hovered
      ? points.findIndex((point) => point.index === hovered.index)
      : points.length - 1
    const delta = event.key === 'ArrowRight' ? 1 : -1
    const next = clamp(current + delta, 0, points.length - 1)
    setHovered(points[next])
  }

  return (
    <ChartSurface>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className={`chart-svg w-full min-w-[540px] sm:min-w-0 ${heightClass}`}
        role="img"
        aria-label={`${label} with ${points.length} buckets`}
        tabIndex={0}
        onFocus={() => {
          if (!hovered) setHovered(points[points.length - 1])
        }}
        onBlur={() => setHovered(null)}
        onKeyDown={handleKeyDown}
        onPointerLeave={() => setHovered(null)}
      >
        <desc>
          {`${label}. ${points.length} observed buckets. Use the left and right arrow keys to inspect values.`}
        </desc>
        <defs>
          {points.map((point) => {
            const totalHeight = point.segments.reduce(
              (sum, segment) =>
                sum + (segment.value > 0 ? Math.max(3, (segment.value / max) * plotHeight) : 0),
              0,
            )
            const x = LEFT + point.index * slot + (slot - barWidth) / 2
            return (
              <clipPath key={point.index} id={`stack-clip-${id}-${point.index}`}>
                <rect
                  x={x}
                  y={baseY - totalHeight}
                  width={barWidth}
                  height={totalHeight}
                  rx={Math.min(3, barWidth / 3)}
                />
              </clipPath>
            )
          })}
        </defs>

        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => {
          const y = TOP + plotHeight * fraction
          const value = Math.round(max * (1 - fraction))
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
                {formatValue(value)}
              </text>
            </g>
          )
        })}

        {xTickIndices.map((tickIndex) => {
          const tickPoint = points[tickIndex]
          if (!tickPoint) return null
          const x = LEFT + tickIndex * slot + slot / 2
          const isFirst = tickIndex === 0
          const isLast = tickIndex === points.length - 1
          return (
            <g key={`xtick-${tickIndex}`}>
              {!isFirst && !isLast ? (
                <line
                  x1={x}
                  x2={x}
                  y1={TOP}
                  y2={baseY}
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
                textAnchor="middle"
              >
                {formatX(tickPoint.item.bucket_start)}
              </text>
            </g>
          )
        })}

        {hovered ? (
          <line
            x1={focusX}
            x2={focusX}
            y1={TOP}
            y2={baseY}
            stroke={CHART_COLORS.axisStrong}
            strokeOpacity="0.38"
            strokeWidth="1"
            strokeDasharray="3 4"
            vectorEffect="non-scaling-stroke"
          />
        ) : null}

        {points.map((point) => {
          const x = LEFT + point.index * slot + (slot - barWidth) / 2
          const heights = point.segments.map((segment) =>
            segment.value > 0 ? Math.max(3, (segment.value / max) * plotHeight) : 0,
          )
          let stackedHeight = 0
          const isHovered = hovered?.index === point.index

          return (
            <g key={point.item.bucket_start ?? point.index}>
              {isHovered ? (
                <rect
                  x={x - 4}
                  y={TOP}
                  width={barWidth + 8}
                  height={plotHeight}
                  rx="6"
                  fill={CHART_COLORS.cyan}
                  fillOpacity="0.08"
                />
              ) : null}
              {point.total === 0 ? (
                <rect
                  x={x}
                  y={baseY - 2}
                  width={barWidth}
                  height="2"
                  rx="1"
                  fill={CHART_COLORS.gridStrong}
                  fillOpacity="0.5"
                />
              ) : (
                <g clipPath={`url(#stack-clip-${id}-${point.index})`}>
                  {point.segments.map((segment, segmentIndex) => {
                    const height = heights[segmentIndex]
                    const y = baseY - stackedHeight - height
                    stackedHeight += height
                    if (height <= 0) return null

                    return (
                      <rect
                        key={segment.key}
                        data-chart-bar="true"
                        x={x}
                        y={y}
                        width={barWidth}
                        height={height}
                        fill={segment.color}
                        fillOpacity={isHovered ? 1 : 0.88}
                      />
                    )
                  })}
                </g>
              )}
            </g>
          )
        })}

        {points.map((point) => (
          <g key={`hit-${point.item.bucket_start ?? point.index}`}>
            <title>
              {[
                `${formatX(point.item.bucket_start)}: ${point.segments
                  .map((segment) => `${segment.label} ${formatValue(segment.value)}`)
                  .join(', ')}`,
                ...details(point.item).filter(Boolean),
              ].join(' · ')}
            </title>
            <rect
              className="chart-hit-area"
              x={LEFT + point.index * slot}
              y={TOP}
              width={Math.max(slot, 6)}
              height={plotHeight}
              fill="transparent"
              onPointerEnter={() => setHovered(point)}
              onPointerDown={() => setHovered(point)}
            />
          </g>
        ))}

        {hovered ? (
          <ChartTooltip
            x={tooltipX}
            y={tooltipY}
            width={tooltipWidth}
            height={tooltipHeight}
            accent={
              hovered.segments.some((s) => s.key === 'failed_checks' && s.value > 0)
                ? CHART_COLORS.rose
                : CHART_COLORS.emerald
            }
          >
            <text x="16" y="22" fill={CHART_COLORS.axisStrong} fontSize="12" fontWeight="600">
              {formatX(hovered.item.bucket_start)}
            </text>
            <text
              x="16"
              y="40"
              fill={CHART_COLORS.axis}
              fontSize="10"
              letterSpacing="0.08em"
              textTransform="uppercase"
            >
              CHECK OUTCOMES
            </text>
            <text x="16" y="66" fill={CHART_COLORS.text} fontSize="16" fontWeight="700">
              {formatValue(hovered.total)}
            </text>
            <text x="16" y="86" fill={CHART_COLORS.axisStrong} fontSize="11" fontWeight="600">
              checks in this bucket
            </text>
            {hovered.segments.map((segment, index) => (
              <text
                key={segment.key}
                x="16"
                y={detailStart + index * 18}
                fill={segment.color}
                fontSize="11"
                fontWeight="600"
              >
                {`${segment.label}: ${formatValue(segment.value)}`}
              </text>
            ))}
            {tooltipRows.map((row, index) => (
              <text
                key={`${row}-${index}`}
                x="16"
                y={detailStart + (hovered.segments.length + index) * 18}
                fill={CHART_COLORS.muted}
                fontSize="11"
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
