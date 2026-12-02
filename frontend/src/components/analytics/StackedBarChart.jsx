import { useId, useState } from 'react'

import {
  CHART_COLORS,
  CHART_DIMENSIONS,
  ChartEmptyState,
  ChartSurface,
  ChartTooltip,
  clamp,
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
}) {
  const [hovered, setHovered] = useState(null)
  const id = useId().replace(/:/g, '')

  const points = data
    .map((item, index) => {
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
    .filter((point) => point.total > 0)

  if (points.length === 0) {
    return (
      <ChartEmptyState title="No checks in this range">
        Check activity will appear here once checks are recorded.
      </ChartEmptyState>
    )
  }

  const max = Math.max(...points.map((point) => point.total))
  const plotWidth = WIDTH - LEFT - RIGHT
  const plotHeight = HEIGHT - TOP - BOTTOM
  const baseY = TOP + plotHeight
  const slot = plotWidth / Math.max(data.length, 1)
  const barWidth = clamp(slot * 0.62, 4, 26)
  const lastIndex = points[points.length - 1].index
  const focusX = hovered ? LEFT + hovered.index * slot + slot / 2 : 0
  const tooltipWidth = 204
  const tooltipRows = hovered ? details(hovered.item).filter(Boolean) : []
  const detailStart = 94
  const tooltipLineCount = hovered ? hovered.segments.length + tooltipRows.length : 0
  const tooltipHeight = detailStart + Math.max(tooltipLineCount - 1, 0) * 17 + 16
  const tooltipX = hovered
    ? clamp(focusX - tooltipWidth / 2, LEFT, WIDTH - RIGHT - tooltipWidth)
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
        className="chart-svg h-56 w-full min-w-[560px] sm:h-64 sm:min-w-0"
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

        {[0, 0.5, 1].map((fraction) => {
          const y = TOP + plotHeight * fraction
          const value = max * (1 - fraction)
          return (
            <g key={fraction}>
              <line
                x1={LEFT}
                x2={WIDTH - RIGHT}
                y1={y}
                y2={y}
                stroke={fraction === 1 ? CHART_COLORS.gridStrong : CHART_COLORS.grid}
                strokeOpacity={fraction === 1 ? 0.9 : 0.62}
                strokeWidth="1"
                strokeDasharray={fraction === 1 ? undefined : '3 6'}
                vectorEffect="non-scaling-stroke"
              />
              <text
                x={LEFT - 10}
                y={y + 4}
                fill={CHART_COLORS.axis}
                fontSize="11"
                textAnchor="end"
              >
                {formatValue(value)}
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
            strokeOpacity="0.36"
            strokeWidth="1"
            strokeDasharray="3 5"
            vectorEffect="non-scaling-stroke"
          />
        ) : null}

        {points.map((point) => {
          const x = LEFT + point.index * slot + (slot - barWidth) / 2
          const heights = point.segments.map((segment) =>
            segment.value > 0 ? Math.max(3, (segment.value / max) * plotHeight) : 0,
          )
          const totalHeight = heights.reduce((sum, height) => sum + height, 0)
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

        {points.length === 1 ? (
          <text
            x={LEFT + slot / 2}
            y={HEIGHT - 10}
            fill={CHART_COLORS.axisStrong}
            fontSize="11"
            textAnchor="middle"
          >
            {formatX(points[0].item.bucket_start)}
          </text>
        ) : (
          <>
            <text
              x={LEFT + slot / 2}
              y={HEIGHT - 10}
              fill={CHART_COLORS.axis}
              fontSize="11"
              textAnchor="middle"
            >
              {formatX(points[0].item.bucket_start)}
            </text>
            <text
              x={LEFT + lastIndex * slot + slot / 2}
              y={HEIGHT - 10}
              fill={CHART_COLORS.axisStrong}
              fontSize="11"
              textAnchor="middle"
            >
              {formatX(points[points.length - 1].item.bucket_start)}
            </text>
          </>
        )}

        {hovered ? (
          <ChartTooltip
            x={tooltipX}
            y={tooltipY}
            width={tooltipWidth}
            height={tooltipHeight}
            accent={CHART_COLORS.emerald}
          >
            <text x="14" y="20" fill={CHART_COLORS.axisStrong} fontSize="11">
              {formatX(hovered.item.bucket_start)}
            </text>
            <text
              x="14"
              y="38"
              fill={CHART_COLORS.axis}
              fontSize="9"
              letterSpacing="0.08em"
            >
              CHECK OUTCOMES
            </text>
            <text x="14" y="58" fill={CHART_COLORS.text} fontSize="15" fontWeight="600">
              {formatValue(hovered.total)}
            </text>
            <text x="14" y="75" fill={CHART_COLORS.axisStrong} fontSize="10">
              checks in this bucket
            </text>
            {hovered.segments.map((segment, index) => (
              <text
                key={segment.key}
                x="14"
                y={detailStart + index * 17}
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
                x="14"
                y={detailStart + (hovered.segments.length + index) * 17}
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
