'use client'

import type { Dataset } from '../lib/api'

export function DatasetCard({ dataset }: { dataset: Dataset }) {
  return (
    <div
      data-testid="dataset-card"
      className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-semibold text-gray-900" data-testid="dataset-name">
          {dataset.name}
        </h2>
        <span className="inline-flex items-center gap-1 rounded-full bg-green-50 px-2.5 py-0.5 text-xs font-medium text-green-700 ring-1 ring-inset ring-green-200">
          <span className="h-1.5 w-1.5 rounded-full bg-green-500" aria-hidden="true" />
          Loaded
        </span>
      </div>

      <div className="mt-3 flex gap-6 text-sm text-gray-600">
        <div>
          <span className="font-semibold text-gray-900" data-testid="row-count">
            {dataset.row_count.toLocaleString()}
          </span>{' '}
          rows
        </div>
        <div>
          <span className="font-semibold text-gray-900">{dataset.column_count}</span> columns
        </div>
      </div>

      {dataset.extra_sheets_present && (
        <p className="mt-3 rounded-md bg-sky-50 px-3 py-2 text-xs text-sky-700 ring-1 ring-inset ring-sky-200">
          This workbook has multiple sheets — each sheet is ingested as its own dataset in your
          library.
        </p>
      )}

      <div className="mt-4">
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
          Columns
        </h3>
        <ul className="flex flex-wrap gap-2" data-testid="column-list">
          {dataset.columns.map(col => (
            <li
              key={col.name}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gray-50 px-2.5 py-1 text-xs ring-1 ring-inset ring-gray-200"
              title={`${col.name}: ${col.type}`}
            >
              <span className="font-medium text-gray-800">{col.name}</span>
              <span className="text-gray-400">{col.type}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
