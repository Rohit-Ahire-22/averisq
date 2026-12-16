import { useId, useState } from 'react'

import {
  CHART_COLORS,
  CHART_DIMENSIONS,
  ChartEmptyState,
  ChartGlowFilter,
  ChartSurface,
  ChartTooltip,
  clamp,
  uptimeTone,
  withUnit,
} from './chartVisuals'

const {
  width: WIDTH,
  height: HEIGHT,
  left: LEFT,
  right: RIGHT,
  top: TOP,
  bottom: BOTTOM,
} = CHART_DIMENSIONS

function finiteValue(value) {
  return typeof value === 'number' && Number.isFinite(value)
}

function linePoints(segment, xFor, yFor) {
  return segment
    .map((point) => `${xFor(point.index)},${yFor(point.value)}`)
    .join(' ')
}

function stepPath(segment, xFor, yFor) {
  const commands = [`M ${xFor(segment[0].index)} ${yFor(segment[0].value)}`]
  for (let index = 1; index < segment.length; index += 1) {
    const previous = segment[index - 1]
    const current = segment[index]
    commands.push(`L ${xFor(current.index)} ${yFor(previous.value)}`)
    commands.push(`L ${xFor(current.index)} ${yFor(current.value)}`)
  }
  return commands.join(' ')
}

function areaPath(segment, xFor, yFor, baseline, variant) {
  const first = segment[0]
  const last = segment[segment.length - 1]
  const commands = [`M ${xFor(first.index)} ${baseline}`, `L ${xFor(first.index)} ${yFor(first.value)}`]

  for (let index = 1; index < segment.length; index += 1) {
    const previous = segment[index - 1]
    const current = segment[index]
    if (variant === 'step') {
      commands.push(`L ${xFor(current.index)} ${yFor(previous.value)}`)
    }
    commands.push(`L ${xFor(current.index)} ${yFor(current.value)}`)
  }

  commands.push(`L ${xFor(last.index)} ${baseline}`, 'Z')
  return commands.join(' ')
}

