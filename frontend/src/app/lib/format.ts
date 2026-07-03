// Number + date formatting helpers.
//
// Phase-1 answers leaked raw float tails like `7999.999999999999`. We format
// every number we render (table cells, chart axes/tooltips, cost meter) with
// thousands separators and sensible rounding — integers with no decimals,
// non-integers to at most 2 decimals — while keeping the honest raw value
// available for a title/tooltip on hover.

const INT_FMT = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const DEC_FMT = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

/** Parse a value into a finite number, or null if it isn't numeric. */
export function toNumber(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (trimmed === '') return null
    // Reject things that merely start with a digit but aren't pure numbers
    // (e.g. "2024-01-01", "12 items") so dates/labels stay untouched.
    const n = Number(trimmed)
    return Number.isFinite(n) && /^-?\d*\.?\d+(e-?\d+)?$/i.test(trimmed) ? n : null
  }
  return null
}

/** Clean human display for a number: `8000` → "8,000", `7999.9999` → "8,000.00". */
export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return String(value)
  return Number.isInteger(value) ? INT_FMT.format(value) : DEC_FMT.format(value)
}

/**
 * Best-effort cell formatting: numeric-looking values get cleaned up, everything
 * else (dates, labels, nulls) is passed through untouched.
 */
export function formatCell(value: unknown): string {
  if (value === null || value === undefined) return '—'
  const n = toNumber(value)
  if (n !== null) return formatNumber(n)
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** The honest, unrounded value for a hover title (only when it differs). */
export function rawTitle(value: unknown): string | undefined {
  const n = toNumber(value)
  if (n === null) return undefined
  const s = String(value)
  return s === formatNumber(n) ? undefined : s
}

/** Compact currency for the cost meter. */
export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '$0.00'
  // Costs are tiny — show up to 4 decimals so sub-cent totals are visible.
  return `$${value.toLocaleString('en-US', {
    minimumFractionDigits: value < 0.01 ? 4 : 2,
    maximumFractionDigits: 4,
  })}`
}

/** Human timestamp for run-history rows. */
export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return ''
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return String(value)
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}
