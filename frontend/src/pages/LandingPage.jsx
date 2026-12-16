import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'

// All data is illustrative - no live API calls or fabricated claims
const MONITOR = {
  name: 'Payments API — /v1/charges',
  url: 'https://api.averisq-demo.example/v1/charges',
  method: 'POST',
  protocol: 'HTTPS',
  // Health cycles through healthy only for illustrative display
  health: 'healthy',
  responseTime: '142 ms',
  lastCheck: '2m ago',
  history: [98, 96, 100, 94, 99, 97, 100, 95, 98, 100],
  recentChecks: [
    { time: '27s ago', status: 'healthy', responseTime: '138 ms' },
    { time: '3m ago', status: 'healthy', responseTime: '145 ms' },
    { time: '8m ago', status: 'degraded', responseTime: '210 ms' },
    { time: '15m ago', status: 'healthy', responseTime: '131 ms' },
  ],
  // Incident demonstration - currently no active incident
  hasActiveIncident: false,
  incidentMessage: 'Monitor Payments API — /v1/charges is now degraded. 1 incident opened.',
}

// Check if reduced motion is preferred
const prefersReducedMotion =
  typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false

const FEATURES = [
  {
    title: 'HTTP(S) monitors',
    body: 'Check GET, POST, PUT, PATCH, DELETE, and HEAD endpoints with configurable headers, request bodies, expected status codes, and timeouts.',
  },
  {
    title: 'Check history',
    body: 'Filter past checks, inspect request and response details, and understand what changed before an incident.',
  },
  {
    title: 'Incident timeline',
    body: 'See when incidents open, update, and resolve with a timeline that keeps monitor and notification context together.',
  },
  {
    title: 'Analytics',
    body: 'Review uptime, response time, recent checks, and monitor health across the time ranges that matter to you.',
  },
  {
    title: 'Real-time awareness',
    body: 'Receive in-app notifications and live toasts when monitors and incidents change, without refreshing the dashboard.',
  },
  {
    title: 'Email notifications',
    body: 'Verify your address and choose whether incident-opened and incident-resolved emails are sent.',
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

function BrandMark() {
  return (
    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-500 font-bold text-slate-950">
      A
    </span>
  )
}

function SectionHeading({ eyebrow, title, description }) {
  return (
    <div className="max-w-2xl">
      <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-400">
        {eyebrow}
      </p>
      <h2 className="mt-3 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
        {title}
      </h2>
      {description ? (
        <p className="mt-4 text-sm leading-6 text-slate-400 sm:text-base">
          {description}
        </p>
      ) : null}
    </div>
  )
}

export default function LandingPage() {
  // Animation state for hero dashboard
  const [graphDrawn, setGraphDrawn] = useState(false)
  const [showIncident, setShowIncident] = useState(false)

  // Draw the graph progressively on mount
  useEffect(() => {
    if (prefersReducedMotion) {
      setGraphDrawn(true)
      return
    }
    setTimeout(() => setGraphDrawn(true), 1000)
  }, [prefersReducedMotion])

  // Incident notification state
  useEffect(() => {
    if (!MONITOR.hasActiveIncident) return
    setShowIncident(true)
  }, [MONITOR.hasActiveIncident])

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:font-semibold focus:text-slate-950"
      >
        Skip to content
      </a>

      <header className="border-b border-slate-800 bg-slate-950/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between gap-4">
            <Link to="/" className="flex items-center gap-3" aria-label="Averisq home">
              <BrandMark />
              <span>
                <span className="block font-semibold tracking-tight text-slate-100">Averisq</span>
                <span className="block text-xs text-slate-500">API reliability platform</span>
              </span>
            </Link>

            <div className="flex items-center gap-2 sm:gap-3">
              <Link
                to="/login"
                className="rounded-lg px-3 py-2 text-sm font-medium text-slate-300 transition hover:bg-slate-800 hover:text-slate-50"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                className="inline-flex items-center justify-center rounded-lg bg-sky-500 px-3 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 sm:px-4"
              >
                Create account
              </Link>
            </div>
          </div>

          <nav aria-label="Landing page" className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-slate-400">
            <a className="transition hover:text-slate-100" href="#product">Product</a>
            <a className="transition hover:text-slate-100" href="#features">Features</a>
            <a className="transition hover:text-slate-100" href="#how-it-works">How it works</a>
            <a className="transition hover:text-slate-100" href="#reliability">Reliability</a>
          </nav>
        </div>
      </header>

      <main id="main-content">
        <section className="border-b border-slate-800">
          <div className="mx-auto grid max-w-6xl gap-10 px-4 py-16 sm:px-6 sm:py-20 lg:grid-cols-[1.15fr_0.85fr] lg:items-center lg:gap-16 lg:px-8 lg:py-24">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-400">
                API monitoring for teams that ship
              </p>
              <h1 className="mt-4 max-w-3xl text-4xl font-semibold tracking-tight text-slate-50 sm:text-5xl lg:text-6xl">
                Know when your APIs stop behaving as expected.
              </h1>
              <p className="mt-6 max-w-2xl text-base leading-7 text-slate-400 sm:text-lg">
                Averisq checks your HTTP(S) endpoints, records every result, and connects failing checks to incidents, analytics, and notifications in one focused workspace.
              </p>
              <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                <Link
                  to="/register"
                  className="inline-flex items-center justify-center rounded-lg bg-sky-500 px-5 py-3 text-sm font-semibold text-slate-950 transition hover:bg-sky-400"
                >
                  Start monitoring
                </Link>
                <Link
                  to="/login"
                  className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-5 py-3 text-sm font-semibold text-slate-200 transition hover:border-slate-600 hover:bg-slate-900"
                >
                  Sign in
                </Link>
              </div>
              <p className="mt-5 text-sm text-slate-500">
                Google and GitHub sign-in are available alongside email and password.
              </p>
            </div>

            <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 sm:p-6 section-reveal">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-wide text-slate-500">Monitor overview</p>
                  <p className="mt-1 font-semibold text-slate-100">Payments API health</p>
                </div>
                <span
                  className={`rounded-full border-2 border-emerald-500/40 bg-emerald-500/10 text-emerald-300 ${graphDrawn ? 'status-pulse' : ''}`}
                >
                  Healthy
                </span>
              </div>
              <div className="mt-6 grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                  <p className="text-xs uppercase tracking-wide text-slate-500">Method</p>
                  <p className="mt-1 text-sm font-semibold text-blue-300">POST</p>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                  <p className="text-xs uppercase tracking-wide text-slate-500">Protocol</p>
                  <p className="mt-1 text-sm font-semibold text-emerald-300">HTTPS</p>
                </div>
              </div>
              <div className="mt-6 space-y-3">
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span className="text-slate-400">Last check</span>
                  <span className="font-medium text-slate-200">Successful</span>
                </div>
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span className="text-slate-400">Expected status</span>
                  <span className="font-medium text-slate-200">Configurable</span>
                </div>
                <div className="flex items-center justify-between gap-3 text-sm">
                  <span className="text-slate-400">Check history</span>
                  <span className="font-medium text-slate-200">Recorded</span>
                </div>
              </div>

              {/* Recent activity entries - staggered entrance */}
              <div className="mt-6 space-y-3">
                {MONITOR.recentChecks.map((check, index) => (
                  <div
                    key={index}
                    className={`flex items-center justify-between gap-3 text-sm animate-in`}
                    style={{ animationDelay: `${index * 100}ms` }}
                  >
                    <span>{check.time}</span>
                    <span
                      className={`w-2 h-2 rounded-full ${check.status === 'healthy'
                        ? 'bg-emerald-500'
                        : check.status === 'degraded'
                          ? 'bg-amber-500'
                          : 'bg-rose-500'}`}
                    />
                    <span className="text-slate-400 ml-2">{check.responseTime}</span>
                  </div>
                ))}
              </div>

              {/* Incident notification demonstration */}
              {MONITOR.hasActiveIncident && (
                <div
                  role="alert"
                  aria-live="polite"
                  className={`mt-4 p-3 rounded-lg bg-slate-900/80 border-l-4 border-emerald-500/50 transition-all duration-200 ${showIncident ? 'incident-slide-in' : 'incident-slide-out'}`}
                >
                  {showIncident && (
                    < >
                      <span className="flex items-center gap-2">
                        <svg
                          width="16"
                          height="16"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.5"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          className="shrink-0 text-emerald-400"
                          aria-hidden="true"
                          role="img"
                          aria-label="Incident warning"
                        >
                          <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
                          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
                        </svg>
                        <span className="text-emerald-300 font-medium">{MONITOR.incidentMessage}</span>
                      </span>
                    </>
                  )}
                </div>
              )}

              <p className="mt-6 border-t border-slate-800 pt-4 text-xs leading-5 text-slate-500">
                Illustrative dashboard preview using labels that describe existing Averisq capabilities. No live
                account data is shown.
              </p>
            </div>
          </div>
        </section>

        <section id="product" className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8">
          <SectionHeading
            eyebrow="Product overview"
            title="One place for the signals that matter"
            description="Averisq is built around the check, the context behind it, and the people who need to know. Every capability below is already part of the application."
          />
          <div id="features" className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((feature) => (
              <article
                key={feature.title}
                className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 transition hover:border-slate-700"
              >
                <h3 className="text-base font-semibold text-slate-100">{feature.title}</h3>
                <p className="mt-3 text-sm leading-6 text-slate-400">{feature.body}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="how-it-works" className="border-y border-slate-800 bg-slate-900/40">
          <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8">
            <SectionHeading
              eyebrow="How it works"
              title="From endpoint to answer, without the guesswork"
              description="Configure a monitor once, then use the recorded checks to understand reliability over time."
            />
            <ol className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((step) => (
                <li key={step.number} className="rounded-xl border border-slate-800 bg-slate-950/60 p-5">
                  <span className="text-xs font-semibold tracking-[0.2em] text-sky-400">
                    {step.number}
                  </span>
                  <h3 className="mt-3 text-base font-semibold text-slate-100">{step.title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-400">{step.body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="reliability" className="mx-auto max-w-6xl px-4 py-16 sm:px-6 sm:py-20 lg:px-8">
          <div className="grid gap-8 lg:grid-cols-2 lg:items-start">
            <SectionHeading
              eyebrow="Monitoring and incidents"
              title="See the failure, follow the story, resolve with confidence"
              description="Health states, uptime views, response-time charts, check history, and incident timelines are designed to work together so you can move from symptom to cause quickly."
            />
            <div className="space-y-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <h3 className="text-sm font-semibold text-slate-100">Know the current state</h3>
                <p className="mt-2 text-sm leading-6 text-slate-400">
                  Monitor cards and detail views show health, protocol, method, timing, and recent results in a consistent layout.
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <h3 className="text-sm font-semibold text-slate-100">Understand what changed</h3>
                <p className="mt-2 text-sm leading-6 text-slate-400">
                  Filter check history, inspect individual results, and follow incident events as they are recorded.
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
                <h3 className="text-sm font-semibold text-slate-100">Share the right signal</h3>
                <p className="mt-2 text-sm leading-6 text-slate-400">
                  Use the notification center and live toasts for in-app updates, or enable verified incident emails.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section id="get-started" className="border-t border-slate-800 bg-slate-900/40">
          <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-16 sm:px-6 sm:py-20 lg:flex-row lg:items-center lg:justify-between lg:px-8">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
                Put your endpoints on the map.
              </h2>
              <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-400 sm:text-base">
                Create an account to configure monitors and start reviewing reliability data in your dashboard.
              </p>
            </div>
            <div className="flex flex-col gap-3 sm:flex-row">
              <Link
                to="/register"
                className="inline-flex items-center justify-center rounded-lg bg-sky-500 px-5 py-3 text-sm font-semibold text-slate-950 transition hover:bg-sky-400"
              >
                Create account
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center justify-center rounded-lg border border-slate-700 px-5 py-3 text-sm font-semibold text-slate-200 transition hover:border-slate-600 hover:bg-slate-900"
              >
                Sign in
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-800">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-10 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
          <div className="flex items-center gap-3">
            <BrandMark />
            <div>
              <p className="font-semibold text-slate-100">Averisq</p>
              <p className="text-xs text-slate-500">API reliability and observability platform</p>
            </div>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-slate-400">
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
