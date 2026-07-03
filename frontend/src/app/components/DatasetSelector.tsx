'use client'

// Chooses which tables/datasets are in scope for the next question. Drives
// `dataset_ids[]` on /ask so a question can span multiple files, and a
// multi-sheet workbook shows its individual sheets as separately-selectable
// tables. Purely a scope picker — the data itself is fetched server-side.

import { useMemo } from 'react'
import type { LibraryItem } from '../lib/api'

interface Group {
  key: string
  workbook: boolean
  name: string
  items: LibraryItem[]
}

function groupItems(items: LibraryItem[]): Group[] {
  const workbooks = new Map<string, LibraryItem[]>()
  const singles: LibraryItem[] = []
  for (const it of items) {
    if (it.workbook_id) {
      const arr = workbooks.get(it.workbook_id) ?? []
      arr.push(it)
      workbooks.set(it.workbook_id, arr)
    } else {
      singles.push(it)
    }
  }
  const groups: Group[] = []
  for (const [key, wbItems] of workbooks) {
    if (wbItems.length > 1) {
      groups.push({ key, workbook: true, name: wbItems[0].name.replace(/\s*[-–—].*/, '') || 'Workbook', items: wbItems })
    } else {
      singles.push(...wbItems)
    }
  }
  for (const it of singles) {
    groups.push({ key: it.dataset_id, workbook: false, name: it.name, items: [it] })
  }
  return groups
}

export function DatasetSelector({
  items,
  selectedIds,
  onChange,
}: {
  items: LibraryItem[]
  selectedIds: string[]
  onChange: (ids: string[]) => void
}) {
  const groups = useMemo(() => groupItems(items), [items])
  const selected = new Set(selectedIds)

  function toggle(id: string) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    onChange([...next])
  }

  if (items.length === 0) return null

  return (
    <section
      data-testid="dataset-selector"
      aria-label="Datasets in scope"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-400">
          Datasets in scope
        </h3>
        <span className="text-[11px] text-gray-400">
          {selectedIds.length} selected · questions can join across them
        </span>
      </div>

      <div className="space-y-3">
        {groups.map(group => (
          <div key={group.key}>
            {group.workbook ? (
              <div className="rounded-lg border border-gray-100 bg-gray-50/60 p-2">
                <div className="mb-1 flex items-center gap-1.5 px-1 text-xs font-medium text-gray-600">
                  <svg className="h-3.5 w-3.5 text-gray-400" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                    <path d="M3 4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4Zm2 0v3h10V4H5Zm0 5v3h10V9H5Zm0 5v2h10v-2H5Z" />
                  </svg>
                  {group.name} · workbook ({group.items.length} sheets)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {group.items.map(it => (
                    <SheetChip
                      key={it.dataset_id}
                      label={it.sheet_name || it.name}
                      selected={selected.has(it.dataset_id)}
                      onToggle={() => toggle(it.dataset_id)}
                    />
                  ))}
                </div>
              </div>
            ) : (
              <SheetChip
                label={group.items[0].name}
                sub={group.items[0].source_type === 'derived' ? 'derived' : undefined}
                selected={selected.has(group.items[0].dataset_id)}
                onToggle={() => toggle(group.items[0].dataset_id)}
                block
              />
            )}
          </div>
        ))}
      </div>
    </section>
  )
}

function SheetChip({
  label,
  sub,
  selected,
  onToggle,
  block = false,
}: {
  label: string
  sub?: string
  selected: boolean
  onToggle: () => void
  block?: boolean
}) {
  return (
    <button
      type="button"
      data-testid="dataset-option"
      role="checkbox"
      aria-checked={selected}
      onClick={onToggle}
      className={[
        block ? 'flex w-full items-center justify-between' : 'inline-flex items-center gap-1.5',
        'rounded-lg px-2.5 py-1.5 text-xs font-medium ring-1 ring-inset transition-colors',
        selected
          ? 'bg-blue-50 text-blue-700 ring-blue-300'
          : 'bg-white text-gray-600 ring-gray-200 hover:bg-gray-50',
      ].join(' ')}
    >
      <span className="inline-flex items-center gap-1.5">
        <span
          aria-hidden="true"
          className={[
            'flex h-3.5 w-3.5 items-center justify-center rounded border',
            selected ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white',
          ].join(' ')}
        >
          {selected && (
            <svg className="h-2.5 w-2.5" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M16.7 5.3a1 1 0 0 1 0 1.4l-7 7a1 1 0 0 1-1.4 0l-3-3a1 1 0 1 1 1.4-1.4l2.3 2.29 6.3-6.29a1 1 0 0 1 1.4 0Z" clipRule="evenodd" />
            </svg>
          )}
        </span>
        {label}
      </span>
      {sub && <span className="ml-2 text-[10px] uppercase tracking-wide text-gray-400">{sub}</span>}
    </button>
  )
}
