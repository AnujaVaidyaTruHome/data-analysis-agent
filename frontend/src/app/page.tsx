'use client'

import { useState } from 'react'
import { askQuestion, uploadDataset, type AskResponse, type Dataset } from './lib/api'
import { UploadZone } from './components/UploadZone'
import { DatasetCard } from './components/DatasetCard'
import { QuestionBox } from './components/QuestionBox'
import { AnswerPanel } from './components/AnswerPanel'
import { ComingSoonSidebar } from './components/ComingSoon'

export default function Home() {
  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)

  const [answer, setAnswer] = useState<AskResponse | null>(null)
  const [asking, setAsking] = useState(false)
  const [askError, setAskError] = useState<string | null>(null)

  async function handleUpload(file: File) {
    setUploading(true)
    setUploadError(null)
    try {
      const ds = await uploadDataset(file)
      setDataset(ds)
      // A new dataset resets the analysis area.
      setAnswer(null)
      setAskError(null)
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  async function handleAsk(question: string) {
    if (!dataset) return
    setAsking(true)
    setAskError(null)
    setAnswer(null)
    try {
      const res = await askQuestion(dataset.dataset_id, question)
      setAnswer(res)
    } catch (err) {
      setAskError(err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setAsking(false)
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <header className="mb-8">
        <h1 className="text-2xl font-bold tracking-tight text-gray-900">Analysis Console</h1>
        <p className="mt-1 text-sm text-gray-500">
          Upload a spreadsheet and ask questions in plain English.
        </p>
      </header>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* Primary column */}
        <div className="space-y-6">
          {/* 1 · Upload */}
          <section aria-label="Upload data">
            <UploadZone onFile={handleUpload} busy={uploading} />
            {uploadError && (
              <div
                data-testid="upload-error"
                role="alert"
                className="mt-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700"
              >
                <span className="font-medium">Upload rejected.</span> {uploadError}
              </div>
            )}
            {dataset && (
              <div className="mt-4">
                <DatasetCard dataset={dataset} />
              </div>
            )}
          </section>

          {/* 2 · Question */}
          <section
            aria-label="Ask a question"
            className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
          >
            <QuestionBox enabled={!!dataset && !uploading} loading={asking} onAsk={handleAsk} />
          </section>

          {/* 3 · Answer / states */}
          <section aria-label="Answer" aria-live="polite">
            {asking && (
              <div
                data-testid="answer-loading"
                className="flex items-center gap-3 rounded-xl border border-gray-200 bg-white p-6 text-sm text-gray-600 shadow-sm"
              >
                <svg className="h-5 w-5 animate-spin text-blue-600" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 0 1 8-8v4a4 4 0 0 0-4 4H4z" />
                </svg>
                Analyzing your data…
              </div>
            )}

            {!asking && askError && (
              <div
                data-testid="ask-error"
                role="alert"
                className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700 shadow-sm"
              >
                <p className="font-medium">Couldn&apos;t run the analysis.</p>
                <p className="mt-1">{askError}</p>
              </div>
            )}

            {!asking && !askError && answer && <AnswerPanel response={answer} />}

            {!asking && !askError && !answer && (
              <div className="rounded-xl border border-dashed border-gray-200 bg-white/50 p-10 text-center">
                <p className="text-sm font-medium text-gray-500">
                  {dataset ? 'Ask a question to see your answer here.' : 'Your answer will appear here.'}
                </p>
                <p className="mt-1 text-xs text-gray-400">
                  {dataset
                    ? 'Try “What is the total revenue?”'
                    : 'Upload a CSV or Excel file to get started.'}
                </p>
              </div>
            )}
          </section>
        </div>

        {/* Coming-soon rail */}
        <ComingSoonSidebar />
      </div>
    </main>
  )
}
