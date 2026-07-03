'use client'

// Live progress checklist + elapsed-seconds timer, driven by the page's ask
// flow. The page owns the EventSource (so it can hand the final payload to the
// answer view and fall back to POST /ask on failure); this component just
// renders the streamed step labels and a running timer.

import { useEffect, useRef, useState } from 'react'

export interface ProgressState {
  active: boolean
  steps: string[]
  /** Set when the timer should stop (run finished). */
  startedAt: number | null
  finishedAt: number | null
}

function Elapsed({ startedAt, finishedAt }: { startedAt: number | null; finishedAt: number | null }) {
  const [now, setNow] = useState(() => Date.now())
  const raf = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    if (startedAt === null || finishedAt !== null) return
    raf.current = setInterval(() => setNow(Date.now()), 200)
    return () => {
      if (raf.current) clearInterval(raf.current)
    }
  }, [startedAt, finishedAt])

  if (startedAt === null) return null
  const end = finishedAt ?? now
  const secs = Math.max(0, (end - startedAt) / 1000)
  return (
    <span data-testid="progress-timer" className="tabular-nums text-gray-500">
      {secs.toFixed(1)}s
    </span>
  )
}

export function Progress({ state }: { state: ProgressState }) {
  if (!state.active && state.steps.length === 0) return null

  return (
    <section
      data-testid="progress-panel"
      aria-label="Analysis progress"
      aria-live="polite"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-400">Progress</h3>
        <Elapsed startedAt={state.startedAt} finishedAt={state.finishedAt} />
      </div>

      <ol data-testid="progress-list" className="space-y-1.5">
        {state.steps.map((step, i) => {
          const done = state.finishedAt !== null || i < state.steps.length - 1
          return (
            <li key={i} className="flex items-center gap-2 text-sm text-gray-700">
              {done ? (
                <svg
                  className="h-4 w-4 flex-none text-green-600"
                  viewBox="0 0 20 20"
                  fill="currentColor"
                  aria-hidden="true"
                >
                  <path
                    fillRule="evenodd"
                    d="M16.7 5.3a1 1 0 0 1 0 1.4l-7.5 7.5a1 1 0 0 1-1.4 0l-3.5-3.5a1 1 0 1 1 1.4-1.4l2.8 2.79 6.8-6.79a1 1 0 0 1 1.4 0Z"
                    clipRule="evenodd"
                  />
                </svg>
              ) : (
                <svg
                  className="h-4 w-4 flex-none animate-spin text-blue-600"
                  viewBox="0 0 24 24"
                  fill="none"
                  aria-hidden="true"
                >
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
                </svg>
              )}
              <span>{step}</span>
            </li>
          )
        })}
        {state.active && state.steps.length === 0 && (
          <li className="flex items-center gap-2 text-sm text-gray-500">
            <svg
              className="h-4 w-4 flex-none animate-spin text-blue-600"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
            >
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
            </svg>
            Starting analysis…
          </li>
        )}
      </ol>
    </section>
  )
}
