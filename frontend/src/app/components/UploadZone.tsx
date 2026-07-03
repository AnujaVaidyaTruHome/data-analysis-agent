'use client'

import { useRef, useState } from 'react'

const ACCEPT = '.csv,.tsv,.xlsx,.xls'

export function UploadZone({
  onFile,
  busy,
}: {
  onFile: (file: File) => void
  busy: boolean
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  function pick() {
    if (!busy) inputRef.current?.click()
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault()
    setDragging(false)
    if (busy) return
    const file = e.dataTransfer.files?.[0]
    if (file) onFile(file)
  }

  return (
    <div
      onDragOver={e => {
        e.preventDefault()
        if (!busy) setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={[
        'rounded-xl border-2 border-dashed p-8 text-center transition-colors',
        dragging ? 'border-blue-500 bg-blue-50' : 'border-gray-300 bg-white',
        busy ? 'opacity-60' : 'hover:border-blue-400',
      ].join(' ')}
    >
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPT}
        className="sr-only"
        aria-label="Choose a CSV or Excel file to upload"
        disabled={busy}
        onChange={e => {
          const file = e.target.files?.[0]
          if (file) onFile(file)
          // Allow re-selecting the same file later.
          e.target.value = ''
        }}
      />

      <svg
        className="mx-auto mb-3 h-10 w-10 text-gray-400"
        fill="none"
        viewBox="0 0 24 24"
        strokeWidth={1.5}
        stroke="currentColor"
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d="M3 16.5v2.25A2.25 2.25 0 0 0 5.25 21h13.5A2.25 2.25 0 0 0 21 18.75V16.5m-13.5-9L12 3m0 0 4.5 4.5M12 3v13.5"
        />
      </svg>

      <p className="text-sm font-medium text-gray-700">
        {busy ? 'Uploading…' : 'Drag & drop a CSV or Excel file'}
      </p>
      <p className="mt-1 text-xs text-gray-500">or</p>

      <button
        type="button"
        onClick={pick}
        disabled={busy}
        data-testid="upload-button"
        className="mt-3 inline-flex items-center rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 disabled:opacity-50"
      >
        Choose file
      </button>

      <p className="mt-3 text-xs text-gray-400">CSV or single-sheet Excel · analysed locally</p>
    </div>
  )
}
