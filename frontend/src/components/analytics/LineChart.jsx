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
  fixedDomain = null,
  heightClass = 'h-64 sm:h-72',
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

  const points = prepared

  if (points.length === 0) {
    return (
      <ChartEmptyState title="No values available">
        No data points are available for this range.
      </ChartEmptyState>
    )
  }

  const numericValues = points
    .map((point) => point.value)
    .filter((v) => typeof v === 'number' && Number.isFinite(v))

  let domainMin = fixedDomain ? fixedDomain[0] : (numericValues.length > 0 ? Math.min(...numericValues) : 0)
  let domainMax = fixedDomain ? fixedDomain[1] : (numericValues.length > 0 ? Math.max(...numericValues) : 100)

  if (!fixedDomain) {
    if (domainMin === domainMax) {
      domainMin = Math.max(0, domainMin - Math.max(1, Math.round(domainMin * 0.15)))
      domainMax += Math.max(1, Math.round(domainMax * 0.15))
    } else {
      const padding = (domainMax - domainMin) * 0.14
      domainMin = Math.max(0, domainMin - padding)
      domainMax += padding
    }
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
    if (value === null || value === undefined || !Number.isFinite(value)) return baseline
    return TOP + ((domainMax - value) / Math.max(domainMax - domainMin, 0.0001)) * plotHeight
  }

  const segments = []
  let active = []
  points.forEach((point) => {
    if (point.value === null || point.value === undefined || !finiteValue(point.value)) {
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

  const observedPoints = points.filter((p) => p.value !== null)
  const lastPoint = observedPoints[observedPoints.length - 1] ?? points[points.length - 1]
  const markerStep = Math.max(1, Math.ceil(points.length / 48))
  const barWidth = slot < 5 ? Math.max(1.5, slot * 0.78) : clamp(slot * 0.62, 4, 28)
  const pointColor = (point) => {
    if (point.value === null || point.value === undefined || !finiteValue(point.value)) {
      return CHART_COLORS.axis
    }
    return colorForPoint ? colorForPoint(point.value, point.item) : color
  }

  const yFractions = [0, 0.25, 0.5, 0.75, 1]
  const xTickIndices = computeXTickIndices(points.length, 6)

  const isEmptyHover = hovered && hovered.value === null
  const tooltipRows = hovered ? details(hovered.item).filter(Boolean) : []
  const tooltipStatus =
    hovered && !isEmptyHover && variant === 'step' && colorForPoint
      ? uptimeTone(hovered.value)
      : null
  const tooltipWidth = variant === 'bars' ? 240 : 252
  const detailStart = tooltipStatus ? 108 : 90
  const tooltipHeight =
    detailStart + Math.max(tooltipRows.length - 1, 0) * 18 + 20
  const focusX = hovered
    ? variant === 'bars'
      ? LEFT + hovered.index * slot + slot / 2
      : xFor(hovered.index)
    : 0
  const tooltipX = hovered
    ? clamp(
        focusX + 14 + tooltipWidth <= WIDTH - RIGHT ? focusX + 14 : focusX - tooltipWidth - 14,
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
            <stop offset="0%" stopColor={color} stopOpacity="0.24" />
            <stop offset="70%" stopColor={color} stopOpacity="0.06" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
          <linearGradient id={barGradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.95" />
            <stop offset="100%" stopColor={color} stopOpacity="0.58" />
          </linearGradient>
          <ChartGlowFilter id={glowId} stdDeviation="2.4" opacity="0.28" />
        </defs>

        {yFractions.map((fraction) => {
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
                {formatValue(value)}
              </text>
            </g>
          )
        })}

        {xTickIndices.map((tickIndex) => {
          const tickPoint = points[tickIndex]
          if (!tickPoint) return null
          const x =
            points.length === 1
              ? LEFT + plotWidth / 2
              : variant === 'bars'
                ? LEFT + tickIndex * slot + slot / 2
                : xFor(tickIndex)
          const isFirst = tickIndex === 0
          const isLast = tickIndex === points.length - 1
          const anchor =
            points.length === 1
              ? 'middle'
              : isFirst
                ? 'start'
                : isLast
                  ? 'end'
                  : 'middle'

          return (
            <g key={`xtick-${tickIndex}`}>
              {!isFirst && !isLast ? (
                <line
                  x1={x}
                  x2={x}
                  y1={TOP}
                  y2={baseline}
                  stroke={CHART_COLORS.grid}
                  strokeOpacity="0.45"
                  strokeWidth="1"
                  strokeDasharray="2 6"
                  vectorEffect="non-scaling-stroke"
                />
              ) : null}
              <line
                x1={x}
                x2={x}
                y1={baseline}
                y2={baseline + 4}
                stroke={CHART_COLORS.gridStrong}
                strokeWidth="1"
              />
              <text
                x={x}
                y={HEIGHT - 12}
                fill={isLast ? CHART_COLORS.axisStrong : CHART_COLORS.axis}
                fontSize="11"
                textAnchor={anchor}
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
            y2={baseline}
            stroke={CHART_COLORS.axisStrong}
            strokeOpacity="0.42"
            strokeWidth="1"
            strokeDasharray="3 4"
            vectorEffect="non-scaling-stroke"
          />
        ) : null}

        {variant !== 'bars'
          ? points.map((point) => {
              const hasFailure = (point.item?.failed_checks ?? 0) > 0
              if (point.value === null) {
                const x = xFor(point.index)
                if (hasFailure) {
                  const isHovered = hovered?.index === point.index
                  return (
                    <g key={`fail-gap-${point.item.bucket_start ?? point.index}`} data-chart-failure="true">
                      <line
                        x1={x}
                        x2={x}
                        y1={baseline - 12}
                        y2={baseline}
                        stroke={CHART_COLORS.rose}
                        strokeOpacity={isHovered ? 0.9 : 0.65}
                        strokeWidth="2"
                      />
                      <path
                        d={`M ${x} ${baseline - 16} L ${x + 4} ${baseline - 12} L ${x} ${baseline - 8} L ${x - 4} ${baseline - 12} Z`}
                        fill={CHART_COLORS.rose}
                      />
                    </g>
                  )
                }
                return (
                  <line
                    key={`gap-${point.item.bucket_start ?? point.index}`}
                    data-chart-gap="true"
                    x1={x}
                    x2={x}
                    y1={baseline - 5}
                    y2={baseline}
                    stroke={CHART_COLORS.gridStrong}
                    strokeOpacity="0.7"
                    strokeWidth="1.5"
                  />
                )
              }
              return null
            })
          : null}

        {variant === 'bars' ? (
          points.map((point) => {
            const x = LEFT + point.index * slot + (slot - barWidth) / 2
            const barHeight =
              point.value && point.value > 0
                ? Math.max(3, (point.value / Math.max(domainMax, 1)) * plotHeight)
                : 0
            const y = baseline - barHeight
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
                {barHeight > 0 ? (
                  <rect
                    data-chart-bar="true"
                    x={x}
                    y={y}
                    width={barWidth}
                    height={barHeight}
                    rx={Math.min(3, barWidth / 3)}
                    fill={`url(#${barGradientId})`}
                    fillOpacity={point.index === lastPoint.index ? 0.98 : 0.82}
                  />
                ) : (
                  <rect
                    data-chart-zero="true"
                    x={x}
                    y={baseline - 2}
                    width={barWidth}
                    height="2"
                    rx="1"
                    fill={CHART_COLORS.gridStrong}
                    fillOpacity="0.55"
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
              strokeWidth: 2.3,
              strokeLinejoin: 'round',
              strokeLinecap: 'round',
              vectorEffect: 'non-scaling-stroke',
            }

            return (
              <g key={`${segment[0].index}-${segment.length}`}>
                {segment.length > 1 ? (
                  <path d={area} fill={`url(#${gradientId})`} />
                ) : (
                  <line
                    x1={xFor(segment[0].index)}
                    x2={xFor(segment[0].index)}
                    y1={baseline}
                    y2={yFor(segment[0].value)}
                    stroke={pointColor(segment[0])}
                    strokeOpacity="0.4"
                    strokeWidth="2"
                    strokeDasharray="3 3"
                  />
                )}
                {variant === 'step' && colorForPoint ? (
                  segment.length > 1 ? (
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
                  ) : (
                    <line
                      x1={Math.max(LEFT, xFor(segment[0].index) - 10)}
                      x2={Math.min(WIDTH - RIGHT, xFor(segment[0].index) + 10)}
                      y1={yFor(segment[0].value)}
                      y2={yFor(segment[0].value)}
                      data-chart-line="step"
                      stroke={pointColor(segment[0])}
                      strokeWidth="2.5"
                      strokeLinecap="round"
                    />
                  )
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
              if (point.value === null) return null
              const hasFailure = (point.item?.failed_checks ?? 0) > 0
              const prevValue = points[point.index - 1]?.value ?? null
              const nextValue = points[point.index + 1]?.value ?? null
              const isIsolated = prevValue === null || nextValue === null
              const showMarker =
                isIsolated ||
                hasFailure ||
                markerStep === 1 ||
                point.index % markerStep === 0 ||
                hovered?.index === point.index ||
                point.index === lastPoint.index
              if (!showMarker) return null

              const tone =
                variant !== 'step' && hasFailure ? CHART_COLORS.rose : pointColor(point)
              const isHovered = hovered?.index === point.index
              const isLatest = point.index === lastPoint.index
              const radius = isHovered ? 4.8 : isLatest || hasFailure ? 4 : 2.8

              return (
                <g key={`marker-${point.item.bucket_start ?? point.index}`}>
                  {isHovered || isLatest || hasFailure ? (
                    <circle
                      cx={xFor(point.index)}
                      cy={yFor(point.value)}
                      r={radius + 4}
                      fill={tone}
                      fillOpacity={isHovered ? 0.2 : 0.12}
                    />
                  ) : null}
                  <circle
                    className="chart-marker"
                    cx={xFor(point.index)}
                    cy={yFor(point.value)}
                    r={radius}
                    fill={isHovered ? tone : CHART_COLORS.surface}
                    stroke={tone}
                    strokeWidth={isHovered ? 2.2 : 1.7}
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
              : clamp(xFor(point.index) - Math.max(9, slot / 2), LEFT, WIDTH - RIGHT - Math.max(18, slot))
          const hitWidth = variant === 'bars' ? Math.max(slot, 6) : Math.max(18, slot)
          const valueText =
            point.value === null
              ? 'No checks recorded'
              : withUnit(formatValue(point.value), unit)

          return (
            <g key={`hit-${point.item.bucket_start ?? point.index}`}>
              <title>
                {[
                  `${formatX(point.item.bucket_start)}: ${valueText}`,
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

        {hovered ? (
          <ChartTooltip
            x={tooltipX}
            y={tooltipY}
            width={tooltipWidth}
            height={tooltipHeight}
            accent={
              isEmptyHover
                ? CHART_COLORS.axisStrong
                : tooltipStatus?.color || pointColor(hovered)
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
              {label}
            </text>
            <text
              x="16"
              y="64"
              fill={
                isEmptyHover
                  ? CHART_COLORS.axisStrong
                  : tooltipStatus?.color || color
              }
              fontSize="16"
              fontWeight="700"
            >
              {isEmptyHover
                ? 'No checks recorded'
                : withUnit(formatValue(hovered.value), unit)}
            </text>
            {tooltipStatus ? (
              <text x="16" y="84" fill={tooltipStatus.color} fontSize="11" fontWeight="600">
                {tooltipStatus.label}
              </text>
            ) : null}
            {tooltipRows.map((row, index) => (
              <text
                key={`${row}-${index}`}
                x="16"
                y={detailStart + index * 18}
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
