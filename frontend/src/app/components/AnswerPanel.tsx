'use client'

import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { AskResponse } from '../lib/api'

const MAX_PREVIEW_ROWS = 10

function cellText(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** Rows may arrive as arrays (aligned with columns) or as objects keyed by column. */
function normalizeRow(row: unknown, columns: string[]): string[] {
  if (Array.isArray(row)) return columns.map((_, i) => cellText(row[i]))
  if (row && typeof row === 'object') {
    const obj = row as Record<string, unknown>
    return columns.map(c => cellText(obj[c]))
  }
  return columns.map((_, i) => (i === 0 ? cellText(row) : ''))
}

function ResultPreview({ result }: { result: AskResponse['result'] }) {
  if (!result || !result.columns?.length || !result.rows?.length) return null
  const rows = result.rows.slice(0, MAX_PREVIEW_ROWS)

  return (
    <div className="mt-5">
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
        Result preview
      </h3>
      <div className="overflow-x-auto rounded-lg border border-gray-200">
        <table className="min-w-full divide-y divide-gray-200 text-sm" data-testid="result-table">
          <thead className="bg-gray-50">
            <tr>
              {result.columns.map(col => (
                <th
                  key={col}
                  className="whitespace-nowrap px-3 py-2 text-left font-semibold text-gray-600"
                >
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 bg-white">
            {rows.map((row, ri) => {
              const cells = normalizeRow(row, result.columns)
              return (
                <tr key={ri}>
                  {cells.map((cell, ci) => (
                    <td key={ci} className="whitespace-nowrap px-3 py-2 text-gray-700">
                      {cell}
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {result.rows.length > MAX_PREVIEW_ROWS && (
        <p className="mt-2 text-xs text-gray-400">
          Showing first {MAX_PREVIEW_ROWS} of {result.rows.length.toLocaleString()} rows.
        </p>
      )}
    </div>
  )
}

export function AnswerPanel({ response }: { response: AskResponse }) {
  const [showCode, setShowCode] = useState(false)
  const failed = response.status === 'failed'

  return (
    <div
      data-testid="answer-panel"
      className={[
        'rounded-xl border p-6 shadow-sm',
        failed ? 'border-amber-200 bg-amber-50/60' : 'border-gray-200 bg-white',
      ].join(' ')}
    >
      {failed && (
        <div className="mb-3 inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-700">
          Couldn&apos;t complete the analysis — here&apos;s what was tried
        </div>
      )}

      <div data-testid="answer-text" className="markdown-answer max-w-none">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>
          {response.answer || '_No answer was returned._'}
        </ReactMarkdown>
      </div>

      {!failed && <ResultPreview result={response.result} />}

      {response.sql && (
        <div className="mt-5 border-t border-gray-100 pt-4">
          <button
            type="button"
            data-testid="view-code-toggle"
            aria-expanded={showCode}
            onClick={() => setShowCode(v => !v)}
            className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-600 hover:text-gray-900"
          >
            <svg
              className={['h-4 w-4 transition-transform', showCode ? 'rotate-90' : ''].join(' ')}
              viewBox="0 0 20 20"
              fill="currentColor"
              aria-hidden="true"
            >
              <path
                fillRule="evenodd"
                d="M7.21 14.77a.75.75 0 0 1 .02-1.06L11.168 10 7.23 6.29a.75.75 0 1 1 1.04-1.08l4.5 4.25a.75.75 0 0 1 0 1.08l-4.5 4.25a.75.75 0 0 1-1.06-.02Z"
                clipRule="evenodd"
              />
            </svg>
            View analysis code
          </button>
          {showCode && (
            <pre
              data-testid="sql-code"
              className="mt-3 overflow-x-auto rounded-lg bg-gray-900 p-4 text-xs leading-relaxed text-gray-100"
            >
              <code>{response.sql}</code>
            </pre>
          )}
        </div>
      )}
    </div>
  )
}
