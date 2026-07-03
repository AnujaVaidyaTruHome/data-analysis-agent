'use client'

// Slide-over drawer listing every dataset (uploads AND derived) via GET
// /library. Each item can be attached to the current session (POST
// /library/{id}/attach) or deleted (DELETE /datasets/{id}).

import { useState } from 'react'
import type { LibraryItem } from '../lib/api'
import { formatNumber } from '../lib/format'

export function LibraryDrawer({
  open,
  onClose,
  items,
  loading,
  error,
  hasSession,
  onAttach,
  onDelete,
}: {
  open: boolean
  onClose: () => void
  items: LibraryItem[]
  loading: boolean
  error: string | null
  hasSession: boolean
  onAttach: (item: LibraryItem) => Promise<void>
  onDelete: (item: LibraryItem) => Promise<void>
}) {
  const [busy, setBusy] = useState<string | null>(null)

  async function withBusy(id: string, fn: () => Promise<void>) {
    setBusy(id)
    try {
      await fn()
    } finally {
      setBusy(null)
    }
  }

  return (
    <div
      className={['fixed inset-0 z-40', open ? '' : 'pointer-events-none'].join(' ')}
      aria-hidden={!open}
    >
      {/* Scrim */}
      <div
        onClick={onClose}
        className={[
          'absolute inset-0 bg-gray-900/30 transition-opacity',
          open ? 'opacity-100' : 'opacity-0',
        ].join(' ')}
      />

      {/* Panel */}
      <aside
        data-testid="library-drawer"
        role="dialog"
        aria-label="Dataset library"
        aria-modal={open}
        className={[
          'absolute right-0 top-0 flex h-full w-full max-w-md flex-col bg-white shadow-xl transition-transform',
          open ? 'translate-x-0' : 'translate-x-full',
        ].join(' ')}
      >
        <header className="flex items-center justify-between border-b border-gray-200 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-gray-900">Dataset library</h2>
            <p className="text-xs text-gray-500">Reuse uploads and derived tables across sessions.</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close library"
            className="rounded-md p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-600"
          >
            <svg className="h-5 w-5" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
              <path d="M6.28 5.22a.75.75 0 0 0-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 1 0 1.06 1.06L10 11.06l3.72 3.72a.75.75 0 1 0 1.06-1.06L11.06 10l3.72-3.72a.75.75 0 0 0-1.06-1.06L10 8.94 6.28 5.22Z" />
            </svg>
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {loading && <p className="text-sm text-gray-400">Loading library…</p>}

          {error && (
            <p role="alert" className="text-sm text-red-600">
              {error}
            </p>
          )}

          {!loading && !error && items.length === 0 && (
            <div
              data-testid="library-empty"
              className="rounded-lg border border-dashed border-gray-200 p-8 text-center"
            >
              <p className="text-sm font-medium text-gray-500">Your library is empty.</p>
              <p className="mt-1 text-xs text-gray-400">
                Upload a file or derive a table and it will appear here.
              </p>
            </div>
          )}

          {!loading && items.length > 0 && (
            <ul className="space-y-3" data-testid="library-list">
              {items.map(item => (
                <li
                  key={item.dataset_id}
                  data-testid="library-item"
                  className="rounded-lg border border-gray-200 p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-gray-900">
                          {item.name}
                        </span>
                        <SourceBadge source={item.source_type} />
                      </div>
                      <p className="mt-0.5 text-[11px] text-gray-400">
                        {item.row_count != null && `${formatNumber(item.row_count)} rows`}
                        {item.column_count != null && ` · ${item.column_count} cols`}
                        {item.parent_dataset_id && ' · derived'}
                        {item.sheet_name && ` · sheet: ${item.sheet_name}`}
                      </p>
                    </div>
                  </div>

                  <div className="mt-2 flex items-center gap-2">
                    <button
                      type="button"
                      data-testid="library-attach"
                      disabled={busy === item.dataset_id || !hasSession}
                      onClick={() => withBusy(item.dataset_id, () => onAttach(item))}
                      title={hasSession ? 'Attach to the current session' : 'Start a session first'}
                      className="inline-flex items-center rounded-md bg-blue-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                    >
                      {busy === item.dataset_id ? 'Working…' : 'Attach'}
                    </button>
                    <button
                      type="button"
                      data-testid="library-delete"
                      disabled={busy === item.dataset_id}
                      onClick={() => withBusy(item.dataset_id, () => onDelete(item))}
                      className="inline-flex items-center rounded-md px-2.5 py-1 text-xs font-medium text-red-600 ring-1 ring-inset ring-red-200 hover:bg-red-50 disabled:opacity-50"
                    >
                      Delete
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </aside>
    </div>
  )
}

function SourceBadge({ source }: { source?: string | null }) {
  const derived = source === 'derived'
  return (
    <span
      className={[
        'inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide ring-1 ring-inset',
        derived
          ? 'bg-purple-50 text-purple-700 ring-purple-200'
          : 'bg-gray-100 text-gray-600 ring-gray-200',
      ].join(' ')}
    >
      {derived ? 'derived' : 'upload'}
    </span>
  )
}
