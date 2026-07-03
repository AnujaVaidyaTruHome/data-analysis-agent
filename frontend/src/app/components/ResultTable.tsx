'use client'

// Rich, sortable result table. Rows arrive as arrays of cells aligned with
// `columns` (or objects keyed by column, defensively). Clicking a header cycles
// asc → desc. Numbers are formatted cleanly with the honest raw value on hover.

import { useMemo, useState } from 'react'
import type { AskResult } from '../lib/api'
import { formatCell, rawTitle, toNumber } from '../lib/format'

const MAX_ROWS = 200

type SortDir = 'asc' | 'desc'

function normalizeRow(row: unknown, columns: string[]): unknown[] {
  if (Array.isArray(row)) return columns.map((_, i) => row[i])
  if (row && typeof row === 'object') {
    const obj = row as Record<string, unknown>
    return columns.map(c => obj[c])
  }
  return columns.map((_, i) => (i === 0 ? row : null))
}

function compare(a: unknown, b: unknown): number {
  const na = toNumber(a)
  const nb = toNumber(b)
  if (na !== null && nb !== null) return na - nb
  const sa = a === null || a === undefined ? '' : String(a)
  const sb = b === null || b === undefined ? '' : String(b)
  return sa.localeCompare(sb, 'en-US', { numeric: true })
}

export function ResultTable({ result }: { result?: AskResult | null }) {
  const [sortCol, setSortCol] = useState<number | null>(null)
  const [sortDir, setSortDir] = useState<SortDir>('asc')

  const columns = result?.columns ?? []
  const rawRows = useMemo(
    () => (result?.rows ?? []).map(r => normalizeRow(r, columns)),
    [result, columns],
  )

  const sortedRows = useMemo(() => {
    if (sortCol === null) return rawRows
    const copy = [...rawRows]
    copy.sort((ra, rb) => {
      const c = compare(ra[sortCol], rb[sortCol])
      return sortDir === 'asc' ? c : -c
    })
    return copy
  }, [rawRows, sortCol, sortDir])

  if (!result || !columns.length || !rawRows.length) return null

  function onSort(index: number) {
    if (sortCol === index) {
      setSortDir(d => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortCol(index)
      setSortDir('asc')
    }
  }

  const visible = sortedRows.slice(0, MAX_ROWS)

  return (
    <div className="mt-5" data-testid="result-table-wrap">
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">Result</h3>
      <div className="overflow-x-auto rounded-lg border border-gray-200">
        <table className="min-w-full divide-y divide-gray-200 text-sm" data-testid="result-table">
          <thead className="bg-gray-50">
            <tr>
              {columns.map((col, ci) => {
                const active = sortCol === ci
                const ariaSort = active ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'
                return (
                  <th
                    key={col}
                    scope="col"
                    aria-sort={ariaSort}
                    data-testid="sortable-header"
                    className="whitespace-nowrap px-3 py-2 text-left font-semibold text-gray-600"
                  >
                    <button
                      type="button"
                      onClick={() => onSort(ci)}
                      className="inline-flex items-center gap-1 hover:text-gray-900 focus:outline-none focus:text-blue-600"
                    >
                      {col}
                      <span aria-hidden="true" className="text-gray-400">
                        {active ? (sortDir === 'asc' ? '▲' : '▼') : '↕'}
                      </span>
                    </button>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 bg-white">
            {visible.map((row, ri) => (
              <tr key={ri}>
                {row.map((cell, ci) => (
                  <td
                    key={ci}
                    title={rawTitle(cell)}
                    className="whitespace-nowrap px-3 py-2 text-gray-700"
                  >
                    {formatCell(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sortedRows.length > MAX_ROWS && (
        <p className="mt-2 text-xs text-gray-400">
          Showing first {MAX_ROWS.toLocaleString()} of {sortedRows.length.toLocaleString()} rows.
          Use “Download derived CSV” for the full result.
        </p>
      )}
    </div>
  )
}
