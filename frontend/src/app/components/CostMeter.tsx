'use client'

// Cost meter: tokens + USD for the current query, plus today's running total.
// The daily total is passed in from the page (refreshed after each ask).

import type { AskResponse, DailyCost } from '../lib/api'
import { formatNumber, formatUsd } from '../lib/format'

function Stat({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <div>
      <dt className="text-[11px] font-medium uppercase tracking-wide text-gray-400">{label}</dt>
      <dd className="text-sm font-semibold text-gray-900" title={title}>
        {value}
      </dd>
    </div>
  )
}

export function CostMeter({
  answer,
  daily,
}: {
  answer?: AskResponse | null
  daily?: DailyCost | null
}) {
  const tokensThis =
    answer && (answer.tokens_in != null || answer.tokens_out != null)
      ? (answer.tokens_in ?? 0) + (answer.tokens_out ?? 0)
      : null

  return (
    <section
      data-testid="cost-meter"
      aria-label="Cost meter"
      className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
    >
      <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-gray-400">
        Cost meter
      </h3>

      <dl className="grid grid-cols-2 gap-3">
        <Stat
          label="Tokens (this query)"
          value={tokensThis === null ? '—' : formatNumber(tokensThis)}
          title={
            answer
              ? `in ${answer.tokens_in ?? 0} · out ${answer.tokens_out ?? 0}`
              : undefined
          }
        />
        <Stat
          label="Cost (this query)"
          value={answer?.cost_usd != null ? formatUsd(answer.cost_usd) : '—'}
        />
        <Stat
          label="Tokens today"
          value={
            daily
              ? formatNumber((daily.tokens_in ?? 0) + (daily.tokens_out ?? 0))
              : '—'
          }
          title={daily ? `${daily.query_count} queries today` : undefined}
        />
        <Stat label="Cost today" value={daily ? formatUsd(daily.cost_usd) : '—'} />
      </dl>

      {daily && (
        <p className="mt-3 text-[11px] text-gray-400" data-testid="cost-query-count">
          {formatNumber(daily.query_count)} {daily.query_count === 1 ? 'query' : 'queries'} today
        </p>
      )}
    </section>
  )
}
