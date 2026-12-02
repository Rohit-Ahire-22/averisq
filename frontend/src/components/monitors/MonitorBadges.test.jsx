import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { MonitorMethodBadge, MonitorProtocolBadge } from './MonitorBadges'
import MonitorCardList from './MonitorCardList'
import MonitorInfoCard from './MonitorInfoCard'

const baseMonitor = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Primary API',
  url: 'http://api.example.com/health',
  interval: 60,
  status: 'active',
  method: 'POST',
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

const methodColors = [
  ['GET', 'border-green-300', 'text-green-800', 'dark:text-green-300'],
  ['POST', 'border-blue-300', 'text-blue-800', 'dark:text-blue-300'],
  ['PUT', 'border-purple-300', 'text-purple-800', 'dark:text-purple-300'],
  ['PATCH', 'border-amber-300', 'text-amber-900', 'dark:text-amber-300'],
  ['DELETE', 'border-red-300', 'text-red-800', 'dark:text-red-300'],
  ['HEAD', 'border-slate-300', 'text-slate-700', 'dark:text-slate-200'],
]

describe('monitor method badges', () => {
  it.each(methodColors)(
    '%s uses its assigned light and dark theme colors',
    (method, borderClass, textClass, darkTextClass) => {
      render(<MonitorMethodBadge method={method} />)

      const badge = screen.getByLabelText(`Method: ${method}`)
      expect(badge).toHaveTextContent(method)
      expect(badge.className).toContain('shrink-0')
      expect(badge.className).toContain('rounded-full')
      expect(badge.className).toContain('px-2.5')
      expect(badge.className).toContain(borderClass)
      expect(badge.className).toContain(textClass)
      expect(badge.className).toContain(darkTextClass)
    },
  )

  it('updates the method badge when the method changes', () => {
    const view = render(<MonitorMethodBadge method="PATCH" />)

    expect(screen.getByLabelText('Method: PATCH').className).toContain(
      'text-amber-900',
    )

    view.rerender(<MonitorMethodBadge method="PUT" />)

    expect(screen.queryByLabelText('Method: PATCH')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Method: PUT')).toHaveTextContent('PUT')
    expect(screen.getByLabelText('Method: PUT').className).toContain(
      'text-purple-800',
    )
  })

  it.each([undefined, null, '', 'TRACE', 42])(
    'uses the neutral fallback for unknown or missing methods: %s',
    (method) => {
      render(<MonitorMethodBadge method={method} />)

      const badge = screen.getByLabelText('Method: UNKNOWN')
      expect(badge).toHaveTextContent('UNKNOWN')
      expect(badge.className).toContain('border-slate-300')
      expect(badge.className).toContain('text-slate-700')
      expect(badge.className).toContain('dark:text-slate-200')
    },
  )
})

describe('monitor protocol badges', () => {
  it.each([
    ['https://api.example.com/health', 'HTTPS', 'text-green-800', 'dark:text-green-300'],
    ['http://api.example.com/health', 'HTTP', 'text-amber-900', 'dark:text-amber-300'],
  ])(
    '%s keeps its independent protocol colors',
    (url, protocol, textClass, darkTextClass) => {
      render(<MonitorProtocolBadge url={url} />)

      const badge = screen.getByLabelText(`Protocol: ${protocol}`)
      expect(badge).toHaveTextContent(protocol)
      expect(badge.className).toContain(textClass)
      expect(badge.className).toContain(darkTextClass)
    },
  )

  it('keeps protocol and method colors independent', () => {
    render(
      <>
        <MonitorProtocolBadge url="https://api.example.com/health" />
        <MonitorMethodBadge method="POST" />
      </>,
    )

    expect(screen.getByLabelText('Protocol: HTTPS').className).toContain(
      'text-green-800',
    )
    expect(screen.getByLabelText('Method: POST').className).toContain(
      'text-blue-800',
    )
  })
})

describe('shared badges in monitor views', () => {
  it('shows warning styling for HTTP and updates when the URL and method change', () => {
    const view = renderCardList(baseMonitor)

    const httpBadge = screen.getByLabelText('Protocol: HTTP')
    expect(httpBadge).toHaveTextContent('HTTP')
    expect(httpBadge.className).toContain('text-amber-900')
    expect(screen.getByLabelText('Method: POST')).toHaveTextContent('POST')
    expect(screen.getByLabelText('Method: POST').className).toContain(
      'text-blue-800',
    )

    view.rerender(
      <MemoryRouter>
        <MonitorCardList
          monitors={[{ ...baseMonitor, url: 'https://api.example.com/health', method: 'GET' }]}
          onEdit={vi.fn()}
          onDelete={vi.fn()}
          busyId={null}
        />
      </MemoryRouter>,
    )

    expect(screen.queryByLabelText('Protocol: HTTP')).not.toBeInTheDocument()
    const httpsBadge = screen.getByLabelText('Protocol: HTTPS')
    expect(httpsBadge).toHaveTextContent('HTTPS')
    expect(httpsBadge.className).toContain('text-green-800')
    expect(screen.getByLabelText('Method: GET')).toHaveTextContent('GET')
    expect(screen.getByLabelText('Method: GET').className).toContain(
      'text-green-800',
    )
  })

  it('shows protocol and method badges on the monitor detail card', () => {
    render(
      <MonitorInfoCard
        monitor={{
          ...baseMonitor,
          url: 'http://api.example.com/health',
          method: 'DELETE',
        }}
      />,
    )

    expect(screen.getByLabelText('Protocol: HTTP')).toHaveTextContent('HTTP')
    expect(screen.getByLabelText('Protocol: HTTP').className).toContain(
      'text-amber-900',
    )
    expect(screen.getByLabelText('Method: DELETE')).toHaveTextContent('DELETE')
    expect(screen.getByLabelText('Method: DELETE').className).toContain(
      'text-red-800',
    )
  })
})