export default function LineChart({
  data = [],
  valueKey,
  label,
  unit = '',
  color = CHART_COLORS.cyan,
  formatValue = (value) => String(value),
  formatX = (value) => String(value),
  details = () => [],
  variant = 'line',
  colorForPoint,
}) {
  const [hovered, setHovered] = useState(null)
  const id = useId().replace(/:/g, '')
  const gradientId = `line-area-${id}`
  const barGradientId = `line-bar-${id}`
  const glowId = `line-glow-${id}`

  const prepared = data.map((item, index) => {
    const raw = item?.[valueKey]
    const value = Number(raw)
    return {
      item,
      index,
      value: raw === null || raw === undefined || !finiteValue(value) ? null : value,
    }
  })
  // Keep all points including those with null values (empty buckets).
  // Empty buckets are displayed at the baseline with appropriate styling.
  const points = prepared

  if (points.length === 0) {
    return (
      <ChartEmptyState title="No values available">
        No data points are available for this range.
      </ChartEmptyState>
    )
  }

  // Compute domain from numeric (non-null) values only; keep points inclusive
  // so empty buckets are represented in the chart.
  const numericValues = points
    .map((point) => point.value)
    .filter((v) => typeof v === 'number' && Number.isFinite(v))
  let domainMin = numericValues.length > 0 ? Math.min(...numericValues) : 0
  let domainMax = numericValues.length > 0 ? Math.max(...numericValues) : 0

  if (domainMin === domainMax) {
    domainMin = Math.max(0, domainMin - 1)
    domainMax += 1
  } else {
    const padding = (domainMax - domainMin) * 0.12
    domainMin = Math.max(0, domainMin - padding)
    domainMax += padding
  }

  const plotWidth = WIDTH - LEFT - RIGHT
  const plotHeight = HEIGHT - TOP - BOTTOM
  const baseline = TOP + plotHeight
  const slot = plotWidth / Math.max(data.length, 1)
  const xFor = (index) =>
    data.length === 1
      ? LEFT + plotWidth / 2
      : LEFT + (index / (data.length - 1)) * plotWidth
  const yFor = (value) => {
    if (value === null || value === undefined || !Number.isFinite(value)) return TOP
    return TOP + ((domainMax - value) / (domainMax - domainMin)) * plotHeight
  }

  const segments = []
  let active = []
  points.forEach((point) => {
    if (point.value === null || point.value === undefined || !finiteValue(point.value)) {
      // Null value breaks the segment chain
      if (active.length > 0) {
        segments.push(active)
        active = []
      }
      return
    }
    if (active.length > 0 && point.index !== active[active.length - 1].index + 1) {
      segments.push(active)
      active = []
    }
    active.push(point)
  })
  if (active.length > 0) segments.push(active)

  const lastPoint = points[points.length - 1]
  const markerStep = Math.max(1, Math.ceil(points.length / 64))
  const barWidth = clamp(slot * 0.6, 4, 26)
  const pointColor = (point) => {
    if (point.value === null || point.value === undefined || !finiteValue(point.value))
      return color
    return colorForPoint ? colorForPoint(point.value, point.item) : color
  }
  const tooltipRows = hovered ? details(hovered.item).filter(Boolean) : []
  const tooltipStatus =
    hovered && variant === 'step' && colorForPoint
      ? uptimeTone(hovered.value)
      : null
  const tooltipWidth = variant === 'bars' ? 196 : 204
  const detailStart = tooltipStatus ? 94 : 76
  const tooltipHeight =
    detailStart + Math.max(tooltipRows.length - 1, 0) * 17 + 16
  const focusX = hovered
    ? variant === 'bars'
      ? LEFT + hovered.index * slot + slot / 2
      : xFor(hovered.index)
    : 0
  const tooltipX = hovered
    ? clamp(focusX - tooltipWidth / 2, LEFT, WIDTH - RIGHT - tooltipWidth)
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
        aria-label={`${label} trend with ${points.length} data points`}
        tabIndex={0}
        onFocus={() => {
          if (!hovered) setHovered(lastPoint)
        }}
        onBlur={() => setHovered(null)}
        onKeyDown={handleKeyDown}
        onPointerLeave={() => setHovered(null)}
      >
        <desc>
          {`${label}. ${points.length} persisted measurements. Use the left and right arrow keys to inspect values.`}
        </desc>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.26" />
            <stop offset="65%" stopColor={color} stopOpacity="0.08" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
          <linearGradient id={barGradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.96" />
            <stop offset="100%" stopColor={color} stopOpacity="0.62" />
          </linearGradient>
          <ChartGlowFilter id={glowId} stdDeviation="2.6" opacity="0.32" />
        </defs>

        {[0, 0.5, 1].map((fraction) => {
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
            y2={baseline}
            stroke={CHART_COLORS.axisStrong}
            strokeOpacity="0.36"
            strokeWidth="1"
            strokeDasharray="3 5"
            vectorEffect="non-scaling-stroke"
          />
        ) : null}

        {variant === 'bars' ? (
          points.map((point) => {
            const x = LEFT + point.index * slot + (slot - barWidth) / 2
            const height = point.value > 0 ? Math.max(3, (point.value / domainMax) * plotHeight) : 0
            const y = baseline - height
            const isHovered = hovered?.index === point.index

            return (
              <g key={point.item.bucket_start ?? point.index}>
                {isHovered ? (
                  <rect
                    x={x - 3}
                    y={TOP}
                    width={barWidth + 6}
                    height={plotHeight}
                    rx="5"
                    fill={color}
                    fillOpacity="0.09"
                  />
                ) : null}
                {height > 0 ? (
                  <rect
                    data-chart-bar="true"
                    x={x}
                    y={y}
                    width={barWidth}
                    height={height}
                    rx={Math.min(3, barWidth / 3)}
                    fill={`url(#${barGradientId})`}
                    fillOpacity={point.index === lastPoint.index ? 0.98 : 0.82}
                  />
                ) : (
                  <rect
                    data-chart-zero="true"
                    x={x}
                    y={baseline - 1}
                    width={barWidth}
                    height="1.5"
                    rx="0.75"
                    fill={color}
                    fillOpacity="0.3"
                  />
                )}
              </g>
            )
          })
        ) : (
          segments.map((segment, segmentIndex) => {
            const isLastSegment = segmentIndex === segments.length - 1
            const area = areaPath(segment, xFor, yFor, baseline, variant)
            const lineProps = {
              fill: 'none',
              strokeWidth: 2.2,
              strokeLinejoin: 'round',
              strokeLinecap: 'round',
              vectorEffect: 'non-scaling-stroke',
            }

            return (
              <g key={`${segment[0].index}-${segment.length}`}>
                <path d={area} fill={`url(#${gradientId})`} />
                {variant === 'step' && colorForPoint ? (
                  segment.slice(1).map((point, pointIndex) => {
                    const previous = segment[pointIndex]
                    const d = `M ${xFor(previous.index)} ${yFor(previous.value)} L ${xFor(point.index)} ${yFor(previous.value)} L ${xFor(point.index)} ${yFor(point.value)}`
                    return (
                      <path
                        key={`${previous.index}-${point.index}`}
                        {...lineProps}
                        d={d}
                        data-chart-line="step"
                        stroke={pointColor(point)}
                        filter={
                          isLastSegment && pointIndex === segment.length - 2
                            ? `url(#${glowId})`
                            : undefined
                        }
                      />
                    )
                  })
                ) : variant === 'step' ? (
                  <path
                    {...lineProps}
                    d={stepPath(segment, xFor, yFor)}
                    data-chart-line="step"
                    stroke={color}
                    filter={isLastSegment ? `url(#${glowId})` : undefined}
                  />
                ) : (
                  <polyline
                    {...lineProps}
                    points={linePoints(segment, xFor, yFor)}
                    data-chart-line="trend"
                    stroke={color}
                    filter={isLastSegment ? `url(#${glowId})` : undefined}
                  />
                )}
              </g>
            )
          })
        )}

        {variant !== 'bars'
          ? points.map((point) => {
              const showMarker =
                markerStep === 1 ||
                point.index % markerStep === 0 ||
                hovered?.index === point.index ||
                point.index === lastPoint.index
              if (!showMarker) return null

              const tone = pointColor(point)
              const isHovered = hovered?.index === point.index
              const isLatest = point.index === lastPoint.index
              const radius = isHovered ? 4.4 : isLatest ? 3.8 : 2.6

              return (
                <g key={`marker-${point.item.bucket_start ?? point.index}`}>
                  {isHovered || isLatest ? (
                    <circle
                      cx={xFor(point.index)}
                      cy={yFor(point.value)}
                      r={radius + 4}
                      fill={tone}
                      fillOpacity={isHovered ? 0.16 : 0.1}
                    />
                  ) : null}
                  <circle
                    className="chart-marker"
                    cx={xFor(point.index)}
                    cy={yFor(point.value)}
                    r={radius}
                    fill={isHovered ? tone : CHART_COLORS.surface}
                    stroke={tone}
                    strokeWidth={isHovered ? 2.2 : 1.6}
                    vectorEffect="non-scaling-stroke"
                  />
                </g>
              )
            })
          : null}

        {points.map((point) => {
          const hitX =
            variant === 'bars'
              ? LEFT + point.index * slot
              : clamp(xFor(point.index) - 9, LEFT, WIDTH - RIGHT - 18)
          const hitWidth = variant === 'bars' ? Math.max(slot, 6) : 18

          return (
            <g key={`hit-${point.item.bucket_start ?? point.index}`}>
              <title>
                {[
                  `${formatX(point.item.bucket_start)}: ${withUnit(formatValue(point.value), unit)}`,
                  ...details(point.item).filter(Boolean),
                ].join(' · ')}
              </title>
              <rect
                className="chart-hit-area"
                x={hitX}
                y={TOP}
                width={hitWidth}
                height={plotHeight}
                fill="transparent"
                onPointerEnter={() => setHovered(point)}
                onPointerDown={() => setHovered(point)}
              />
            </g>
          )
        })}

        {points.length === 1 ? (
          <text
            x={LEFT + plotWidth / 2}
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
              x={variant === 'bars' ? LEFT + slot / 2 : LEFT}
              y={HEIGHT - 10}
              fill={CHART_COLORS.axis}
              fontSize="11"
              textAnchor={variant === 'bars' ? 'middle' : 'start'}
            >
              {formatX(points[0].item.bucket_start)}
            </text>
            <text
              x={
                variant === 'bars'
                  ? LEFT + lastPoint.index * slot + slot / 2
                  : xFor(lastPoint.index)
              }
              y={HEIGHT - 10}
              fill={CHART_COLORS.axisStrong}
              fontSize="11"
              textAnchor="middle"
            >
              {formatX(lastPoint.item.bucket_start)}
            </text>
          </>
        )}

        {hovered ? (
          <ChartTooltip
            x={tooltipX}
            y={tooltipY}
            width={tooltipWidth}
            height={tooltipHeight}
            accent={tooltipStatus?.color || pointColor(hovered)}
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
              {label.toUpperCase()}
            </text>
            <text
              x="14"
              y="58"
              fill={tooltipStatus?.color || color}
              fontSize="15"
              fontWeight="600"
            >
              {withUnit(formatValue(hovered.value), unit)}
            </text>
            {tooltipStatus ? (
              <text x="14" y="75" fill={tooltipStatus.color} fontSize="10">
                {tooltipStatus.label}
              </text>
            ) : null}
            {tooltipRows.map((row, index) => (
              <text
                key={`${row}-${index}`}
                x="14"
                y={detailStart + index * 17}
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
