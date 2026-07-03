'use client'

// Persistent multi-turn conversation. A session groups an upload + many
// follow-up questions; the thread is restored when the app reopens (loaded via
// GET /sessions/{id}) and can be revisited across days from the session picker
// (GET /sessions). Follow-ups POST to /ask with the active session_id.

import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { getRun, type RunDetail, type SessionMessage, type SessionSummary } from '../lib/api'
import { AnswerPanel } from './AnswerPanel'
import { formatTimestamp } from '../lib/format'

export function SessionThread({
  sessions,
  currentSessionId,
  messages,
  loading,
  onSelectSession,
  onNewSession,
}: {
  sessions: SessionSummary[]
  currentSessionId: string | null
  messages: SessionMessage[]
  loading: boolean
  onSelectSession: (id: string) => void
  onNewSession: () => void
}) {
  const current = sessions.find(s => s.session_id === currentSessionId) ?? null

  return (
    <section
      data-testid="session-thread"
      aria-label="Conversation session"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-gray-400">
          Session
        </h3>
        <div className="flex items-center gap-2">
          <label htmlFor="session-picker" className="sr-only">
            Choose a session
          </label>
          <select
            id="session-picker"
            data-testid="session-picker"
            value={currentSessionId ?? ''}
            onChange={e => e.target.value && onSelectSession(e.target.value)}
            className="max-w-[12rem] truncate rounded-lg border border-gray-300 bg-white px-2 py-1.5 text-xs text-gray-700 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            {!currentSessionId && <option value="">No session</option>}
            {sessions.map(s => (
              <option key={s.session_id} value={s.session_id}>
                {(s.title || 'Untitled session') +
                  (s.last_active_at ? ` · ${formatTimestamp(s.last_active_at)}` : '')}
              </option>
            ))}
          </select>
          <button
            type="button"
            data-testid="new-session"
            onClick={onNewSession}
            className="inline-flex items-center gap-1 rounded-lg bg-gray-900 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-gray-700"
          >
            + New
          </button>
        </div>
      </div>

      {current?.title && (
        <p className="mb-2 truncate text-sm font-medium text-gray-800" data-testid="session-title">
          {current.title}
        </p>
      )}

      {!currentSessionId && (
        <p data-testid="session-empty" className="text-sm text-gray-400">
          Start a session to keep a threaded conversation — ask follow-ups that build on prior
          answers, and return to it any time.
        </p>
      )}

      {currentSessionId && loading && messages.length === 0 && (
        <p className="text-sm text-gray-400">Loading conversation…</p>
      )}

      {currentSessionId && !loading && messages.length === 0 && (
        <p className="text-sm text-gray-400">
          No turns yet — ask your first question to start the thread.
        </p>
      )}

      {messages.length > 0 && (
        <ol data-testid="session-messages" className="space-y-3">
          {messages.map((m, i) => (
            <TurnBubble key={`${m.role}-${i}-${m.run_id ?? ''}`} message={m} />
          ))}
        </ol>
      )}
    </section>
  )
}

function TurnBubble({ message }: { message: SessionMessage }) {
  const [detail, setDetail] = useState<RunDetail | null>(null)
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isUser = message.role === 'user'

  async function toggle() {
    if (!message.run_id) return
    if (open) {
      setOpen(false)
      return
    }
    setOpen(true)
    if (detail) return
    setLoading(true)
    setError(null)
    try {
      setDetail(await getRun(message.run_id))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load run.')
    } finally {
      setLoading(false)
    }
  }

  if (isUser) {
    return (
      <li className="flex justify-end" data-testid="turn-user">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-blue-600 px-3.5 py-2 text-sm text-white">
          {message.content}
        </div>
      </li>
    )
  }

  return (
    <li className="flex flex-col items-start" data-testid="turn-assistant">
      <div className="max-w-[95%] rounded-2xl rounded-bl-sm border border-gray-200 bg-gray-50 px-3.5 py-2">
        <div className="markdown-answer text-sm text-gray-800">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {message.content || '_No answer._'}
          </ReactMarkdown>
        </div>
        {message.run_id && (
          <button
            type="button"
            data-testid="turn-view-run"
            onClick={toggle}
            aria-expanded={open}
            className="mt-1 text-xs font-medium text-blue-600 hover:text-blue-800"
          >
            {open ? 'Hide details' : 'View details'}
          </button>
        )}
      </div>
      {open && (
        <div className="mt-2 w-full">
          {loading && <p className="px-1 text-xs text-gray-400">Loading run…</p>}
          {error && (
            <p role="alert" className="px-1 text-xs text-red-600">
              {error}
            </p>
          )}
          {detail && <AnswerPanel response={detail} compact />}
        </div>
      )}
    </li>
  )
}
