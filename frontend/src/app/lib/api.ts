// Same-origin API client for the Analysis Console.
//
// The app is served by FastAPI under basePath `/app`, but the JSON API lives at
// the site root (NOT under /app). So every call here uses a root-absolute path
// (`/datasets`, `/ask`) — the browser resolves it against the current origin,
// same-origin, no CORS.
//
// Response envelope is `{ "data": ..., "error": null }` (api/_common.py:ok).
// Errors arrive either as that envelope with a non-null `error`, or as a
// FastAPI HTTPException body `{ "detail": { code, message } }` (or `{detail: "..."}`).

export interface ColumnProfile {
  name: string
  type: string
  null_count?: number | null
  min?: string | number | null
  max?: string | number | null
}

export interface Dataset {
  dataset_id: string
  name: string
  row_count: number
  column_count: number
  columns: ColumnProfile[]
  sample_rows?: unknown
  extra_sheets_present?: boolean
}

export interface AskResult {
  columns: string[]
  rows: unknown[]
}

/** Rule-based chart selection from the result shape. `type: "none"` → no chart. */
export interface ChartSpec {
  type: 'bar' | 'line' | 'pie' | 'scatter' | 'none'
  x?: string | null
  y?: string | null
  series?: string | null
}

export interface AskResponse {
  run_id: string
  status: string
  answer: string
  sql: string
  plan?: unknown
  result?: AskResult | null
  attempts?: number
  error?: string | null
  chart_spec?: ChartSpec | null
  tokens_in?: number | null
  tokens_out?: number | null
  cost_usd?: number | null
  duration_ms?: number | null
  // Phase 3
  session_id?: string | null
  assumptions?: string[] | null
  needs_clarification?: boolean | null
  clarification?: { question?: string | null; why?: string | null } | null
  clarify_question?: string | null
  why?: string | null
  question?: string | null
}

// ---------------------------------------------------------------------------
// Phase 3 types: sessions, library, PII.
// ---------------------------------------------------------------------------

export interface SessionSummary {
  session_id: string
  title?: string | null
  created_at?: string | null
  last_active_at?: string | null
}

export interface SessionMessage {
  role: 'user' | 'assistant'
  content: string
  run_id?: string | null
  created_at?: string | null
}

export interface SessionDetail extends SessionSummary {
  messages: SessionMessage[]
  dataset_ids?: string[]
}

export interface LibraryItem {
  dataset_id: string
  name: string
  source_type?: string | null // 'upload' | 'derived'
  row_count?: number | null
  column_count?: number | null
  created_at?: string | null
  parent_dataset_id?: string | null
  workbook_id?: string | null
  sheet_name?: string | null
}

// Matches the persisted backend shape from `src/api/pii.py` / `analytics.pii`:
// {name, pii_type, detected, masked, confidence, overridden}.
export interface PiiColumn {
  name: string
  pii_type?: string | null
  detected?: boolean
  masked: boolean
  confidence?: number | null
  overridden?: boolean
  sample?: string | null
}

export interface PiiReport {
  columns: PiiColumn[]
}

/** Options that ride along on an ask (session, multi-dataset scope, deep-dive). */
export interface AskOptions {
  sessionId?: string | null
  datasetIds?: string[]
  deepDive?: boolean
}

/**
 * Normalise the many shapes a paused/clarification response can take into a
 * single `{ question, why }` or `null` (no clarification needed).
 */
export function clarificationOf(
  res: AskResponse | null | undefined,
): { question: string; why: string | null } | null {
  if (!res) return null
  const paused =
    res.needs_clarification === true ||
    res.status === 'needs_clarification' ||
    res.status === 'paused' ||
    res.status === 'clarify'
  const question =
    res.clarification?.question ?? res.clarify_question ?? (paused ? res.question ?? res.answer : null)
  if (!paused && !res.clarification && !res.clarify_question) return null
  if (!question) return null
  return { question, why: res.clarification?.why ?? res.why ?? null }
}

/** One row in the run-history list (`GET /runs`). */
export interface RunSummary {
  run_id: string
  status: string
  question: string
  created_at?: string | null
}

/** Full run detail (`GET /runs/{id}`) — superset of AskResponse fields. */
export interface RunDetail extends AskResponse {
  question: string
  created_at?: string | null
}

