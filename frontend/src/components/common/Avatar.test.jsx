import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import Avatar from './Avatar'

function initialsElement(props) {
  render(<Avatar label="User profile" {...props} />)
  return screen.getByText(computeExpected(props.name, props.email))
}

function computeExpected(name, email) {
  if (name) {
    const parts = name.trim().split(/\s+/)
    if (parts.length >= 2) return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
    return parts[0]?.[0]?.toUpperCase() || '?'
  }
  if (email) {
    const local = email.split('@')[0]
    if (local.length >= 2) return `${local[0]}${local[local.length - 1]}`.toUpperCase()
    return local[0]?.toUpperCase() || '?'
  }
  return 'A'
}

describe('Avatar', () => {
  it('renders initials derived from a full name', () => {
    const text = initialsElement({ name: 'Ada Lovelace', email: 'ada@example.com' })
    expect(text.closest('[aria-label="User profile"]')).toBeInTheDocument()
  })

  it('renders a single-letter initial for a single-word name', () => {
    const text = initialsElement({ name: 'Madonna' })
    expect(text).toHaveTextContent('M')
  })

  it('generates initials from the email when no name is available', () => {
    const text = initialsElement({ email: 'ada.lovelace@example.com' })
    expect(text).toHaveTextContent('AE')
  })

  it('falls back to a neutral avatar when no name or email is available', () => {
    const text = initialsElement({})
    expect(text).toHaveTextContent('A')
  })

  it('renders the profile image when a picture URL is available', () => {
    render(
      <Avatar src="https://example.com/avatar.png" name="Ada" label="User profile" />,
    )
    const image = screen.getByAltText('')
    expect(image).toHaveAttribute('src', 'https://example.com/avatar.png')
    expect(image).toHaveAttribute('aria-hidden', 'true')
  })

  it('accepts a custom size class', () => {
    render(<Avatar name="Ada" label="User profile" size="h-10 w-10" />)
    expect(screen.getByText('A').closest('.h-10.w-10')).toBeInTheDocument()
  })
})
