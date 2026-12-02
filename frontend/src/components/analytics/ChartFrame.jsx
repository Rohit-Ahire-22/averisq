export default function ChartFrame({
  title,
  description,
  legend = [],
  eyebrow,
  badge,
  children,
}) {
  return (
    <section className="chart-frame relative overflow-hidden rounded-2xl border border-slate-800/80 p-4 shadow-[0_22px_55px_-42px_rgba(34,211,238,0.75)] sm:p-5">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-cyan-400/35 to-transparent" />
      <div className="relative flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          {eyebrow ? (
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-cyan-300/80">
              {eyebrow}
            </p>
          ) : null}
          <h3 className="mt-0.5 text-sm font-semibold tracking-tight text-slate-100">
            {title}
          </h3>
          {description ? (
            <p className="mt-1 text-xs leading-5 text-slate-400">{description}</p>
          ) : null}
        </div>
        {legend.length > 0 || badge ? (
          <div className="flex shrink-0 flex-wrap items-center gap-2 sm:justify-end">
            {badge ? (
              <span className="rounded-full border border-slate-700/80 bg-slate-950/60 px-2.5 py-1 text-[11px] text-slate-400">
                {badge}
              </span>
            ) : null}
            {legend.length > 0 ? (
              <ul aria-label="Chart legend" className="flex flex-wrap gap-x-3 gap-y-1.5">
                {legend.map((item) => (
                  <li
                    key={item.label}
                    className="flex items-center gap-1.5 text-[11px] text-slate-400"
                  >
                    <span
                      className={`inline-block h-2 w-2 ${item.shape === 'bar' ? 'rounded-[2px]' : 'rounded-full'}`}
                      style={{
                        backgroundColor: item.color,
                        boxShadow: `0 0 10px -2px ${item.color}`,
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
      <div className="relative mt-4">{children}</div>
    </section>
  )
}