/** Today's running cost total (`GET /cost/daily`). */
export interface DailyCost {
  query_count: number
  tokens_in: number
  tokens_out: number
  cost_usd: number
}

export interface QualityFlag {
  column: string
  issue: string
  detail?: string | null
  count?: number | null
}

export interface QualityReport {
  flags: QualityFlag[]
  [key: string]: unknown
}

/** Thrown for any non-2xx response, carrying the friendliest message we can find. */
export class ApiError extends Error {
  code?: string
  constructor(message: string, code?: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

function extractErrorMessage(body: unknown, status: number): { message: string; code?: string } {
  if (body && typeof body === 'object') {
    const b = body as Record<string, unknown>
    // Envelope form: { data: null, error: "..." } or { error: {message} }
    if (b.error) {
      if (typeof b.error === 'string') return { message: b.error }
      if (typeof b.error === 'object') {
        const e = b.error as Record<string, unknown>
        return {
          message: (e.message as string) ?? `Request failed (${status})`,
          code: e.code as string | undefined,
        }
      }
    }
    // FastAPI HTTPException form: { detail: {code, message} } or { detail: "..." }
    if (b.detail) {
      if (typeof b.detail === 'string') return { message: b.detail }
      if (typeof b.detail === 'object') {
        const d = b.detail as Record<string, unknown>
        return {
          message: (d.message as string) ?? `Request failed (${status})`,
          code: d.code as string | undefined,
        }
      }
    }
  }
  return { message: `Request failed (${status})` }
}

async function parseJson(res: Response): Promise<unknown> {
  try {
    return await res.json()
  } catch {
    return null
  }
}

/** Unwrap the `{data, error}` envelope, or throw ApiError with a friendly message. */
function unwrap<T>(body: unknown, status: number, ok: boolean): T {
  if (!ok) {
    const { message, code } = extractErrorMessage(body, status)
    throw new ApiError(message, code)
  }
  if (body && typeof body === 'object' && 'data' in (body as Record<string, unknown>)) {
    const b = body as Record<string, unknown>
    if (b.error) {
      const { message, code } = extractErrorMessage(body, status)
      throw new ApiError(message, code)
    }
    return b.data as T
  }
  // Fall back to the raw body if it isn't enveloped.
  return body as T
}

export async function uploadDataset(file: File, name?: string): Promise<Dataset> {
  const form = new FormData()
  form.append('file', file)
  if (name && name.trim()) form.append('name', name.trim())

  let res: Response
  try {
    res = await fetch('/datasets', { method: 'POST', body: form })
  } catch {
    throw new ApiError('Network error — is the server running?')
  }
  const body = await parseJson(res)
  return unwrap<Dataset>(body, res.status, res.ok)
}

/** Re-fetch a dataset profile by id (`GET /datasets/{id}`). 404 → ApiError code NOT_FOUND. */
export function getDataset(id: string): Promise<Dataset> {
  return getJson<Dataset>(`/datasets/${enc(id)}`)
}

export async function askQuestion(
  datasetId: string,
  question: string,
  opts: AskOptions = {},
): Promise<AskResponse> {
  const payload: Record<string, unknown> = { dataset_id: datasetId, question }
  if (opts.sessionId) payload.session_id = opts.sessionId
  if (opts.datasetIds && opts.datasetIds.length) payload.dataset_ids = opts.datasetIds
  if (opts.deepDive) payload.deep_dive = true
  return postJson<AskResponse>('/ask', payload)
}

/** Resume a paused (clarification) run with the user's answer. */
export function clarifyAsk(runId: string, answer: string): Promise<AskResponse> {
  return postJson<AskResponse>('/ask/clarify', { run_id: runId, answer })
}

async function getJson<T>(path: string): Promise<T> {
  let res: Response
  try {
    res = await fetch(path)
  } catch {
    throw new ApiError('Network error — is the server running?')
  }
  const body = await parseJson(res)
  return unwrap<T>(body, res.status, res.ok)
}

async function sendJson<T>(path: string, method: string, payload: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload ?? {}),
    })
  } catch {
    throw new ApiError('Network error — is the server running?')
  }
  const body = await parseJson(res)
  return unwrap<T>(body, res.status, res.ok)
}

