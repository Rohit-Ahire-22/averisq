import Notice from './Notice'

export function LoadingPanel({ children, label }) {
  return (
    <div
      role="status"
      aria-label={label}
      className="ui-card flex flex-col items-center justify-center gap-3 p-10 text-center text-sm text-slate-400"
    >
      <span
        aria-hidden="true"
        className="h-5 w-5 animate-spin rounded-full border-2 border-slate-700 border-t-sky-400 motion-reduce:animate-none"
      />
      <span>{children}</span>
    </div>
  )
}

export function ErrorPanel({ children, onRetry }) {
  return (
    <div className="space-y-4">
      <Notice tone="error">{children}</Notice>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="btn-secondary"
        >
          Retry
        </button>
      ) : null}
    </div>
  )
}

export function EmptyPanel({ title, children, action }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-700/80 bg-slate-900/40 px-6 py-10 text-center">
      <div
        aria-hidden="true"
        className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full border border-slate-800 bg-slate-900 text-slate-500"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-5 w-5"
        >
          <path d="M3 12h4l2.5-6.5L13.5 18l2.5-6h5" />
        </svg>
      </div>
      <h3 className="text-base font-semibold text-slate-100">{title}</h3>
      {children ? <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-400">{children}</p> : null}
      {action ? <div className="mt-5 flex justify-center">{action}</div> : null}
    </div>
  )
}
