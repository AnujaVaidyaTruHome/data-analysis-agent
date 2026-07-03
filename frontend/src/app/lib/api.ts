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

export interface AskResponse {
  run_id: string
  status: string
  answer: string
  sql: string
  plan?: unknown
  result?: AskResult | null
  attempts?: number
  error?: string | null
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

export async function askQuestion(datasetId: string, question: string): Promise<AskResponse> {
  let res: Response
  try {
    res = await fetch('/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dataset_id: datasetId, question }),
    })
  } catch {
    throw new ApiError('Network error — is the server running?')
  }
  const body = await parseJson(res)
  return unwrap<AskResponse>(body, res.status, res.ok)
}