function postJson<T>(path: string, payload: unknown): Promise<T> {
  return sendJson<T>(path, 'POST', payload)
}

function putJson<T>(path: string, payload: unknown): Promise<T> {
  return sendJson<T>(path, 'PUT', payload)
}

const enc = encodeURIComponent

// --- Sessions ---------------------------------------------------------------

function normSession<T extends { session_id?: string; id?: string }>(
  s: T,
): T & { session_id: string } {
  return { ...s, session_id: (s.session_id ?? s.id) as string }
}

export function createSession(title?: string): Promise<SessionSummary> {
  return postJson<SessionSummary>('/sessions', title && title.trim() ? { title: title.trim() } : {}).then(
    normSession,
  )
}

export function listSessions(): Promise<SessionSummary[]> {
  return getJson<SessionSummary[]>('/sessions').then(rs => (rs ?? []).map(normSession))
}

export function getSession(id: string): Promise<SessionDetail> {
  return getJson<SessionDetail>(`/sessions/${enc(id)}`).then(s => ({
    ...normSession(s),
    messages: s.messages ?? [],
  }))
}

// --- Library ----------------------------------------------------------------

export function listLibrary(): Promise<LibraryItem[]> {
  return getJson<Array<LibraryItem & { id?: string }>>('/library').then(items =>
    (items ?? []).map(it => ({ ...it, dataset_id: it.dataset_id ?? (it.id as string) })),
  )
}

export function attachToSession(datasetId: string, sessionId: string): Promise<unknown> {
  return postJson<unknown>(`/library/${enc(datasetId)}/attach`, { session_id: sessionId })
}

export async function deleteDataset(id: string): Promise<void> {
  let res: Response
  try {
    res = await fetch(`/datasets/${enc(id)}`, { method: 'DELETE' })
  } catch {
    throw new ApiError('Network error — is the server running?')
  }
  if (!res.ok) {
    const body = await parseJson(res)
    const { message, code } = extractErrorMessage(body, res.status)
    throw new ApiError(message, code)
  }
}

// --- PII ---------------------------------------------------------------------

export function getPii(datasetId: string): Promise<PiiReport> {
  return getJson<PiiReport>(`/datasets/${enc(datasetId)}/pii`).then(r => ({
    columns: r?.columns ?? [],
  }))
}

/**
 * Apply mask/unmask overrides. The backend `PUT /datasets/{id}/pii` expects
 * `overrides: dict[str, bool]` (True = force masked, False = unmask), so we send
 * booleans keyed by column name.
 */
export function updatePii(
  datasetId: string,
  overrides: Record<string, boolean>,
): Promise<PiiReport> {
  return putJson<PiiReport>(`/datasets/${enc(datasetId)}/pii`, { overrides }).then(r => ({
    columns: r?.columns ?? [],
  }))
}

/** Run history, newest first. */
export function listRuns(): Promise<RunSummary[]> {
  return getJson<RunSummary[]>('/runs')
}

/** Full detail for a single run (answer + recorded SQL + result). */
export function getRun(id: string): Promise<RunDetail> {
  return getJson<RunDetail>(`/runs/${encodeURIComponent(id)}`)
}

/** Today's running token/cost total. */
export function getDailyCost(): Promise<DailyCost> {
  return getJson<DailyCost>('/cost/daily')
}

/** Data-quality report for a dataset. */
export function getQuality(datasetId: string): Promise<QualityReport> {
  return getJson<QualityReport>(`/datasets/${encodeURIComponent(datasetId)}/quality`)
}

/** Direct-download URL for a run's derived CSV (same-origin, root-absolute). */
export function exportCsvUrl(runId: string): string {
  return `/runs/${encodeURIComponent(runId)}/export.csv`
}

/** SSE URL for the live-progress ask stream. */
export function askStreamUrl(datasetId: string, question: string, opts: AskOptions = {}): string {
  const params = new URLSearchParams({ dataset_id: datasetId, question })
  if (opts.sessionId) params.set('session_id', opts.sessionId)
  if (opts.deepDive) params.set('deep_dive', 'true')
  if (opts.datasetIds) opts.datasetIds.forEach(id => params.append('dataset_ids', id))
  return `/ask/stream?${params.toString()}`
}
