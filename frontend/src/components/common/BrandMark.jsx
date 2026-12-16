import { Link } from 'react-router-dom'

export function BrandLogoIcon({ className = 'h-5 w-5' }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M3 12h4l2.5-6.5L13.5 18l2.5-6h5" />
    </svg>
  )
}

export default function BrandMark({
  to = '/',
  label = 'Averisq home',
  subtitle = 'API reliability platform',
  compact = false,
}) {
  return (
    <Link
      to={to}
      aria-label={label}
      className="group inline-flex items-center gap-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
    >
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-sky-400/30 bg-sky-500/15 text-sky-400 shadow-[inset_0_1px_0_rgba(56,189,248,0.2)] transition group-hover:border-sky-400/50 group-hover:bg-sky-500/20">
        <BrandLogoIcon className="h-5 w-5" />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold tracking-tight text-slate-50 sm:text-base">
          Averisq
        </span>
        {!compact && subtitle ? (
          <span className="block truncate text-[11px] font-medium text-slate-400">
            {subtitle}
          </span>
        ) : null}
      </span>
    </Link>
  )
}
