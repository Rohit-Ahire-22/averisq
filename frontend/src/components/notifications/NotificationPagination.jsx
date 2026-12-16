export default function NotificationPagination({ total, limit, offset, isLoading, onPrevious, onNext }) {
  const start = total === 0 ? 0 : offset + 1
  const end = Math.min(offset + limit, total)
  const hasPrevious = offset > 0
  const hasNext = offset + limit < total

  return (
    <div className="mt-6 flex flex-col items-center justify-between gap-3 border-t border-slate-800/80 pt-5 sm:flex-row">
      <p className="text-sm tabular-nums text-slate-400">
        {total === 0 ? 'No notifications' : `Showing ${start}-${end} of ${total} notifications`}
      </p>

      <div className="flex gap-2">
        <button
          type="button"
          onClick={onPrevious}
          disabled={isLoading || !hasPrevious}
          className="btn-secondary px-3 py-2 disabled:opacity-40"
        >
          Previous
        </button>
        <button
          type="button"
          onClick={onNext}
          disabled={isLoading || !hasNext}
          className="btn-secondary px-3 py-2 disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  )
}
