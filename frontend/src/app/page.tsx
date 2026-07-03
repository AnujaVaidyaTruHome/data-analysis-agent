'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  askQuestion,
  askStreamUrl,
  attachToSession,
  clarifyAsk,
  clarificationOf,
  createSession,
  deleteDataset,
  getDailyCost,
  getDataset,
  getQuality,
  getSession,
  listLibrary,
  listRuns,
  listSessions,
  uploadDataset,
  type AskOptions,
  type AskResponse,
  type DailyCost,
  type Dataset,
  type LibraryItem,
  type QualityReport,
  type RunSummary,
  type SessionMessage,
  type SessionSummary,
} from './lib/api'
import { UploadZone } from './components/UploadZone'
import { DatasetCard } from './components/DatasetCard'
import { QuestionBox } from './components/QuestionBox'
import { AnswerPanel } from './components/AnswerPanel'
import { Progress, type ProgressState } from './components/Progress'
import { CostMeter } from './components/CostMeter'
import { QualityPanel } from './components/QualityPanel'
import { RunHistory } from './components/RunHistory'
import { SessionThread } from './components/SessionThread'
import { LibraryDrawer } from './components/LibraryDrawer'
import { DatasetSelector } from './components/DatasetSelector'
import { PiiPanel } from './components/PiiPanel'
import { DeepDiveToggle } from './components/DeepDiveToggle'
import { ClarifyBanner } from './components/ClarifyBanner'

const IDLE_PROGRESS: ProgressState = {
  active: false,
  steps: [],
  startedAt: null,
  finishedAt: null,
}

// Keys under which the active-dataset scope is persisted so it survives a reload
// (mirrors how the most-recent session is rehydrated on mount).
const ACTIVE_DATASET_KEY = 'analysisConsole.activeDatasetId'
const SELECTED_DATASETS_KEY = 'analysisConsole.selectedDatasetIds'

