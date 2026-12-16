function computeInitials(name, email) {
  if (name) {
    const parts = name.trim().split(/\s+/)
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
    }
    return parts[0]?.[0]?.toUpperCase() || '?'
  }
  if (email) {
    const local = email.split('@')[0]
    if (local.length >= 2) {
      return `${local[0]}${local[local.length - 1]}`.toUpperCase()
    }
    return local[0]?.toUpperCase() || '?'
  }
  return 'A'
}

export default function Avatar({
  src,
  name,
  email,
  size = 'h-9 w-9',
  label,
}) {
  const initials = computeInitials(name, email)
  const hasImage = Boolean(src)

  return (
    <span
      className={`relative shrink-0 ${size}`}
      aria-label={label || (name || email || 'User profile')}
    >
      {hasImage ? (
        <img
          src={src}
          alt=""
          aria-hidden="true"
          className="h-full w-full rounded-full object-cover border border-slate-700/80"
        />
      ) : (
        <div className="flex h-full w-full items-center justify-center rounded-full border border-slate-700/80 bg-slate-800 text-slate-300 text-xs font-medium">
          {initials}
        </div>
      )}
      <span className="absolute -right-1 -bottom-1 flex h-2 w-2 items-center justify-center rounded-full border border-slate-950 bg-emerald-400">
        <span
          className="h-1.5 w-1.5 rounded-full bg-current"
          aria-hidden="true"
        />
      </span>
    </span>
  )
}
