import Notice from './Notice'

export function LoadingPanel({ children, label }) {
  return (
    <div
      role="status"
      aria-label={label}
      className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center text-sm text-slate-400"
    >
      {children}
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
          className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
        >
          Retry
        </button>
      ) : null}
    </div>
  )
}

export function EmptyPanel({ title, children }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-10 text-center">
      <h3 className="text-lg font-semibold text-slate-100">{title}</h3>
      {children ? <p className="mt-2 text-sm text-slate-400">{children}</p> : null}
    </div>
  )
}
