import { useCallback, useEffect, useMemo, useState } from 'react'

import { getApiErrorMessage, getApiFieldErrors } from '../api/axios'
import { listMonitors } from '../api/monitors'
import {
  createStatusPage,
  listStatusPages,
  publishStatusPage,
  unpublishStatusPage,
  updateStatusPage,
} from '../api/statusPages'
import FormField from '../components/common/FormField'
import Notice from '../components/common/Notice'
import PageHeader from '../components/common/PageHeader'
import { EmptyPanel, ErrorPanel, LoadingPanel } from '../components/common/PanelState'
import DashboardLayout from '../layouts/DashboardLayout'
import { formatTimestamp } from '../utils/formatters'
import { ACCOUNT_LIMITS } from '../utils/limits'

const EMPTY_DRAFT = {
  name: '',
  description: '',
  slug: '',
  monitor_ids: [],
  is_published: false,
}

const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/

function validateDraft(draft) {
  const errors = {}
  const name = draft.name.trim()
  const slug = draft.slug.trim()

  if (name.length < 3 || name.length > 120) {
    errors.name = 'Name must be between 3 and 120 characters.'
  }

  if (slug.length < 3 || slug.length > 63) {
    errors.slug = 'Slug must be between 3 and 63 characters.'
  } else if (!SLUG_PATTERN.test(slug)) {
    errors.slug = 'Slug must use lowercase letters, numbers, and single hyphens.'
  }

  if (draft.monitor_ids.length > ACCOUNT_LIMITS.monitorsPerStatusPage) {
    errors.monitor_ids = `A status page can include up to ${ACCOUNT_LIMITS.monitorsPerStatusPage} monitors.`
  }

  return errors
}

function selectedIdsFrom(page) {
  if (!Array.isArray(page?.selected_monitors)) return []
  return page.selected_monitors
    .map((item) => item?.monitor_id)
    .filter((id) => typeof id === 'string' && id.length > 0)
}

function draftFromPage(page) {
  return {
    name: page.name || '',
    description: page.description || '',
    slug: page.slug || '',
    monitor_ids: selectedIdsFrom(page),
    is_published: Boolean(page.is_published),
  }
}

function publicUrlFor(page) {
  return `${window.location.origin}${page.public_path || `/status/${page.slug}`}`
}