function readStored(key: string): string | null {
  if (typeof window === 'undefined') return null
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function writeStored(key: string, value: string | null): void {
  if (typeof window === 'undefined') return
  try {
    if (value === null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
  } catch {
    /* storage unavailable (private mode / quota) — rehydration just no-ops */
  }
}

/** Does a parsed SSE payload look like the terminal answer (vs. a step)? */
function isFinalPayload(obj: Record<string, unknown>): boolean {
  return (
    'answer' in obj ||
    'run_id' in obj ||
    'result' in obj ||
    'needs_clarification' in obj ||
    obj.type === 'result' ||
    obj.type === 'done'
  )
}

interface ClarifyState {
  runId: string
  question: string
  why: string | null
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

  // Phase 3 state.
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<SessionMessage[]>([])
  const [sessionLoading, setSessionLoading] = useState(false)

  const [library, setLibrary] = useState<LibraryItem[]>([])
  const [libraryLoading, setLibraryLoading] = useState(false)
  const [libraryError, setLibraryError] = useState<string | null>(null)
  const [libraryOpen, setLibraryOpen] = useState(false)

  const [selectedDatasetIds, setSelectedDatasetIds] = useState<string[]>([])
  const [deepDive, setDeepDive] = useState(false)
  const [clarify, setClarify] = useState<ClarifyState | null>(null)
  const [clarifyLoading, setClarifyLoading] = useState(false)

  const esRef = useRef<EventSource | null>(null)
  const didRestore = useRef(false)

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

  const refreshLibrary = useCallback(async () => {
    setLibraryLoading(true)
    setLibraryError(null)
    try {
      setLibrary(await listLibrary())
    } catch (err) {
      setLibraryError(err instanceof Error ? err.message : 'Could not load the library.')
    } finally {
      setLibraryLoading(false)
    }
  }, [])

  const loadSession = useCallback(async (id: string) => {
    setSessionLoading(true)
    try {
      const detail = await getSession(id)
      setCurrentSessionId(detail.session_id)
      setMessages(detail.messages)
      if (detail.dataset_ids && detail.dataset_ids.length) {
        setSelectedDatasetIds(detail.dataset_ids)
      }
    } catch {
      /* non-fatal: an unreadable session simply shows no thread */
    } finally {
      setSessionLoading(false)
    }
  }, [])

  const refreshSessions = useCallback(async () => {
    try {
      const list = await listSessions()
      setSessions(list)
      // On first load, restore the most-recent session so the thread survives a
      // reopen across days.
      if (!didRestore.current && list.length > 0) {
        didRestore.current = true
        const sorted = [...list].sort(
          (a, b) =>
            new Date(b.last_active_at ?? b.created_at ?? 0).getTime() -
            new Date(a.last_active_at ?? a.created_at ?? 0).getTime(),
        )
        void loadSession(sorted[0].session_id)
      }
    } catch {
      /* non-fatal: no sessions yet */
    }
  }, [loadSession])

  // Load persisted server-side state on first render.
  useEffect(() => {
    refreshDaily()
    refreshRuns()
    refreshSessions()
    refreshLibrary()
  }, [refreshDaily, refreshRuns, refreshSessions, refreshLibrary])

  // Rehydrate the active dataset + scope on first mount, so the dataset card,
  // PII panel and scope selector re-appear for whatever the user was working on
  // (their persisted mask/unmask overrides come from the server on that fetch).
  useEffect(() => {
    const activeId = readStored(ACTIVE_DATASET_KEY)
    if (!activeId) return
    let cancelled = false
    void (async () => {
      try {
        const ds = await getDataset(activeId)
        if (cancelled) return
        setDataset(ds)
        // Restore the multi-dataset scope, falling back to just the active one.
        const rawScope = readStored(SELECTED_DATASETS_KEY)
        let scope: string[] = [ds.dataset_id]
        if (rawScope) {
          try {
            const parsed = JSON.parse(rawScope) as unknown
            if (Array.isArray(parsed) && parsed.every(x => typeof x === 'string') && parsed.length) {
              scope = parsed as string[]
            }
          } catch {
            /* corrupt value — fall back to the active dataset alone */
          }
        }
        // Only seed scope if a session restore hasn't already set one.
        setSelectedDatasetIds(prev => (prev.length ? prev : scope))
        setQualityLoading(true)
        getQuality(ds.dataset_id)
          .then(q => {
            if (!cancelled) setQuality(q)
          })
          .catch(() => {
            if (!cancelled) setQuality(null)
          })
          .finally(() => {
            if (!cancelled) setQualityLoading(false)
          })
      } catch {
        // Dataset was deleted (404) or is otherwise unreadable — clear the stale
        // pointer so we don't retry, and stay silent (no error banner).
        writeStored(ACTIVE_DATASET_KEY, null)
        writeStored(SELECTED_DATASETS_KEY, null)
      }
    })()
    return () => {
      cancelled = true
    }
    // Run exactly once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Persist the active dataset id whenever it changes.
  useEffect(() => {
    writeStored(ACTIVE_DATASET_KEY, dataset?.dataset_id ?? null)
  }, [dataset])

  // Persist the multi-dataset scope whenever it changes.
  useEffect(() => {
    writeStored(
      SELECTED_DATASETS_KEY,
      selectedDatasetIds.length ? JSON.stringify(selectedDatasetIds) : null,
    )
  }, [selectedDatasetIds])

  // Clean up any open stream on unmount.
  useEffect(() => () => esRef.current?.close(), [])

  // Datasets available to scope a question: everything in the library plus the
  // freshly-uploaded dataset (which may not be in the library list yet).
  const selectorItems = useMemo<LibraryItem[]>(() => {
    const map = new Map<string, LibraryItem>()
    for (const it of library) map.set(it.dataset_id, it)
    if (dataset && !map.has(dataset.dataset_id)) {
      map.set(dataset.dataset_id, {
        dataset_id: dataset.dataset_id,
        name: dataset.name,
        source_type: 'upload',
        row_count: dataset.row_count,
        column_count: dataset.column_count,
      })
    }
    return [...map.values()]
  }, [library, dataset])

  const canAsk = selectedDatasetIds.length > 0 || !!dataset

  async function handleUpload(file: File) {
    setUploading(true)
    setUploadError(null)
    setQuality(null)
    try {
      const ds = await uploadDataset(file)
      setDataset(ds)
      setSelectedDatasetIds([ds.dataset_id])
      setAnswer(null)
      setAskError(null)
      setClarify(null)
      setProgress(IDLE_PROGRESS)
      void refreshLibrary()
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
    setProgress(p => ({ ...p, active: false, finishedAt: Date.now() }))
    setAsking(false)
    setClarifyLoading(false)

    const clar = clarificationOf(res)
    if (clar) {
      setClarify({ runId: res.run_id, question: clar.question, why: clar.why })
      setAnswer(null)
    } else {
      setClarify(null)
      setAnswer(res)
      const sid = res.session_id ?? currentSessionId
      if (sid) {
        setCurrentSessionId(sid)
        void loadSession(sid)
        void refreshSessions()
      }
    }
    refreshDaily()
    refreshRuns()
  }

  /** Fallback path: plain POST /ask (used if SSE is unavailable or errors). */
  async function askViaPost(datasetId: string, question: string, opts: AskOptions) {
    try {
      finishAsk(await askQuestion(datasetId, question, opts))
    } catch (err) {
      setAskError(err instanceof Error ? err.message : 'Something went wrong.')
      setProgress(p => ({ ...p, active: false, finishedAt: Date.now() }))
      setAsking(false)
    }
  }

  function handleAsk(question: string) {
    const ids = selectedDatasetIds.length
      ? selectedDatasetIds
      : dataset
        ? [dataset.dataset_id]
        : []
    const primary = ids[0]
    if (!primary) return

    const opts: AskOptions = { sessionId: currentSessionId, datasetIds: ids, deepDive }

    setAsking(true)
    setAskError(null)
    setAnswer(null)
    setClarify(null)
    // Optimistically show the user's question in the thread.
    if (currentSessionId) setMessages(m => [...m, { role: 'user', content: question }])
    setProgress({ active: true, steps: [], startedAt: Date.now(), finishedAt: null })

    esRef.current?.close()

    // Stream live progress only for a single-table, non-deep-dive ask; anything
    // else goes straight to POST (the stream may not carry those modes).
    const canStream =
      ids.length <= 1 &&
      !deepDive &&
      typeof window !== 'undefined' &&
      typeof EventSource !== 'undefined'

    if (!canStream) {
      void askViaPost(primary, question, opts)
      return
    }

    let settled = false
    let es: EventSource
    try {
      es = new EventSource(askStreamUrl(primary, question, opts))
    } catch {
      void askViaPost(primary, question, opts)
      return
    }
    esRef.current = es

    const fallback = () => {
      if (settled) return
      settled = true
      es.close()
      void askViaPost(primary, question, opts)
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
      if (isFinalPayload(obj)) {
        const payload = (obj.result_response ?? obj.data ?? obj) as unknown
        const res = payload as AskResponse
        if (
          res &&
          (res.answer !== undefined ||
            res.result !== undefined ||
            res.run_id ||
            res.needs_clarification)
        ) {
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
    ;['step', 'progress', 'done', 'result'].forEach(name =>
      es.addEventListener(name, (e: MessageEvent) => onData(e.data)),
    )
    es.onerror = () => fallback()
  }

  async function handleClarify(answerText: string) {
    if (!clarify) return
    setClarifyLoading(true)
    setAsking(true)
    setProgress({ active: true, steps: [], startedAt: Date.now(), finishedAt: null })
    try {
      finishAsk(await clarifyAsk(clarify.runId, answerText))
    } catch (err) {
      setAskError(err instanceof Error ? err.message : 'Could not resume the analysis.')
      setAsking(false)
      setClarifyLoading(false)
      setProgress(p => ({ ...p, active: false, finishedAt: Date.now() }))
    }
  }

  async function handleNewSession() {
    try {
      const s = await createSession()
      setCurrentSessionId(s.session_id)
      setMessages([])
      setAnswer(null)
      setClarify(null)
      await refreshSessions()
    } catch {
      /* non-fatal */
    }
  }

  async function handleAttach(item: LibraryItem) {
    if (!currentSessionId) return
    try {
      await attachToSession(item.dataset_id, currentSessionId)
      setSelectedDatasetIds(ids => (ids.includes(item.dataset_id) ? ids : [...ids, item.dataset_id]))
      await refreshLibrary()
      await loadSession(currentSessionId)
    } catch (err) {
      setLibraryError(err instanceof Error ? err.message : 'Could not attach dataset.')
    }
  }

  async function handleDelete(item: LibraryItem) {
    try {
      await deleteDataset(item.dataset_id)
      setSelectedDatasetIds(ids => ids.filter(id => id !== item.dataset_id))
      if (dataset?.dataset_id === item.dataset_id) setDataset(null)
      await refreshLibrary()
    } catch (err) {
      setLibraryError(err instanceof Error ? err.message : 'Could not delete dataset.')
    }
  }

  function openLibrary() {
    setLibraryOpen(true)
    void refreshLibrary()
  }

  return (
    <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8">
      <header className="mb-8 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-gray-900">Analysis Console</h1>
          <p className="mt-1 text-sm text-gray-500">
            Upload spreadsheets and ask questions in plain English — across files, in a session.
          </p>
        </div>
        <button
          type="button"
          data-testid="open-library"
          onClick={openLibrary}
          className="inline-flex items-center gap-2 rounded-lg border border-gray-300 bg-white px-3.5 py-2 text-sm font-medium text-gray-700 shadow-sm hover:bg-gray-50"
        >
          <svg className="h-4 w-4 text-gray-500" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
            <path d="M3 4.5A1.5 1.5 0 0 1 4.5 3h2A1.5 1.5 0 0 1 8 4.5v11A1.5 1.5 0 0 1 6.5 17h-2A1.5 1.5 0 0 1 3 15.5v-11Zm6 0A1.5 1.5 0 0 1 10.5 3h2A1.5 1.5 0 0 1 14 4.5v11a1.5 1.5 0 0 1-1.5 1.5h-2A1.5 1.5 0 0 1 9 15.5v-11Z" />
          </svg>
          Library
          {library.length > 0 && (
            <span className="rounded-full bg-gray-100 px-1.5 text-xs text-gray-600">
              {library.length}
            </span>
          )}
        </button>
      </header>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* Primary column */}
        <div className="space-y-6">
          {/* Session picker + conversation thread */}
          <SessionThread
            sessions={sessions}
            currentSessionId={currentSessionId}
            messages={messages}
            loading={sessionLoading}
            onSelectSession={id => void loadSession(id)}
            onNewSession={() => void handleNewSession()}
          />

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

          {/* PII masking review for the current dataset */}
          {dataset && <PiiPanel key={dataset.dataset_id} datasetId={dataset.dataset_id} />}

          {/* Data-quality flags for the current dataset */}
          {dataset && <QualityPanel report={quality} loading={qualityLoading} />}

          {/* Multi-file / multi-sheet scope selector */}
          {selectorItems.length > 1 && (
            <DatasetSelector
              items={selectorItems}
              selectedIds={selectedDatasetIds}
              onChange={setSelectedDatasetIds}
            />
          )}

          {/* 2 · Question */}
          <section
            aria-label="Ask a question"
            className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
          >
            <QuestionBox enabled={canAsk && !uploading} loading={asking} onAsk={handleAsk} />
            <div className="mt-3 border-t border-gray-100 pt-3">
              <DeepDiveToggle enabled={canAsk && !asking} value={deepDive} onChange={setDeepDive} />
            </div>
          </section>

          {/* Clarification gate */}
          {clarify && (
            <ClarifyBanner
              question={clarify.question}
              why={clarify.why}
              loading={clarifyLoading}
              onResume={a => void handleClarify(a)}
              onDismiss={() => setClarify(null)}
            />
          )}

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

            {!asking && !askError && !clarify && answer && <AnswerPanel response={answer} />}

            {!asking && !askError && !clarify && !answer && (
              <div className="rounded-xl border border-dashed border-gray-200 bg-white/50 p-10 text-center">
                <p className="text-sm font-medium text-gray-500">
                  {canAsk ? 'Ask a question to see your answer here.' : 'Your answer will appear here.'}
                </p>
                <p className="mt-1 text-xs text-gray-400">
                  {canAsk
                    ? 'Try “What is the total revenue by region?”'
                    : 'Upload a CSV or Excel file to get started.'}
                </p>
              </div>
            )}
          </section>

          {/* Run history */}
          <RunHistory runs={runs} />
        </div>

        {/* Right rail: cost meter */}
        <div className="space-y-6">
          <CostMeter answer={answer} daily={daily} />
        </div>
      </div>

      <LibraryDrawer
        open={libraryOpen}
        onClose={() => setLibraryOpen(false)}
        items={library}
        loading={libraryLoading}
        error={libraryError}
        hasSession={!!currentSessionId}
        onAttach={handleAttach}
        onDelete={handleDelete}
      />
    </main>
  )
}
