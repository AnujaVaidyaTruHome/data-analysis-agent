'use client'

import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { AskResponse } from '../lib/api'
import { Chart } from './Chart'
import { ResultTable } from './ResultTable'
import { ExportButton } from './ExportButton'

export function AnswerPanel({
  response,
  compact = false,
}: {
  response: AskResponse
  compact?: boolean
}) {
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

      {!failed && (
        <>
          <Chart chartSpec={response.chart_spec} result={response.result} />
          <ResultTable result={response.result} />
        </>
      )}

      {(response.sql || (!failed && !compact && response.run_id)) && (
        <div className="mt-5 flex flex-wrap items-center gap-4 border-t border-gray-100 pt-4">
          {response.sql && (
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
          )}
          {!failed && !compact && response.run_id && <ExportButton runId={response.run_id} />}
        </div>
      )}

      {showCode && response.sql && (
        <pre
          data-testid="sql-code"
          className="mt-3 overflow-x-auto rounded-lg bg-gray-900 p-4 text-xs leading-relaxed text-gray-100"
        >
          <code>{response.sql}</code>
        </pre>
      )}
    </div>
  )
}