export default function StatusPages() {
  const [pages, setPages] = useState([])
  const [monitors, setMonitors] = useState([])
  const [draft, setDraft] = useState(EMPTY_DRAFT)
  const [editingPageId, setEditingPageId] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [saving, setSaving] = useState(false)
  const [busyAction, setBusyAction] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [notice, setNotice] = useState(null)
  const [showPreview, setShowPreview] = useState(false)

  const load = useCallback(async () => {
    setIsLoading(true)
    setLoadError('')

    try {
      const [pagesResponse, monitorsResponse] = await Promise.all([
        listStatusPages({ limit: 100, offset: 0 }),
        listMonitors({ limit: 100 }),
      ])

      const pageItems = Array.isArray(pagesResponse.data?.items)
        ? pagesResponse.data.items
        : []
      const monitorItems = Array.isArray(monitorsResponse.data?.items)
        ? monitorsResponse.data.items
        : []

      setPages(pageItems)
      setMonitors(
        monitorItems
          .filter((monitor) => monitor && typeof monitor.id === 'string' && typeof monitor.name === 'string')
          .map((monitor) => ({ id: monitor.id, name: monitor.name })),
      )
    } catch (error) {
      setLoadError(getApiErrorMessage(error, 'Unable to load status pages.'))
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const editingPage = useMemo(
    () => pages.find((page) => page.id === editingPageId) || null,
    [pages, editingPageId],
  )

  const selectedMonitorNames = useMemo(() => {
    const names = new Map(monitors.map((monitor) => [monitor.id, monitor.name]))
    return draft.monitor_ids.map((id) => names.get(id)).filter(Boolean)
  }, [draft.monitor_ids, monitors])

  const previewPath = editingPage?.public_path
    || (draft.slug.trim() ? `/status/${draft.slug.trim()}` : '')

  function changeField(field, value) {
    setDraft((current) => ({ ...current, [field]: value }))
    setFieldErrors((current) => {
      if (!current[field]) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }

  function toggleMonitor(monitorId) {
    setDraft((current) => {
      const selected = current.monitor_ids.includes(monitorId)
      if (!selected && current.monitor_ids.length >= ACCOUNT_LIMITS.monitorsPerStatusPage) {
        return current
      }

      return {
        ...current,
        monitor_ids: selected
          ? current.monitor_ids.filter((id) => id !== monitorId)
          : [...current.monitor_ids, monitorId],
      }
    })
  }

  function startCreate() {
    setEditingPageId(null)
    setDraft(EMPTY_DRAFT)
    setFieldErrors({})
    setNotice(null)
    setShowPreview(false)
  }

  function startEdit(page) {
    setEditingPageId(page.id)
    setDraft(draftFromPage(page))
    setFieldErrors({})
    setNotice(null)
    setShowPreview(false)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (saving) return

    const errors = validateDraft(draft)
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors)
      setNotice({ tone: 'error', message: 'Fix the highlighted fields before saving.' })
      return
    }

    const values = {
      name: draft.name.trim(),
      description: draft.description.trim(),
      slug: draft.slug.trim(),
      is_published: draft.is_published,
      monitor_ids: draft.monitor_ids,
    }

    const wasEditing = Boolean(editingPageId)
    setSaving(true)
    setFieldErrors({})
    setNotice(null)

    try {
      if (wasEditing) await updateStatusPage(editingPageId, values)
      else await createStatusPage(values)

      setNotice({
        tone: 'success',
        message: wasEditing ? 'Status page updated.' : 'Status page created.',
      })

      if (!wasEditing) {
        setEditingPageId(null)
        setDraft(EMPTY_DRAFT)
        setShowPreview(false)
      }

      await load()
    } catch (error) {
      setFieldErrors(getApiFieldErrors(error))
      setNotice({
        tone: 'error',
        message: getApiErrorMessage(error, 'Unable to save the status page.'),
      })
    } finally {
      setSaving(false)
    }
  }

  async function handlePublication(page, shouldPublish) {
    const action = shouldPublish ? 'publish' : 'unpublish'
    const actionId = `${action}:${page.id}`
    setBusyAction(actionId)
    setNotice(null)

    try {
      if (shouldPublish) await publishStatusPage(page.id)
      else await unpublishStatusPage(page.id)

      setNotice({
        tone: 'success',
        message: shouldPublish ? 'Status page published.' : 'Status page unpublished.',
      })
      await load()
    } catch (error) {
      setNotice({
        tone: 'error',
        message: getApiErrorMessage(error, `Unable to ${action} the status page.`),
      })
    } finally {
      setBusyAction('')
    }
  }

  async function handleCopy(page) {
    setNotice(null)

    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== 'function') {
        setNotice({
          tone: 'error',
          message: 'Clipboard is not available in this browser.',
        })
        return
      }

      await navigator.clipboard.writeText(publicUrlFor(page))
      setNotice({ tone: 'success', message: 'Public URL copied.' })
    } catch {
      setNotice({ tone: 'error', message: 'Could not copy the public URL.' })
    }
  }

  return (
    <DashboardLayout>
      <div className="space-y-8">
        <PageHeader
          eyebrow="Public reliability"
          title="Status pages"
          description="Create and manage public status pages for the monitors you own."
        />

        <p className="text-sm text-slate-400">
          Status pages: {pages.length} of {ACCOUNT_LIMITS.statusPages} used. Each page can
          include up to {ACCOUNT_LIMITS.monitorsPerStatusPage} monitors.
        </p>

        {notice ? <Notice tone={notice.tone}>{notice.message}</Notice> : null}

        {isLoading ? <LoadingPanel>Loading status pages...</LoadingPanel> : null}
        {!isLoading && loadError ? (
          <ErrorPanel onRetry={load}>{loadError}</ErrorPanel>
        ) : null}

        {!isLoading && !loadError ? (
          <div className="grid gap-6 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
            <section className="ui-card p-6" aria-labelledby="status-page-form-heading">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="ui-eyebrow">{editingPageId ? 'Edit' : 'New'}</p>
                  <h2 id="status-page-form-heading" className="mt-2 text-lg font-semibold text-slate-100">
                    {editingPageId ? 'Edit status page' : 'Create status page'}
                  </h2>
                </div>
                {editingPageId ? (
                  <button
                    type="button"
                    onClick={startCreate}
                    disabled={saving}
                    className="btn-secondary disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    New status page
                  </button>
                ) : null}
              </div>

              <form onSubmit={handleSubmit} className="mt-6 space-y-5">
                <FormField
                  id="status-page-name"
                  label="Name"
                  value={draft.name}
                  onChange={(event) => changeField('name', event.target.value)}
                  error={fieldErrors.name}
                  disabled={saving}
                  placeholder="Public API status"
                />

                <div className="min-w-0">
                  <label htmlFor="status-page-description" className="block text-sm font-medium text-slate-200">
                    Description
                  </label>
                  <textarea
                    id="status-page-description"
                    name="status-page-description"
                    rows={3}
                    value={draft.description}
                    onChange={(event) => changeField('description', event.target.value)}
                    disabled={saving}
                    placeholder="A short description shown to visitors"
                    aria-invalid={Boolean(fieldErrors.description)}
                    aria-describedby={fieldErrors.description ? 'status-page-description-error' : undefined}
                    className="input mt-2 resize-y"
                  />
                  {fieldErrors.description ? (
                    <p id="status-page-description-error" role="alert" className="mt-1.5 text-sm text-rose-400">
                      {fieldErrors.description}
                    </p>
                  ) : null}
                </div>

                <FormField
                  id="status-page-slug"
                  label="Slug"
                  value={draft.slug}
                  onChange={(event) => changeField('slug', event.target.value)}
                  error={fieldErrors.slug}
                  disabled={saving}
                  placeholder="public-api-status"
                  description="Use 3 to 63 lowercase letters, numbers, and single hyphens."
                />

                <fieldset disabled={saving}>
                  <legend className="text-sm font-medium text-slate-200">Monitors</legend>
                  <p className="ui-muted mt-1">
                    Choose the monitors visitors can see on this page. Up to{' '}
                    {ACCOUNT_LIMITS.monitorsPerStatusPage} monitors per page.
                  </p>
                  {monitors.length === 0 ? (
                    <p className="mt-3 text-sm text-slate-400">No monitors are available to select.</p>
                  ) : (
                    <div className="mt-3 grid max-h-56 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
                      {monitors.map((monitor) => (
                        <label
                          key={monitor.id}
                          className="flex min-w-0 items-center gap-3 rounded-lg border border-slate-800 px-3 py-2.5 text-sm text-slate-200"
                        >
                          <input
                            type="checkbox"
                            checked={draft.monitor_ids.includes(monitor.id)}
                            onChange={() => toggleMonitor(monitor.id)}
                            disabled={
                              saving ||
                              (!draft.monitor_ids.includes(monitor.id) &&
                                draft.monitor_ids.length >=
                                  ACCOUNT_LIMITS.monitorsPerStatusPage)
                            }
                            className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-sky-500 focus-visible:ring-2 focus-visible:ring-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
                          />
                          <span className="min-w-0 break-words">{monitor.name}</span>
                        </label>
                      ))}
                    </div>
                  )}
                  {fieldErrors.monitor_ids ? (
                    <p role="alert" className="mt-2 text-sm text-rose-400">
                      {fieldErrors.monitor_ids}
                    </p>
                  ) : null}
                </fieldset>

                <label className="flex items-start gap-3 rounded-lg border border-slate-800 p-4">
                  <input
                    type="checkbox"
                    aria-label="Publish this status page"
                    checked={draft.is_published}
                    onChange={(event) => changeField('is_published', event.target.checked)}
                    disabled={saving}
                    className="mt-1 h-4 w-4 rounded border-slate-600 bg-slate-900 text-sky-500 focus-visible:ring-2 focus-visible:ring-sky-500"
                  />
                  <span>
                    <span className="block text-sm font-medium text-slate-100">Publish this status page</span>
                    <span className="mt-1 block text-xs text-slate-400">
                      Published pages are available at their public path. You can change this later.
                    </span>
                  </span>
                </label>

                <div className="flex flex-wrap gap-3">
                  <button type="submit" disabled={saving} className="btn-primary disabled:cursor-not-allowed disabled:opacity-60">
                    {saving
                      ? 'Saving...'
                      : editingPageId
                        ? 'Save changes'
                        : 'Create status page'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowPreview((current) => !current)}
                    className="btn-secondary"
                  >
                    {showPreview ? 'Hide preview' : 'Preview'}
                  </button>
                </div>
              </form>

              {showPreview ? (
                <section className="ui-card mt-6 border-dashed p-5" aria-labelledby="status-page-preview-heading">
                  <p className="ui-eyebrow">Local preview</p>
                  <h3 id="status-page-preview-heading" className="mt-2 text-lg font-semibold text-slate-100">
                    {draft.name.trim() || 'Untitled status page'}
                  </h3>
                  <p className="ui-muted mt-2">
                    {draft.description.trim() || 'No description yet.'}
                  </p>
                  <div className="mt-4 grid gap-2 text-xs">
                    <p className="text-slate-400">
                      <span className="font-medium text-slate-300">State: </span>
                      {draft.is_published ? 'Published' : 'Draft'}
                    </p>
                    <p className="break-all text-slate-400">
                      <span className="font-medium text-slate-300">Public path: </span>
                      {previewPath || 'Set a slug to see the public path.'}
                    </p>
                  </div>
                  <div className="mt-4 border-t border-slate-800 pt-4">
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Selected monitors
                    </p>
                    {selectedMonitorNames.length === 0 ? (
                      <p className="ui-muted mt-2">No monitors selected.</p>
                    ) : (
                      <ul className="mt-2 flex flex-wrap gap-2">
                        {selectedMonitorNames.map((name) => (
                          <li key={name} className="rounded-lg border border-slate-800 px-2.5 py-1 text-sm text-slate-200">
                            {name}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </section>
              ) : null}
            </section>

            <section aria-labelledby="status-page-list-heading">
              <div className="mb-4">
                <h2 id="status-page-list-heading" className="text-lg font-semibold text-slate-100">
                  Your status pages
                </h2>
                <p className="ui-muted mt-1">Manage publication and public links for each page.</p>
              </div>

              {pages.length === 0 ? (
                <EmptyPanel title="No status pages yet">
                  Create a status page to share monitor health without signing in.
                </EmptyPanel>
              ) : (
                <ul className="space-y-4">
                  {pages.map((page) => {
                    const pageBusy = busyAction.endsWith(`:${page.id}`)

                    return (
                      <li key={page.id} className="ui-card p-5">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <h3 className="break-words text-base font-semibold text-slate-100">
                              {page.name}
                            </h3>
                            <p className="mt-1 break-words text-sm text-slate-400">
                              {page.description || 'No description'}
                            </p>
                          </div>
                          <span
                            className={`rounded-full border px-2.5 py-1 text-xs font-medium ${
                              page.is_published
                                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                                : 'border-slate-600 bg-slate-800 text-slate-300'
                            }`}
                          >
                            {page.is_published ? 'Published' : 'Draft'}
                          </span>
                        </div>

                        <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
                          <div>
                            <dt className="text-slate-500">Slug</dt>
                            <dd className="mt-1 text-slate-300">{page.slug || '—'}</dd>
                          </div>
                          <div>
                            <dt className="text-slate-500">Updated</dt>
                            <dd className="mt-1 text-slate-300">{formatTimestamp(page.updated_at)}</dd>
                          </div>
                        </dl>

                        {Array.isArray(page.selected_monitors) && page.selected_monitors.length > 0 ? (
                          <ul className="mt-4 flex flex-wrap gap-2">
                            {page.selected_monitors.map((monitor, index) => (
                              <li
                                key={`${monitor?.monitor_id || 'monitor'}-${index}`}
                                className="rounded-lg border border-slate-800 px-2.5 py-1 text-xs text-slate-300"
                              >
                                {monitor?.name || 'Unknown monitor'}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="mt-4 text-xs text-slate-500">No monitors selected.</p>
                        )}

                        <div className="mt-5 flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => startEdit(page)}
                            disabled={saving || Boolean(busyAction)}
                            className="btn-secondary disabled:cursor-not-allowed disabled:opacity-60"
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => handlePublication(page, !page.is_published)}
                            disabled={saving || Boolean(busyAction)}
                            className="btn-secondary disabled:cursor-not-allowed disabled:opacity-60"
                          >
                            {pageBusy && busyAction.startsWith('publish:')
                              ? 'Publishing...'
                              : pageBusy && busyAction.startsWith('unpublish:')
                                ? 'Unpublishing...'
                                : page.is_published
                                  ? 'Unpublish'
                                  : 'Publish'}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleCopy(page)}
                            className="btn-secondary"
                          >
                            Copy public URL
                          </button>
                        </div>
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>
          </div>
        ) : null}
      </div>
    </DashboardLayout>
  )
}
