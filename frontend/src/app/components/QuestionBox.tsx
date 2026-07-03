'use client'

import { useState } from 'react'

export function QuestionBox({
  enabled,
  loading,
  onAsk,
}: {
  enabled: boolean
  loading: boolean
  onAsk: (question: string) => void
}) {
  const [question, setQuestion] = useState('')
  const disabled = !enabled || loading

  function submit(e: React.FormEvent) {
    e.preventDefault()
    const q = question.trim()
    if (!q || disabled) return
    onAsk(q)
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <label htmlFor="question" className="block text-sm font-medium text-gray-700">
        Ask a question about your data
      </label>
      <textarea
        id="question"
        data-testid="question-input"
        rows={3}
        value={question}
        onChange={e => setQuestion(e.target.value)}
        disabled={disabled}
        placeholder={enabled ? 'e.g. What is the total revenue?' : 'Upload a file to begin.'}
        className="w-full resize-y rounded-lg border border-gray-300 p-3 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:cursor-not-allowed disabled:bg-gray-50 disabled:text-gray-400"
        onKeyDown={e => {
          if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') submit(e)
        }}
      />
      <div className="flex items-center justify-between">
        <p className="text-xs text-gray-400">
          {enabled ? 'Press ⌘/Ctrl + Enter to ask' : 'Upload a file to begin.'}
        </p>
        <button
          type="submit"
          data-testid="ask-button"
          disabled={disabled || !question.trim()}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 disabled:opacity-50"
        >
          {loading && (
            <svg
              className="h-4 w-4 animate-spin text-white"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
            >
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
            </svg>
          )}
          {loading ? 'Analyzing…' : 'Ask'}
        </button>
      </div>
    </form>
  )
}
