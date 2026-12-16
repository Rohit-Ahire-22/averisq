import BrandMark from '../components/common/BrandMark'

export default function AuthLayout({ title, subtitle, children, footer }) {
  return (
    <main className="relative flex min-h-screen items-center justify-center bg-slate-950 px-4 py-12">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,rgba(14,165,233,0.08),transparent_55%)]"
      />
      <div className="relative w-full max-w-md">
        <div className="mb-7 flex items-center justify-between">
          <BrandMark to="/" subtitle="API reliability platform" />
        </div>

        <section className="ui-card-elevated p-6 sm:p-8">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50">{title}</h1>
          <p className="mt-2 text-sm leading-6 text-slate-400">{subtitle}</p>
          <div className="mt-6">{children}</div>
        </section>

        {footer ? (
          <p className="mt-6 text-center text-sm text-slate-400">{footer}</p>
        ) : null}
      </div>
    </main>
  )
}
