import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import MonitorForm, { MONITOR_DEFAULTS } from './MonitorForm'

const initialValues = {
  name: '',
  url: '',
  interval: '60',
  method: MONITOR_DEFAULTS.method,
  timeout_seconds: '10',
  expected_status_code: '',
  request_headers: '{}',
  request_body: '',
  clear_request_body: false,
  failure_threshold: '3',
  recovery_threshold: '2',
}

const editInitialValues = {
  ...initialValues,
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Primary API',
  url: 'https://api.example.com/health',
  method: 'POST',
  timeout_seconds: '7',
  expected_status_code: '204',
  request_headers: '{"X-Environment":"production"}',
  has_request_body: true,
  status: 'active',
}

const baseEditPayload = {
  name: 'Primary API',
  url: 'https://api.example.com/health',
  interval: 60,
  failure_threshold: 3,
  recovery_threshold: 2,
}

function renderForm(overrides = {}) {
  const {
    initialValues: values = initialValues,
    mode = 'create',
    onSubmit = vi.fn(),
    ...props
  } = overrides
  const view = render(
    <MonitorForm
      title="Create monitor"
      description="Add a name, URL, and check interval."
      submitLabel="Create monitor"
      mode={mode}
      initialValues={values}
      onSubmit={onSubmit}
      onCancel={vi.fn()}
      {...props}
    />,
  )
  return { ...view, onSubmit }
}

function renderEditForm(overrides = {}) {
  const { initialValues: values = editInitialValues, ...props } = overrides
  return renderForm({
    mode: 'edit',
    title: 'Edit monitor',
    description: 'Update the fields stored for this monitor.',
    submitLabel: 'Save changes',
    initialValues: values,
    ...props,
  })
}

describe('monitor form responsive layout', () => {
  it('constrains the dialog to the viewport and keeps actions sticky', () => {
    renderForm()

    const dialog = screen.getByRole('dialog')
    expect(dialog.className).toContain('max-h-[calc(100vh-1.5rem)]')
    expect(dialog.className).toContain(
      'supports-[height:100dvh]:max-h-[calc(100dvh-1.5rem)]',
    )
    expect(dialog.className).toContain('overflow-y-auto')
    expect(dialog.className).toContain('overscroll-contain')
    expect(dialog.className).toContain('max-w-[calc(100vw-1.5rem)]')

    const actions = screen.getByTestId('monitor-form-actions')
    expect(actions.className).toContain('sticky')
    expect(actions.className).toContain('bottom-0')
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create monitor' })).toBeInTheDocument()
  })

  it('stacks two-column fields and keeps inputs from overflowing', () => {
    renderForm()

    const methodField = screen.getByLabelText('HTTP method').closest('div')
    expect(methodField.className).toContain('min-w-0')

    const grid = methodField.parentElement
    expect(grid.className).toContain('grid-cols-1')
    expect(grid.className).toContain('sm:grid-cols-2')

    expect(screen.getByLabelText('URL').className).toContain('max-w-full')
    expect(screen.getByLabelText('Custom request headers (JSON)').className).toContain(
      'max-w-full',
    )
  })
})

describe('monitor form mode handling', () => {
  it('uses the explicit create mode even when initial values contain an id', () => {
    renderForm({ initialValues: { ...initialValues, id: 'existing-id' } })

    expect(screen.getByRole('heading', { name: 'Create monitor' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Monitor state')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Clear saved request body')).not.toBeInTheDocument()
  })

  it('renders edit-only controls in edit mode', () => {
    renderEditForm()

    expect(screen.getByLabelText('Monitor state')).toHaveValue('active')
    expect(screen.getByLabelText('Clear saved request body')).toBeInTheDocument()
    expect(
      screen.getByText(
        'A request body is already saved. Leave empty to keep it, or clear it below.',
      ),
    ).toBeInTheDocument()
  })

  it('preserves existing create payload behavior', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderForm({
      initialValues: {
        ...initialValues,
        name: 'Primary API',
        url: 'https://api.example.com/health',
        method: 'POST',
        timeout_seconds: '15',
        expected_status_code: '204',
        request_headers: '{"X-Environment":"production"}',
        request_body: '{"probe":true}',
      },
    })

    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(onSubmit).toHaveBeenCalledWith({
      name: 'Primary API',
      url: 'https://api.example.com/health',
      interval: 60,
      failure_threshold: 3,
      recovery_threshold: 2,
      method: 'POST',
      timeout_seconds: 15,
      expected_status_code: 204,
      request_headers: { 'X-Environment': 'production' },
      request_body: '{"probe":true}',
    })
  })
})

