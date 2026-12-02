import { MemoryRouter } from 'react-router-dom'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import LandingPage from './LandingPage'

function renderPage() {
  return render(
    <MemoryRouter>
      <LandingPage />
    </MemoryRouter>,
  )
}

describe('LandingPage', () => {
  it('explains the implemented product without requiring authentication', () => {
    renderPage()

    expect(
      screen.getByRole('heading', {
        name: /Know when your APIs stop behaving as expected/i,
      }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'HTTP(S) monitors' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Check history' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Incident timeline' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Analytics' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Real-time awareness' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Email notifications' })).toBeInTheDocument()
  })

  it('links authentication calls to action to the existing auth flow', () => {
    renderPage()

    const signInLinks = screen
      .getAllByRole('link', { name: /^sign in$/i })
      .filter((link) => link.getAttribute('href') === '/login')
    const createAccountLinks = screen
      .getAllByRole('link', { name: /create account/i })
      .filter((link) => link.getAttribute('href') === '/register')

    expect(signInLinks.length).toBeGreaterThan(0)
    expect(createAccountLinks.length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: /start monitoring/i })).toHaveAttribute(
      'href',
      '/register',
    )
  })

  it('provides working in-page navigation targets', () => {
    renderPage()

    expect(screen.getByRole('navigation', { name: 'Landing page' })).toBeInTheDocument()
    for (const id of ['product', 'features', 'how-it-works', 'reliability', 'get-started']) {
      expect(document.getElementById(id)).toBeInTheDocument()
    }
  })

  it('does not invent testimonials, logos, statistics, or uptime guarantees', () => {
    renderPage()

    expect(screen.queryByText(/testimonial/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/trusted by/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/99\.9/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/guaranteed uptime/i)).not.toBeInTheDocument()
  })
})
