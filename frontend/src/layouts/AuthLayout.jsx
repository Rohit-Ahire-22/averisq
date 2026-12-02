import { Link } from 'react-router-dom'

export default function AuthLayout({ title, subtitle, children, footer }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 flex items-center gap-3">
          <Link
            to="/"
            aria-label="Averisq home"
            className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-500 text-lg font-bold text-slate-950"
          >
            A
          </Link>
          <div>
            <p className="text-lg font-semibold tracking-tight text-slate-100">Averisq</p>
            <p className="text-xs text-slate-400">API reliability platform</p>
          </div>
        </div>

        <section className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6 shadow-2xl shadow-black/20 sm:p-8">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">{title}</h1>
          <p className="mt-2 text-sm text-slate-400">{subtitle}</p>
          <div className="mt-7">{children}</div>
        </section>

        {footer ? (
          <p className="mt-6 text-center text-sm text-slate-400">{footer}</p>
        ) : null}
      </div>
    </main>
  )
}
