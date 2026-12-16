import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import MonitorHealthPanel from '../analytics/MonitorHealthPanel'
import MonitorCardList from './MonitorCardList'
import MonitorInfoCard from './MonitorInfoCard'

const baseMonitor = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Primary API',
  url: 'https://api.example.com/health',
  interval: 60,
  status: 'active',
  method: 'GET',
}

function renderCardList(monitor) {
  return render(
    <MemoryRouter>
      <MonitorCardList
        monitors={[monitor]}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
        busyId={null}
      />
    </MemoryRouter>,
  )
}

describe('monitor card method color identity', () => {
  it('card has rounded corners, border, padding and hover effects', () => {
    const { container } = renderCardList(baseMonitor)
    const card = container.querySelector('article')

    expect(card.className).toContain('rounded-xl')
    expect(card.className).toContain('border')
    expect(card.className).toContain('p-5')
    expect(card.className).toContain('transition-colors')
    expect(card.className).toContain('hover:border-emerald-500/40')
    expect(card.className).toContain('hover:bg-emerald-500/10')
    expect(card.className).toContain('focus-within:ring-1')
    expect(card.className).toContain('focus-within:ring-emerald-500/20')
  })

  it('uses the neutral card fallback for unknown or missing methods', () => {
    const { container } = renderCardList({ ...baseMonitor, method: 'UNKNOWN' })
    const card = container.querySelector('article')

    expect(card.className).toContain('border-slate-800')
    expect(card.className).toContain('bg-slate-900/60')
    expect(screen.getByLabelText('Method: UNKNOWN')).toBeInTheDocument()
  })

  it('applies the same method accent to the monitor detail card', () => {
    const { container } = render(
      <MonitorInfoCard monitor={{ ...baseMonitor, method: 'PUT' }} />,
    )
    const section = container.querySelector('section')

    expect(section.className).toContain('rounded-xl border p-5 sm:p-6')
    expect(section.className).toContain('border-amber-500/40')
    expect(section.className).toContain('bg-amber-950/20')
    expect(section.className).toContain(
      'shadow-[inset_4px_0_0_rgba(245,158,11,0.9)]',
    )
  })

  it('keeps the monitor card status badge styling independent of method color', () => {
    renderCardList({ ...baseMonitor, method: 'DELETE', status: 'paused' })

    const status = screen.getByText('paused')
    expect(status.className).toContain('border-emerald-500/40')
    expect(status.className).toContain('bg-emerald-500/10')
    expect(status.className).toContain('text-emerald-300')
  })

  it('keeps the detail status badge styling independent of method color', () => {
    const { rerender } = render(
      <MonitorInfoCard monitor={{ ...baseMonitor, method: 'POST', status: 'active' }} />,
    )

    const active = screen.getByText('active')
    expect(active.className).toContain('border-emerald-500/40')
    expect(active.className).toContain('bg-emerald-500/10')
  })
})