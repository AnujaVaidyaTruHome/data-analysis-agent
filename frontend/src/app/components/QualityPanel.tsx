'use client'

// Data-quality flags for the current dataset. Fetched after upload and passed
// in by the page. Defensive: flags may be missing/empty → reassuring message.

import type { QualityReport } from '../lib/api'
import { formatNumber } from '../lib/format'

export function QualityPanel({
  report,
  loading,
}: {
  report?: QualityReport | null
  loading?: boolean
}) {
  const flags = Array.isArray(report?.flags) ? report!.flags : []

  return (
    <section
      data-testid="quality-panel"
      aria-label="Data-quality flags"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-gray-400">
        Data quality
      </h3>

      {loading ? (
        <p className="text-sm text-gray-400">Checking data quality…</p>
      ) : flags.length === 0 ? (
        <p data-testid="quality-clean" className="flex items-center gap-2 text-sm text-green-700">
          <span className="h-1.5 w-1.5 rounded-full bg-green-500" aria-hidden="true" />
          No data-quality issues detected.
        </p>
      ) : (
        <ul className="space-y-2">
          {flags.map((f, i) => (
            <li
              key={`${f.column}-${f.issue}-${i}`}
              data-testid="quality-flag"
              className="rounded-lg bg-amber-50 px-3 py-2 text-xs ring-1 ring-inset ring-amber-200"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-amber-800">{f.column}</span>
                <span className="rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-700">
                  {f.issue}
                  {f.count != null ? ` · ${formatNumber(f.count)}` : ''}
                </span>
              </div>
              {f.detail && <p className="mt-1 text-amber-700/80">{f.detail}</p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
