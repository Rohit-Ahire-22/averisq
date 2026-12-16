export default function ChartFrame({
  title,
  description,
  legend = [],
  eyebrow,
  badge,
  summary = [],
  className = '',
  children,
}) {
  return (
    <section
      className={`chart-frame relative overflow-hidden rounded-2xl border border-slate-800/90 p-4 sm:p-6 ${className}`}
    >
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-sky-400/30 to-transparent" />
      <div className="relative flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          {eyebrow ? (
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-sky-400">
              {eyebrow}
            </p>
          ) : null}
          <h3 className="mt-0.5 text-base font-semibold tracking-tight text-slate-100">
            {title}
          </h3>
          {description ? (
            <p className="mt-1 max-w-2xl text-xs leading-5 text-slate-400">{description}</p>
          ) : null}
        </div>
        {legend.length > 0 || badge ? (
          <div className="flex shrink-0 flex-wrap items-center gap-2.5 sm:justify-end">
            {badge ? (
              <span className="rounded-full border border-slate-700/80 bg-slate-950/70 px-2.5 py-1 text-[11px] font-medium text-slate-300 tabular-nums">
                {badge}
              </span>
            ) : null}
            {legend.length > 0 ? (
              <ul aria-label="Chart legend" className="flex flex-wrap gap-x-3.5 gap-y-1.5">
                {legend.map((item) => (
                  <li
                    key={item.label}
                    className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300"
                  >
                    <span
                      className={`inline-block h-2 w-2 ${item.shape === 'bar' ? 'rounded-[2px]' : 'rounded-full'}`}
                      style={{
                        backgroundColor: item.color,
                      }}
                      aria-hidden="true"
                    />
                    {item.label}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>

      {summary.length > 0 ? (
        <dl className="mt-4 grid grid-cols-2 gap-2.5 rounded-xl border border-slate-800/80 bg-slate-950/55 px-3.5 py-2.5 sm:grid-cols-4">
          {summary.map((item) => (
            <div key={item.label} className="min-w-0">
              <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
                {item.label}
              </dt>
              <dd className={`mt-0.5 truncate text-sm font-semibold tabular-nums ${item.tone || 'text-slate-100'}`}>
                {item.value}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}

      <div className="relative mt-4">{children}</div>
    </section>
  )
}
