'use client'

// Shown when /ask pauses for clarification. Renders the agent's clarifying
// question and an input that resumes the paused run via POST /ask/clarify.

import { useState } from 'react'

export function ClarifyBanner({
  question,
  why,
  loading,
  onResume,
  onDismiss,
}: {
  question: string
  why?: string | null
  loading: boolean
  onResume: (answer: string) => void
  onDismiss: () => void
}) {
  const [answer, setAnswer] = useState('')

  function submit(e: React.FormEvent) {
    e.preventDefault()
    const a = answer.trim()
    if (!a || loading) return
    onResume(a)
  }

  return (
    <section
      data-testid="clarify-banner"
      role="region"
      aria-label="Clarification needed"
      className="rounded-xl border border-blue-200 bg-blue-50 p-5 shadow-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-blue-100 px-2.5 py-0.5 text-xs font-medium text-blue-700">
            One quick question
          </div>
          <p data-testid="clarify-question" className="mt-2 text-sm font-medium text-gray-900">
            {question}
          </p>
          {why && <p className="mt-1 text-xs text-blue-700/80">{why}</p>}
        </div>
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss clarification"
          className="rounded-md p-1 text-blue-400 hover:bg-blue-100 hover:text-blue-600"
        >
          <svg className="h-4 w-4" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
            <path d="M6.28 5.22a.75.75 0 0 0-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 1 0 1.06 1.06L10 11.06l3.72 3.72a.75.75 0 1 0 1.06-1.06L11.06 10l3.72-3.72a.75.75 0 0 0-1.06-1.06L10 8.94 6.28 5.22Z" />
          </svg>
        </button>
      </div>

      <form onSubmit={submit} className="mt-3 flex flex-col gap-2 sm:flex-row">
        <input
          type="text"
          data-testid="clarify-input"
          value={answer}
          onChange={e => setAnswer(e.target.value)}
          disabled={loading}
          placeholder="Type your answer…"
          className="flex-1 rounded-lg border border-blue-300 bg-white px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:bg-gray-50"
        />
        <button
          type="submit"
          data-testid="clarify-submit"
          disabled={loading || !answer.trim()}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-1 disabled:opacity-50"
        >
          {loading && (
            <svg className="h-4 w-4 animate-spin" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
            </svg>
          )}
          Continue
        </button>
      </form>
    </section>
  )
}
