'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import {
  askQuestion,
  askStreamUrl,
  getDailyCost,
  getQuality,
  listRuns,
  uploadDataset,
  type AskResponse,
  type DailyCost,
  type Dataset,
  type QualityReport,
  type RunSummary,
} from './lib/api'
import { UploadZone } from './components/UploadZone'
import { DatasetCard } from './components/DatasetCard'
import { QuestionBox } from './components/QuestionBox'
import { AnswerPanel } from './components/AnswerPanel'
import { ComingSoonSidebar } from './components/ComingSoon'
import { Progress, type ProgressState } from './components/Progress'
import { CostMeter } from './components/CostMeter'
import { QualityPanel } from './components/QualityPanel'
import { RunHistory } from './components/RunHistory'

const IDLE_PROGRESS: ProgressState = {
  active: false,
  steps: [],
  startedAt: null,
  finishedAt: null,
}

/** Does a parsed SSE payload look like the terminal answer (vs. a step)? */
function isFinalPayload(obj: Record<string, unknown>): boolean {
  return (
    'answer' in obj || 'run_id' in obj || 'result' in obj || obj.type === 'result' || obj.type === 'done'
  )
}

export default function Home() {
  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)

  const [answer, setAnswer] = useState<AskResponse | null>(null)
  const [asking, setAsking] = useState(false)
  const [askError, setAskError] = useState<string | null>(null)

  const [progress, setProgress] = useState<ProgressState>(IDLE_PROGRESS)
  const [daily, setDaily] = useState<DailyCost | null>(null)
  const [quality, setQuality] = useState<QualityReport | null>(null)
  const [qualityLoading, setQualityLoading] = useState(false)
  const [runs, setRuns] = useState<RunSummary[]>([])

  const esRef = useRef<EventSource | null>(null)

  const refreshDaily = useCallback(async () => {
    try {
      setDaily(await getDailyCost())
    } catch {
      /* non-fatal: cost meter simply shows dashes */
    }
  }, [])

  const refreshRuns = useCallback(async () => {
    try {
      setRuns(await listRuns())
    } catch {
      /* non-fatal: history simply stays as-is */
    }
  }, [])

  // Load daily cost + run history on first render (they persist server-side).
  useEffect(() => {
    refreshDaily()
    refreshRuns()
  }, [refreshDaily, refreshRuns])

  // Clean up any open stream on unmount.
  useEffect(() => () => esRef.current?.close(), [])

  async function handleUpload(file: File) {
    setUploading(true)
    setUploadError(null)
    setQuality(null)
    try {
      const ds = await uploadDataset(file)
      setDataset(ds)
      setAnswer(null)
      setAskError(null)
      setProgress(IDLE_PROGRESS)
      // Fetch data-quality flags for the new dataset (non-blocking).
      setQualityLoading(true)
      getQuality(ds.dataset_id)
        .then(setQuality)
        .catch(() => setQuality(null))
        .finally(() => setQualityLoading(false))
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.')
    } finally {
      setUploading(false)
    }
  }

  function finishAsk(res: AskResponse) {
    setAnswer(res)
    setProgress(p => ({ ...p, active: false, finishedAt: Date.now() }))
    setAsking(false)
    refreshDaily()
    refreshRuns()
  }

  /** Fallback path: plain POST /ask (used if SSE is unavailable or errors). */
  async function askViaPost(datasetId: string, question: string) {
    try {
      const res = await askQuestion(datasetId, question)
      finishAsk(res)
    } catch (err) {
      setAskError(err instanceof Error ? err.message : 'Something went wrong.')
      setProgress(p => ({ ...p, active: false, finishedAt: Date.now() }))
      setAsking(false)
    }
  }

  function handleAsk(question: string) {
    if (!dataset) return
    const datasetId = dataset.dataset_id
    setAsking(true)
    setAskError(null)
    setAnswer(null)
    setProgress({ active: true, steps: [], startedAt: Date.now(), finishedAt: null })

    esRef.current?.close()

    // Prefer the SSE stream for live progress; fall back to POST /ask on any
    // failure so the primary journey never breaks.
    if (typeof window === 'undefined' || typeof EventSource === 'undefined') {
      void askViaPost(datasetId, question)
      return
    }

    let settled = false
    let es: EventSource
    try {
      es = new EventSource(askStreamUrl(datasetId, question))
    } catch {
      void askViaPost(datasetId, question)
      return
    }
    esRef.current = es

    const fallback = () => {
      if (settled) return
      settled = true
      es.close()
      void askViaPost(datasetId, question)
    }

    const onData = (raw: string) => {
      if (settled) return
      let obj: Record<string, unknown>
      try {
        obj = JSON.parse(raw) as Record<string, unknown>
      } catch {
        return
      }
      if (typeof obj.step === 'string' && obj.step.trim()) {
        const label = obj.step
        setProgress(p => ({ ...p, steps: [...p.steps, label] }))
      }
      // A terminal event may carry the final result directly, or wrap it.
      if (isFinalPayload(obj)) {
        const payload = (obj.result_response ?? obj.data ?? obj) as unknown
        const res = payload as AskResponse
        if (res && (res.answer !== undefined || res.result !== undefined || res.run_id)) {
          settled = true
          es.close()
          finishAsk(res)
        }
      }
      if (obj.type === 'error' || (typeof obj.error === 'string' && obj.type !== 'result')) {
        fallback()
      }
    }

    es.onmessage = e => onData(e.data)
    // Some servers use named events — listen defensively.
    ;['step', 'progress', 'done', 'result'].forEach(name =>
      es.addEventListener(name, (e: MessageEvent) => onData(e.data)),
    )
    es.onerror = () => {
      // EventSource errors on stream close too; only fall back if unsettled.
      fallback()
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

          {/* Data-quality flags for the current dataset */}
          {dataset && <QualityPanel report={quality} loading={qualityLoading} />}

          {/* 2 · Question */}
          <section
            aria-label="Ask a question"
            className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
          >
            <QuestionBox enabled={!!dataset && !uploading} loading={asking} onAsk={handleAsk} />
          </section>

          {/* Live progress + elapsed timer */}
          {(progress.active || progress.steps.length > 0) && <Progress state={progress} />}

          {/* 3 · Answer / states */}
          <section aria-label="Answer" aria-live="polite">
            {asking && !progress.active && (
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
                    ? 'Try “What is the total revenue by region?”'
                    : 'Upload a CSV or Excel file to get started.'}
                </p>
              </div>
            )}
          </section>

          {/* Run history */}
          <RunHistory runs={runs} />
        </div>

        {/* Right rail: cost meter + upcoming features */}
        <div className="space-y-6">
          <CostMeter answer={answer} daily={daily} />
          <ComingSoonSidebar />
        </div>
      </div>
    </main>
  )
}
