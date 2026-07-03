'use client'

// One-click "Download derived CSV" for the current run. Links to the streaming
// export endpoint; the browser downloads the full result set as a file.

import { exportCsvUrl } from '../lib/api'

export function ExportButton({ runId }: { runId?: string | null }) {
  if (!runId) return null
  return (
    <a
      data-testid="export-button"
      href={exportCsvUrl(runId)}
      download={`run-${runId}.csv`}
      className="inline-flex items-center gap-1.5 rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 shadow-sm hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
    >
      <svg className="h-4 w-4" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
        <path d="M10 3a.75.75 0 0 1 .75.75v6.69l1.72-1.72a.75.75 0 1 1 1.06 1.06l-3 3a.75.75 0 0 1-1.06 0l-3-3a.75.75 0 1 1 1.06-1.06l1.72 1.72V3.75A.75.75 0 0 1 10 3Z" />
        <path d="M3.5 13.5a.75.75 0 0 1 .75.75v1.5c0 .138.112.25.25.25h11a.25.25 0 0 0 .25-.25v-1.5a.75.75 0 0 1 1.5 0v1.5A1.75 1.75 0 0 1 15.5 17.5h-11a1.75 1.75 0 0 1-1.75-1.75v-1.5a.75.75 0 0 1 .75-.75Z" />
      </svg>
      Download derived CSV
    </a>
  )
}
