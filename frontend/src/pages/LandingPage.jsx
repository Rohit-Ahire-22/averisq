import { Link } from 'react-router-dom'

import BrandMark from '../components/common/BrandMark'

// Illustrative preview data only — no live API calls or fabricated statistics
const PREVIEW_MONITOR = {
  name: 'Payments API — /v1/charges',
  url: 'https://api.example.com/v1/charges',
  method: 'POST',
  protocol: 'HTTPS',
  interval: '60s',
  recentChecks: [
    { time: '27s ago', status: 'healthy', code: '200', responseTime: '138 ms' },
    { time: '3m ago', status: 'healthy', code: '200', responseTime: '145 ms' },
    { time: '8m ago', status: 'degraded', code: '200', responseTime: '210 ms' },
    { time: '15m ago', status: 'healthy', code: '200', responseTime: '131 ms' },
  ],
}

const FEATURES = [
  {
    title: 'HTTP(S) monitors',
    body: 'Check GET, POST, PUT, PATCH, DELETE, and HEAD endpoints with configurable headers, request bodies, expected status codes, and timeouts.',
    icon: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm-3.5-9h7M12 8.5v7',
  },
  {
    title: 'Check history',
    body: 'Filter past checks, inspect request and response details, and understand what changed before an incident.',
    icon: 'M12 8v4l3 2m6-2a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  },
  {
    title: 'Incident timeline',
    body: 'See when incidents open, update, and resolve with a timeline that keeps monitor and notification context together.',
    icon: 'M9 12h6m-6 4h4M7 4h10a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z',
  },
  {
    title: 'Analytics',
    body: 'Review uptime, response time, recent checks, and monitor health across the time ranges that matter to you.',
    icon: 'M4 19h16M7 15v-4m5 4V7m5 8v-6',
  },
  {
    title: 'Real-time awareness',
    body: 'Receive in-app notifications and live toasts when monitors and incidents change, without refreshing the dashboard.',
    icon: 'M3 12h4l2.5-6.5L13.5 18l2.5-6h5',
  },
  {
    title: 'Email notifications',
    body: 'Verify your address and choose whether incident-opened and incident-resolved emails are sent.',
    icon: 'M4 6h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Zm17 1-9 6-9-6',
  },
]

const STEPS = [
  {
    number: '01',
    title: 'Add a monitor',
    body: 'Choose an HTTPS or HTTP endpoint and the request method that matches how your service is used.',
  },
  {
    number: '02',
    title: 'Define expected behavior',
    body: 'Set request headers, a body where the method supports one, an expected status code, and a timeout.',
  },
  {
    number: '03',
    title: 'Watch the results',
    body: 'Review health, check history, analytics, and incidents as Averisq records each scheduled check.',
  },
  {
    number: '04',
    title: 'Stay informed',
    body: 'Follow changes through the notification center, live toasts, and optional incident emails.',
  },
]

function SectionHeading({ eyebrow, title, description }) {
  return (
    <div className="max-w-2xl">
      <p className="ui-eyebrow">{eyebrow}</p>
      <h2 className="mt-2.5 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
        {title}
      </h2>
      {description ? (
        <p className="mt-3.5 text-sm leading-6 text-slate-400 sm:text-base">
          {description}
        </p>
      ) : null}
    </div>
  )
}

function PreviewTelemetryChart() {
  return (
    <div className="rounded-xl border border-slate-800/90 bg-slate-950/80 p-3.5">
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-medium text-slate-300">24-hour response time</span>
        <span className="font-mono text-sky-300">Illustrative view</span>
      </div>
      <svg
        viewBox="0 0 360 96"
        className="mt-2.5 h-24 w-full"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="landing-preview-area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#38bdf8" stopOpacity="0" />
          </linearGradient>
        </defs>
        <line x1="0" y1="20" x2="360" y2="20" stroke="#1e293b" strokeDasharray="3 4" />
        <line x1="0" y1="48" x2="360" y2="48" stroke="#1e293b" strokeDasharray="3 4" />
        <line x1="0" y1="76" x2="360" y2="76" stroke="#334155" />
        <path
          d="M 8 56 L 44 52 L 80 58 L 116 46 L 152 49 L 188 30 L 224 44 L 260 47 L 296 42 L 332 45 L 352 41 L 352 76 L 8 76 Z"
          fill="url(#landing-preview-area)"
        />
        <polyline
          fill="none"
          stroke="#38bdf8"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
          points="8,56 44,52 80,58 116,46 152,49 188,30 224,44 260,47 296,42 332,45 352,41"
        />
        <circle cx="188" cy="30" r="3.5" fill="#070e1b" stroke="#f59e0b" strokeWidth="2" />
        <circle cx="352" cy="41" r="3.5" fill="#38bdf8" />
        <text x="8" y="90" fill="#64748b" fontSize="9">24h ago</text>
        <text x="180" y="90" fill="#64748b" fontSize="9" textAnchor="middle">12h ago</text>
        <text x="352" y="90" fill="#94a3b8" fontSize="9" textAnchor="end">Now</text>
      </svg>
    </div>
  )
}

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:font-semibold focus:text-slate-950"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8">
          <div className="min-w-0 shrink-0">
            <BrandMark to="/" subtitle="API reliability platform" compact />
          </div>

          <nav
            aria-label="Landing page"
            className="order-3 flex w-full flex-wrap items-center gap-x-5 gap-y-2 border-t border-slate-800/80 pt-3 text-sm text-slate-300 md:order-2 md:w-auto md:border-t-0 md:pt-0"
          >
            <a className="transition hover:text-slate-50" href="#product">Product</a>
            <a className="transition hover:text-slate-50" href="#features">Features</a>
            <a className="transition hover:text-slate-50" href="#how-it-works">How it works</a>
            <a className="transition hover:text-slate-50" href="#reliability">Reliability</a>
          </nav>

          <div className="order-2 flex shrink-0 items-center gap-2 sm:gap-2.5 md:order-3">
            <Link
              to="/login"
              className="rounded-lg px-3 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-800/80 hover:text-slate-50"
            >
              Sign in
            </Link>
            <Link
              to="/register"
              className="btn-primary px-3.5 py-2 sm:px-4"
            >
              Create account
            </Link>
          </div>
        </div>
      </header>

      <main id="main-content">
        <section className="relative overflow-hidden border-b border-slate-800/90">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(14,165,233,0.12),transparent_55%)]"
          />
          <div className="relative mx-auto grid max-w-7xl gap-12 px-4 py-16 sm:px-6 sm:py-20 lg:grid-cols-[1.05fr_0.95fr] lg:items-center lg:gap-14 lg:px-8 lg:py-24">
            <div>
              <p className="ui-eyebrow">
                API monitoring for teams that ship
              </p>
              <h1 className="mt-4 max-w-2xl text-4xl font-semibold tracking-tight text-slate-50 sm:text-5xl lg:text-[3.25rem] lg:leading-[1.12]">
                Know when your APIs stop behaving as expected.
              </h1>
              <p className="mt-6 max-w-xl text-base leading-7 text-slate-400 sm:text-lg">
                Averisq checks your HTTP(S) endpoints, records every result, and connects failing checks to incidents, analytics, public status pages, and notifications in one focused workspace.
              </p>
              <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
                <Link
                  to="/register"
                  className="btn-primary px-6 py-3"
                >
                  Start monitoring
                </Link>
                <Link
                  to="/login"
                  className="btn-secondary px-6 py-3"
                >
                  Sign in
                </Link>
              </div>
              <p className="mt-5 text-sm text-slate-400">
                Google and GitHub sign-in are available alongside email and password.
              </p>
            </div>

            <div className="ui-card-elevated p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800/80 pb-4">
                <div className="min-w-0">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Monitor workspace
                  </p>
                  <p className="mt-1 truncate text-base font-semibold text-slate-50">
                    {PREVIEW_MONITOR.name}
                  </p>
                  <p className="mt-0.5 truncate font-mono text-xs text-sky-400">
                    {PREVIEW_MONITOR.url}
                  </p>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" aria-hidden="true" />
                  Healthy
                </span>
              </div>

              <div className="mt-4 grid grid-cols-3 gap-2.5">
                <div className="rounded-lg border border-slate-800/90 bg-slate-950/60 p-3">
                  <p className="text-[11px] uppercase tracking-wider text-slate-500">Method</p>
                  <p className="mt-1 font-mono text-xs font-semibold text-sky-300">
                    {PREVIEW_MONITOR.method}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800/90 bg-slate-950/60 p-3">
                  <p className="text-[11px] uppercase tracking-wider text-slate-500">Protocol</p>
                  <p className="mt-1 font-mono text-xs font-semibold text-emerald-300">
                    {PREVIEW_MONITOR.protocol}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-800/90 bg-slate-950/60 p-3">
                  <p className="text-[11px] uppercase tracking-wider text-slate-500">Interval</p>
                  <p className="mt-1 font-mono text-xs font-semibold text-slate-200">
                    {PREVIEW_MONITOR.interval}
                  </p>
                </div>
              </div>

              <div className="mt-4">
                <PreviewTelemetryChart />
              </div>

              <div className="mt-4 rounded-xl border border-slate-800/90 bg-slate-950/60 p-3.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Recent check stream
                </p>
                <ul className="mt-2.5 divide-y divide-slate-800/70">
                  {PREVIEW_MONITOR.recentChecks.map((check) => (
                    <li
                      key={check.time}
                      className="flex items-center justify-between gap-3 py-2 text-xs first:pt-0 last:pb-0"
                    >
                      <span className="flex items-center gap-2 text-slate-300">
                        <span
                          aria-hidden="true"
                          className={`h-2 w-2 rounded-full ${
                            check.status === 'healthy' ? 'bg-emerald-400' : 'bg-amber-400'
                          }`}
                        />
                        <span className="font-mono text-slate-400">HTTP {check.code}</span>
                        <span className="text-slate-400">· {check.time}</span>
                      </span>
                      <span className="font-mono font-medium tabular-nums text-slate-200">
                        {check.responseTime}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <p className="mt-4 border-t border-slate-800/80 pt-3 text-xs leading-5 text-slate-500">
                Illustrative dashboard preview using labels that describe existing Averisq capabilities. No live account data is shown.
              </p>
            </div>
          </div>
        </section>

        <section id="product" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8">
          <SectionHeading
            eyebrow="Product overview"
            title="One place for the signals that matter"
            description="Averisq is built around the check, the context behind it, and the people who need to know. Every capability below is already part of the application."
          />
          <div id="features" className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((feature) => (
              <article
                key={feature.title}
                className="ui-card p-6 transition hover:border-slate-700"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-sky-500/25 bg-sky-500/10 text-sky-400">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="h-5 w-5"
                    aria-hidden="true"
                  >
                    <path d={feature.icon} />
                  </svg>
                </div>
                <h3 className="mt-4 text-base font-semibold text-slate-50">{feature.title}</h3>
                <p className="mt-2.5 text-sm leading-6 text-slate-400">{feature.body}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="how-it-works" className="border-y border-slate-800/90 bg-slate-900/35">
          <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8">
            <SectionHeading
              eyebrow="How it works"
              title="From endpoint to answer, without the guesswork"
              description="Configure a monitor once, then use the recorded checks to understand reliability over time."
            />
            <ol className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((step) => (
                <li key={step.number} className="ui-card bg-slate-950/75 p-6">
                  <span className="inline-flex rounded-md border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 font-mono text-xs font-semibold text-sky-300">
                    {step.number}
                  </span>
                  <h3 className="mt-4 text-base font-semibold text-slate-50">{step.title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-400">{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="reliability" className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8">
          <div className="grid gap-10 lg:grid-cols-2 lg:items-start">
            <SectionHeading
              eyebrow="Monitoring and incidents"
              title="See the failure, follow the story, resolve with confidence"
              description="Health states, uptime views, response-time charts, check history, and incident timelines are designed to work together so you can move from symptom to cause quickly."
            />
            <div className="space-y-4">
              <div className="ui-card p-5">
                <h3 className="text-sm font-semibold text-slate-100">Know the current state</h3>
                <p className="mt-2 text-sm leading-6 text-slate-400">
                  Monitor cards and detail views show health, protocol, method, timing, and recent results in a consistent layout.
                </p>
              </div>
              <div className="ui-card p-5">
                <h3 className="text-sm font-semibold text-slate-100">Understand what changed</h3>
                <p className="mt-2 text-sm leading-6 text-slate-400">
                  Filter check history, inspect individual results, and follow incident events as they are recorded.
                </p>
              </div>
              <div className="ui-card p-5">
                <h3 className="text-sm font-semibold text-slate-100">Share the right signal</h3>
                <p className="mt-2 text-sm leading-6 text-slate-400">
                  Publish public status pages for selected monitors, use the notification center and live toasts for in-app updates, or enable verified incident emails.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section id="get-started" className="border-t border-slate-800/90 bg-slate-900/40">
          <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-16 sm:px-6 sm:py-20 lg:flex-row lg:items-center lg:justify-between lg:px-8">
            <div>
              <p className="ui-eyebrow">Get started</p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
                Put your endpoints on the map.
              </h2>
              <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-400 sm:text-base">
                Create an account to configure monitors and start reviewing reliability data in your dashboard.
              </p>
            </div>
            <div className="flex flex-col gap-3 sm:flex-row">
              <Link to="/register" className="btn-primary px-5 py-3">
                Create account
              </Link>
              <Link to="/login" className="btn-secondary px-5 py-3">
                Sign in
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-800/90 bg-slate-950">
        <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-10 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <BrandMark to="/" subtitle="API reliability and observability platform" />
          <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate-400">
            <a className="transition hover:text-slate-100" href="#product">Product</a>
            <a className="transition hover:text-slate-100" href="#features">Features</a>
            <a className="transition hover:text-slate-100" href="#how-it-works">How it works</a>
            <Link className="transition hover:text-slate-100" to="/login">Sign in</Link>
            <Link className="transition hover:text-slate-100" to="/register">Create account</Link>
          </nav>
        </div>
      </footer>
    </div>
  )
}
