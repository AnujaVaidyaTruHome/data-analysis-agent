'use client'

// Browsable run history (newest first). Clicking an entry fetches the full run
// detail and shows it inline (compact AnswerPanel with recorded SQL + result).

import { useState } from 'react'
import { getRun, type RunDetail, type RunSummary } from '../lib/api'
import { AnswerPanel } from './AnswerPanel'
import { formatTimestamp } from '../lib/format'

function StatusBadge({ status }: { status: string }) {
  const failed = status === 'failed'
  return (
    <span
      className={[
        'inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset',
        failed
          ? 'bg-amber-50 text-amber-700 ring-amber-200'
          : 'bg-green-50 text-green-700 ring-green-200',
      ].join(' ')}
    >
      {failed ? 'failed' : 'ok'}
    </span>
  )
}

export function RunHistory({ runs }: { runs: RunSummary[] }) {
  const [openId, setOpenId] = useState<string | null>(null)
  const [detail, setDetail] = useState<RunDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function toggle(id: string) {
    if (openId === id) {
      setOpenId(null)
      setDetail(null)
      return
    }
    setOpenId(id)
    setDetail(null)
    setError(null)
    setLoading(true)
    try {
      setDetail(await getRun(id))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load this run.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section
      data-testid="run-history"
      aria-label="Run history"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-gray-400">
        Run history
      </h3>

      {runs.length === 0 ? (
        <p className="text-sm text-gray-400">Your past questions will appear here.</p>
      ) : (
        <ul data-testid="run-history-list" className="space-y-2">
          {runs.map(run => {
            const isOpen = openId === run.run_id
            return (
              <li key={run.run_id} data-testid="run-history-item">
                <button
                  type="button"
                  onClick={() => toggle(run.run_id)}
                  aria-expanded={isOpen}
                  className="w-full rounded-lg border border-gray-200 px-3 py-2 text-left hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium text-gray-800">
                      {run.question || 'Untitled question'}
                    </span>
                    <StatusBadge status={run.status} />
                  </div>
                  {run.created_at && (
                    <span className="text-[11px] text-gray-400">
                      {formatTimestamp(run.created_at)}
                    </span>
                  )}
                </button>

                {isOpen && (
                  <div className="mt-2">
                    {loading && <p className="px-3 py-2 text-sm text-gray-400">Loading run…</p>}
                    {error && (
                      <p role="alert" className="px-3 py-2 text-sm text-red-600">
                        {error}
                      </p>
                    )}
                    {detail && <AnswerPanel response={detail} compact />}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
