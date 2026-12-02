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

const methodCardColors = [
  ['GET', 'border-green-500/40', 'bg-green-950/20', 'rgba(34,197,94,0.85)'],
  ['POST', 'border-blue-500/40', 'bg-blue-950/20', 'rgba(59,130,246,0.85)'],
  ['PUT', 'border-purple-500/40', 'bg-purple-950/20', 'rgba(168,85,247,0.85)'],
  ['PATCH', 'border-amber-500/40', 'bg-amber-950/20', 'rgba(245,158,11,0.9)'],
  ['DELETE', 'border-red-500/40', 'bg-red-950/20', 'rgba(239,68,68,0.85)'],
  ['HEAD', 'border-slate-500/40', 'bg-slate-800/40', 'rgba(148,163,184,0.7)'],
]

describe('monitor card method color identity', () => {
  it.each(methodCardColors)(
    '%s cards use their method-specific tint, border, and accent',
    (method, borderClass, backgroundClass, accent) => {
      const { container } = renderCardList({ ...baseMonitor, method })
      const card = container.querySelector('article')

      expect(card.className).toContain('rounded-xl border p-5')
      expect(card.className).toContain(borderClass)
      expect(card.className).toContain(backgroundClass)
      expect(card.className).toContain(`shadow-[inset_4px_0_0_${accent}]`)
      expect(card.className).toContain('hover:ring-1')
    },
  )

  it.each([undefined, null, '', 'TRACE', 42])(
    'uses the neutral card fallback for unknown or missing methods: %s',
    (method) => {
      const { container } = renderCardList({ ...baseMonitor, method })
      const card = container.querySelector('article')

      expect(card.className).toContain('border-slate-500/40')
      expect(card.className).toContain('bg-slate-800/40')
      expect(card.className).toContain(
        'shadow-[inset_4px_0_0_rgba(148,163,184,0.7)]',
      )
      expect(screen.getByLabelText('Method: UNKNOWN')).toBeInTheDocument()
    },
  )

  it('applies the same method accent to the monitor detail card', () => {
    const { container } = render(
      <MonitorInfoCard monitor={{ ...baseMonitor, method: 'PUT' }} />,
    )
    const section = container.querySelector('section')

    expect(section.className).toContain('rounded-xl border p-5 sm:p-6')
    expect(section.className).toContain('border-purple-500/40')
    expect(section.className).toContain('bg-purple-950/20')
    expect(section.className).toContain(
      'shadow-[inset_4px_0_0_rgba(168,85,247,0.85)]',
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
    expect(active.className).toContain('text-emerald-300')

    rerender(
      <MonitorInfoCard monitor={{ ...baseMonitor, method: 'POST', status: 'paused' }} />,
    )

    const paused = screen.getByText('paused')
    expect(paused.className).toContain('border-slate-600')
    expect(paused.className).toContain('bg-slate-800')
    expect(paused.className).toContain('text-slate-300')
  })

  it('does not alter health-panel health colors', () => {
    render(
      <MonitorHealthPanel
        monitors={[
          {
            monitor_id: baseMonitor.id,
            name: baseMonitor.name,
            health: 'unhealthy',
            open_incidents: 0,
          },
        ]}
      />,
    )

    expect(screen.getByText('Unhealthy').className).toContain('text-rose-300')
  })
})
