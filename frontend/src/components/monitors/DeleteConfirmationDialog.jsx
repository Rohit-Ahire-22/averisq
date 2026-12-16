export default function DeleteConfirmationDialog({
  monitor,
  isDeleting,
  onCancel,
  onConfirm,
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-monitor-title"
        className="ui-card-elevated max-h-[calc(100vh-1.5rem)] w-full max-w-md overflow-y-auto overscroll-contain p-6 supports-[height:100dvh]:max-h-[calc(100dvh-1.5rem)]"
      >
        <div className="flex items-start gap-3">
          <span
            aria-hidden="true"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-rose-500/35 bg-rose-500/10 text-rose-400"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v4m0 3.5h.01M10.3 3.9 2.7 17a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
            </svg>
          </span>
          <div>
            <h2
              id="delete-monitor-title"
              className="text-xl font-semibold tracking-tight text-slate-50"
            >
              Delete monitor
            </h2>
            <p className="mt-2 text-sm leading-6 text-slate-400">
              Delete <strong className="text-slate-100">{monitor.name}</strong>? This cannot be
              undone. The monitor URL is{' '}
              <span className="break-all font-mono text-xs text-slate-300">{monitor.url}</span>.
            </p>
          </div>
        </div>

        <div className="mt-6 flex justify-end gap-3 border-t border-slate-800 pt-4">
          <button
            type="button"
            onClick={onCancel}
            disabled={isDeleting}
            className="btn-secondary disabled:cursor-not-allowed disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isDeleting}
            className="rounded-lg bg-rose-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-rose-400 focus:outline-none focus:ring-2 focus:ring-rose-400 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isDeleting ? 'Deleting...' : 'Delete monitor'}
          </button>
        </div>
      </section>
    </div>
  )
}
