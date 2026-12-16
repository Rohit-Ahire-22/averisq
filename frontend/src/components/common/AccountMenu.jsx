import { useCallback, useEffect, useRef, useState } from 'react'
import { NavLink } from 'react-router-dom'

import { LogoutIcon, SettingsIcon, UserIcon, ChevronDownIcon } from './Icons'
import Avatar from './Avatar'
import { useAuth } from '../../context/AuthContext'

const MENU_ITEMS = [
  { key: 'settings', label: 'Settings', href: '/settings', icon: SettingsIcon },
  { key: 'logout', label: 'Log out', icon: LogoutIcon, action: 'logout' },
]

export default function AccountMenu({ user, className }) {
  const { logout } = useAuth()
  const [open, setOpen] = useState(false)
  const [closing, setClosing] = useState(false)
  const triggerRef = useRef(null)
  const menuRef = useRef(null)
  const [position, setPosition] = useState({ x: 0, y: 0 })

  const email = user?.email ?? null
  const name = user?.name ?? null

  const toggle = useCallback(() => setOpen((prev) => !prev), [])

  const close = useCallback(() => {
    if (closing) return
    setClosing(true)
    setTimeout(() => {
      setClosing(false)
      setOpen(false)
      triggerRef.current?.focus()
    }, 120)
  }, [closing])

  const handleClickOutside = useCallback(
    (event) => {
      if (
        triggerRef.current &&
        !triggerRef.current.contains(event.target) &&
        menuRef.current &&
        !menuRef.current.contains(event.target)
      ) {
        close()
      }
    },
    [close],
  )

  const handleKeyDown = useCallback(
    (event) => {
      if (!open) return

      if (event.key === 'Escape') {
        event.preventDefault()
        close()
        return
      }

      if (event.key === 'Tab') {
        close()
        return
      }

      const menu = menuRef.current
      if (!menu) return

      const focusable = Array.from(
        menu.querySelectorAll('a, button, [role="menuitem"]'),
      ).filter((el) => !el.hasAttribute('disabled') && !el.disabled)

      if (focusable.length === 0) return

      const currentIndex = focusable.indexOf(document.activeElement)

      if (event.key === 'ArrowDown') {
        event.preventDefault()
        const next = (currentIndex + 1) % focusable.length
        focusable[next]?.focus()
      } else if (event.key === 'ArrowUp') {
        event.preventDefault()
        const next = (currentIndex - 1 + focusable.length) % focusable.length
        focusable[next]?.focus()
      } else if (event.key === 'Home') {
        event.preventDefault()
        focusable[0]?.focus()
      } else if (event.key === 'End') {
        event.preventDefault()
        focusable[focusable.length - 1]?.focus()
      }
    },
    [open, close],
  )

  useEffect(() => {
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [handleClickOutside, handleKeyDown])

  useEffect(() => {
    if (open && triggerRef.current) {
      const rect = triggerRef.current.getBoundingClientRect()
      setPosition({ x: rect.left, y: rect.bottom + 4 })
    }
  }, [open])

  const handleItemClick = useCallback(
    (item, event) => {
      if (item.action === 'logout') {
        event.preventDefault()
        close()
        logout()
        return
      }
      close()
    },
    [close, logout],
  )

  const isMobile = window.innerWidth < 640

  return (
    <div className={`relative inline-block ${className || ''}`} onKeyDown={handleKeyDown}>
      <button
        ref={triggerRef}
        type="button"
        aria-label="Account menu"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? 'account-menu' : undefined}
        onClick={toggle}
        className="inline-flex items-center gap-2 rounded-lg border border-slate-700/90 bg-slate-900/70 px-3 py-1.5 text-sm font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500"
      >
        <Avatar src={user?.picture ?? null} name={name} email={email} size="h-7 w-7" label="Account" />
        <span className="hidden sm:inline">
          {name || email || 'Account'}
        </span>
        <ChevronDownIcon className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
      </button>

      {open || closing ? (
        <div
          ref={menuRef}
          id="account-menu"
          role="menu"
          aria-label="Account"
          className={`${
            closing ? 'dropdown-panel-exit' : 'dropdown-panel'
          } absolute z-50 mt-2 w-56 rounded-xl border border-slate-800 bg-slate-900/95 p-1.5 shadow-2xl shadow-black/40 ${
            isMobile
              ? 'left-1/2 -translate-x-1/2 top-full'
              : 'right-0 top-full'
          }`}
          style={{
            transformOrigin: isMobile ? 'top center' : 'top right',
          }}
        >
          <div className="flex flex-col gap-1.5 px-2 py-1">
            <div
              className={`px-3 py-2 border-b border-slate-800/60 ${isMobile ? 'text-center' : ''}`}
            >
              <Avatar
                src={user?.picture ?? null}
                name={name}
                email={email}
                size="h-10 w-10"
                label="User profile"
              />
              <div className="mt-1.5">
                {name ? (
                  <p className="text-sm font-semibold text-slate-100 truncate">{name}</p>
                ) : null}
                <p className="text-xs text-slate-400 truncate">{email || '—'}</p>
              </div>
            </div>

            {MENU_ITEMS.map((item) => (
              <div key={item.key} role="none">
                {item.action === 'logout' ? (
                  <button
                    role="menuitem"
                    type="button"
                    data-testid="account-menu-logout"
                    onClick={(event) => handleItemClick(item, event)}
                    className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-200 transition hover:bg-slate-800 hover:text-slate-50 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:ring-inset"
                  >
                    <LogoutIcon className="h-4 w-4 text-slate-400" aria-hidden="true" />
                    {item.label}
                  </button>
                ) : (
                  <NavLink
                    role="menuitem"
                    to={item.href}
                    onClick={() => handleItemClick(item)}
                    className={({ isActive }) =>
                      `flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm transition hover:bg-slate-800 hover:text-slate-50 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:ring-inset ${
                        isActive
                          ? 'bg-slate-800 text-sky-300'
                          : 'text-slate-200'
                      }`
                    }
                  >
                    <SettingsIcon className="h-4 w-4 text-slate-400" aria-hidden="true" />
                    {item.label}
                  </NavLink>
                )}
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}
