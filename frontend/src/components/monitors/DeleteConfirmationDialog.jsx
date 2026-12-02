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
        className="max-h-[calc(100vh-1.5rem)] w-full max-w-md overflow-y-auto overscroll-contain rounded-2xl border border-slate-700 bg-slate-900 p-6 shadow-2xl supports-[height:100dvh]:max-h-[calc(100dvh-1.5rem)]"
      >
        <h2
          id="delete-monitor-title"
          className="text-xl font-semibold tracking-tight text-slate-50"
        >
          Delete monitor
        </h2>
        <p className="mt-3 text-sm leading-6 text-slate-400">
          Delete <strong className="text-slate-100">{monitor.name}</strong>? This cannot be
          undone. The monitor URL is{' '}
          <span className="break-all text-slate-300">{monitor.url}</span>.
        </p>

        <div className="mt-6 flex justify-end gap-3">
          <button
            type="button"
            onClick={onCancel}
            disabled={isDeleting}
            className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500 disabled:cursor-not-allowed disabled:opacity-60"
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