describe('monitor form edit payloads', () => {
  it('omits unmodified advanced fields from the update payload', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(onSubmit).toHaveBeenCalledWith(baseEditPayload)
  })

  it('submits a changed monitor status', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    await user.selectOptions(screen.getByLabelText('Monitor state'), 'paused')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(onSubmit).toHaveBeenCalledWith({ ...baseEditPayload, status: 'paused' })
  })

  it('submits null when expected status is cleared', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    await user.clear(screen.getByLabelText('Expected status code (optional)'))
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(onSubmit).toHaveBeenCalledWith({
      ...baseEditPayload,
      expected_status_code: null,
    })
  })

  it('submits an empty object when headers are cleared', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    fireEvent.change(screen.getByLabelText('Custom request headers (JSON)'), {
      target: { value: '' },
    })
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(onSubmit).toHaveBeenCalledWith({
      ...baseEditPayload,
      request_headers: {},
    })
  })

  it('submits null when the saved request body is cleared', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    await user.click(screen.getByLabelText('Clear saved request body'))
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(onSubmit).toHaveBeenCalledWith({
      ...baseEditPayload,
      request_body: null,
    })
  })
})

describe('monitor form header validation', () => {
  it('reports malformed JSON on create instead of throwing', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderForm({
      initialValues: {
        ...initialValues,
        name: 'Primary API',
        url: 'https://api.example.com/health',
        request_headers: '{"X-Environment":',
      },
    })

    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(
      screen.getByText('Request headers must be valid JSON.'),
    ).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
    expect(
      screen.getByRole('button', { name: 'Create monitor' }),
    ).not.toBeDisabled()
  })

  it('reports malformed JSON on edit instead of throwing', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    fireEvent.change(screen.getByLabelText('Custom request headers (JSON)'), {
      target: { value: '["not-an-object"]' },
    })
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(
      screen.getByText('Request headers must be a JSON object.'),
    ).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('reports truncated JSON on edit without getting stuck submitting', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderEditForm()

    fireEvent.change(screen.getByLabelText('Custom request headers (JSON)'), {
      target: { value: '{"X-Environment":' },
    })
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(
      screen.getByText('Request headers must be valid JSON.'),
    ).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
    expect(
      screen.getByRole('button', { name: 'Save changes' }),
    ).not.toBeDisabled()
  })

  it('rejects header objects with non-string values on create', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderForm({
      initialValues: {
        ...initialValues,
        name: 'Primary API',
        url: 'https://api.example.com/health',
        request_headers: '{"X-Environment":42}',
      },
    })

    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(
      screen.getByText("Request header 'X-Environment' must have a string value."),
    ).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('omits request_headers for empty header input on create', async () => {
    const user = userEvent.setup()
    const { onSubmit } = renderForm({
      initialValues: {
        ...initialValues,
        name: 'Primary API',
        url: 'https://api.example.com/health',
        request_headers: '',
      },
    })

    await user.click(screen.getByRole('button', { name: 'Create monitor' }))

    expect(onSubmit).toHaveBeenCalledWith({
      name: 'Primary API',
      url: 'https://api.example.com/health',
      interval: 60,
      failure_threshold: 3,
      recovery_threshold: 2,
    })
  })
})
