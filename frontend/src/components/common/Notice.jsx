const TONES = {
  error: {
    box: 'border-rose-500/35 bg-rose-500/10 text-rose-200',
    icon: 'text-rose-400',
    path: 'M12 9v4m0 3.5h.01M10.3 3.9 2.7 17a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
  },
  success: {
    box: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200',
    icon: 'text-emerald-400',
    path: 'M9 12.75 11.25 15 15 9.75M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  },
  info: {
    box: 'border-sky-500/35 bg-sky-500/10 text-sky-200',
    icon: 'text-sky-400',
    path: 'M12 11.5v5m0-8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  },
  warning: {
    box: 'border-amber-500/35 bg-amber-500/10 text-amber-200',
    icon: 'text-amber-400',
    path: 'M12 9v4m0 3.5h.01M10.3 3.9 2.7 17a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
  },
}

export default function Notice({ tone = 'info', children }) {
  const style = TONES[tone] || TONES.info

  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm leading-6 ${style.box}`}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={`mt-1 h-4 w-4 shrink-0 ${style.icon}`}
        aria-hidden="true"
      >
        <path d={style.path} />
      </svg>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}
