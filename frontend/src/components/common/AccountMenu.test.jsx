import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { TOKEN_STORAGE_KEY } from '../../api/tokenStorage'
import { AuthProvider } from '../../context/AuthContext'
import AccountMenu from './AccountMenu'

function renderInRouter(user) {
  const { container } = render(
    <MemoryRouter>
      <AuthProvider>
        <AccountMenu user={user} />
      </AuthProvider>
    </MemoryRouter>,
  )
  return { container }
}

function openMenu() {
  fireEvent.click(screen.getByRole('button', { name: 'Account menu' }))
  return within(screen.getByRole('menu'))
}

function finishExit() {
  act(() => {
    vi.advanceTimersByTime(120)
  })
}

describe('AccountMenu', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.setItem(TOKEN_STORAGE_KEY, 'stored-token')
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('renders an account trigger with avatar and fallback label', () => {
    renderInRouter(null)
    expect(screen.getByRole('button', { name: 'Account menu' })).toBeInTheDocument()
    expect(screen.getByText('Account')).toBeInTheDocument()
  })

  it('displays the user name and email when available', () => {
    renderInRouter({ name: 'Ada Lovelace', email: 'ada@example.com' })
    const menu = openMenu()
    expect(menu.getByText('Ada Lovelace')).toBeInTheDocument()
    expect(menu.getByText('ada@example.com')).toBeInTheDocument()
    expect(menu.getByText('AL')).toBeInTheDocument()
  })

  it('displays email and generated initials when only email is available', () => {
    renderInRouter({ email: 'ada@example.com' })
    const menu = openMenu()
    expect(menu.getByText('ada@example.com')).toBeInTheDocument()
    expect(menu.queryByText('Ada Lovelace')).not.toBeInTheDocument()
    expect(menu.getByText('AA')).toBeInTheDocument()
  })

  it('uses a neutral avatar when no usable user information exists', () => {
    renderInRouter(null)
    const menu = openMenu()
    expect(menu.getByText('—')).toBeInTheDocument()
    expect(menu.getByText('A')).toBeInTheDocument()
  })

  it('opens the menu and reveals Settings and Log out', () => {
    renderInRouter({ email: 'ada@example.com' })
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    openMenu()
    expect(screen.getByRole('menu')).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Settings' })).toBeInTheDocument()
    expect(screen.getByRole('menuitem', { name: 'Log out' })).toBeInTheDocument()
  })

  it('calls the existing logout implementation, clearing the token', () => {
    renderInRouter({ email: 'ada@example.com' })
    openMenu()
    fireEvent.click(screen.getByRole('menuitem', { name: 'Log out' }))
    expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull()
    expect(screen.getByRole('menu')).toBeInTheDocument()
    finishExit()
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('closes the menu on Escape and restores focus to the trigger', () => {
    const { container } = renderInRouter({ email: 'ada@example.com' })
    openMenu()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.getByRole('menu')).toBeInTheDocument()
    finishExit()
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    expect(container.querySelector('button[aria-label="Account menu"]')).toHaveFocus()
  })

  it('closes the menu when clicking outside', () => {
    renderInRouter({ email: 'ada@example.com' })
    openMenu()
    fireEvent.mouseDown(document.documentElement, { target: document.documentElement })
    expect(screen.getByRole('menu')).toBeInTheDocument()
    finishExit()
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('navigates between menu items with arrow keys', () => {
    renderInRouter({ email: 'ada@example.com' })
    openMenu()
    const settingsItem = screen.getByRole('menuitem', { name: 'Settings' })
    const logoutItem = screen.getByRole('menuitem', { name: 'Log out' })
    fireEvent.keyDown(document, { key: 'ArrowDown' })
    expect(document.activeElement).toBe(settingsItem)
    fireEvent.keyDown(document, { key: 'ArrowDown' })
    expect(document.activeElement).toBe(logoutItem)
  })
})
