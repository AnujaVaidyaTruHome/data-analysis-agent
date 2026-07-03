'use client'

// PII masking review for a dataset. Shows detected PII columns (GET
// /datasets/{id}/pii), makes clear they are masked before anything reaches the
// LLM, and lets the user override (mask / unmask) any column (PUT
// /datasets/{id}/pii). Non-PII columns are not listed here.

import { useCallback, useEffect, useState } from 'react'
import { getPii, updatePii, type PiiColumn } from '../lib/api'

export function PiiPanel({ datasetId }: { datasetId: string }) {
  const [columns, setColumns] = useState<PiiColumn[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const report = await getPii(datasetId)
      setColumns(report.columns)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load PII report.')
    } finally {
      setLoading(false)
    }
  }, [datasetId])

  useEffect(() => {
    void load()
  }, [load])

  async function toggle(col: PiiColumn) {
    const next = !col.masked
    setSaving(col.name)
    setError(null)
    try {
      const report = await updatePii(datasetId, { [col.name]: next })
      setColumns(report.columns)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update masking.')
    } finally {
      setSaving(null)
    }
  }

  const maskedCount = columns?.filter(c => c.masked).length ?? 0

  return (
    <section
      data-testid="pii-panel"
      aria-label="PII masking"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-400">
          Privacy · PII masking
        </h3>
        {columns && columns.length > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
            {maskedCount} masked before prompts
          </span>
        )}
      </div>

      {loading && <p className="text-sm text-gray-400">Scanning columns for PII…</p>}

      {error && (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      )}

      {!loading && !error && columns && columns.length === 0 && (
        <p data-testid="pii-empty" className="text-sm text-gray-400">
          No PII detected — sample values are sent as-is. Only column stats and small samples ever
          leave your machine.
        </p>
      )}

      {!loading && columns && columns.length > 0 && (
        <>
          <p className="mb-2 text-xs text-gray-500">
            Sample values for these columns are redacted before any prompt is built. Override if a
            column is safe to share.
          </p>
          <ul className="space-y-2" data-testid="pii-list">
            {columns.map(col => (
              <li
                key={col.name}
                data-testid="pii-item"
                className="flex items-center justify-between gap-3 rounded-lg border border-gray-100 bg-gray-50/60 px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-gray-800">{col.name}</span>
                    {col.pii_type && (
                      <span className="rounded bg-gray-200 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-gray-600">
                        {col.pii_type}
                      </span>
                    )}
                  </div>
                  {col.masked ? (
                    <span
                      data-testid="pii-masked-sample"
                      className="text-[11px] text-gray-400"
                      title="Redacted sample"
                    >
                      {col.sample || 'j***@***.com'} · masked
                    </span>
                  ) : (
                    <span className="text-[11px] text-amber-600">visible to the LLM</span>
                  )}
                </div>
                <button
                  type="button"
                  data-testid="pii-toggle"
                  onClick={() => toggle(col)}
                  disabled={saving === col.name}
                  aria-pressed={col.masked}
                  className={[
                    'inline-flex items-center rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-inset transition-colors disabled:opacity-50',
                    col.masked
                      ? 'bg-emerald-50 text-emerald-700 ring-emerald-200 hover:bg-emerald-100'
                      : 'bg-amber-50 text-amber-700 ring-amber-200 hover:bg-amber-100',
                  ].join(' ')}
                >
                  {saving === col.name ? 'Saving…' : col.masked ? 'Masked' : 'Unmasked'}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
