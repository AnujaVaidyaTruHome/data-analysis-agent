'use client'

// Auto-selected interactive chart from the ask response `chart_spec`.
// Renders ONLY when a usable chart_spec is present — a missing/`none` spec means
// "table only", not a bug, so we render nothing.

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { AskResult, ChartSpec } from '../lib/api'
import { formatNumber, toNumber } from '../lib/format'

const COLORS = ['#2563eb', '#16a34a', '#d97706', '#db2777', '#7c3aed', '#0891b2', '#dc2626', '#65a30d']

/** Turn array-rows aligned to columns into keyed objects Recharts can read. */
function toRecords(result: AskResult): Record<string, unknown>[] {
  const { columns, rows } = result
  return rows.map(row => {
    const rec: Record<string, unknown> = {}
    if (Array.isArray(row)) {
      columns.forEach((c, i) => {
        rec[c] = row[i]
      })
    } else if (row && typeof row === 'object') {
      Object.assign(rec, row as Record<string, unknown>)
    }
    return rec
  })
}

/** Coerce numeric-looking cells to real numbers so axes/tooltips are clean. */
function numericField(records: Record<string, unknown>[], key: string): Record<string, unknown>[] {
  return records.map(r => {
    const n = toNumber(r[key])
    return n === null ? r : { ...r, [key]: n }
  })
}

const axisTick = { fontSize: 12, fill: '#6b7280' }
const tooltipFmt = (value: unknown) => {
  const n = toNumber(value)
  return n === null ? String(value) : formatNumber(n)
}

export function Chart({
  chartSpec,
  result,
}: {
  chartSpec?: ChartSpec | null
  result?: AskResult | null
}) {
  if (!chartSpec || chartSpec.type === 'none' || !result || !result.rows?.length) return null

  const x = chartSpec.x ?? result.columns[0]
  const y = chartSpec.y ?? result.columns[1]
  if (!x || !y) return null

  let records = toRecords(result)
  records = numericField(records, y)
  if (chartSpec.type === 'scatter') records = numericField(records, x)

  // Nothing plottable → don't pretend.
  const hasNumbers = records.some(r => toNumber(r[y]) !== null)
  if (!hasNumbers) return null

  const title =
    chartSpec.type === 'pie'
      ? `${y} by ${x}`
      : chartSpec.type === 'scatter'
        ? `${y} vs ${x}`
        : `${y} by ${x}`

  return (
    <div data-testid="chart-panel" className="mt-5">
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-gray-400">Chart</h3>
      <div
        className="rounded-lg border border-gray-200 bg-white p-3"
        role="img"
        aria-label={`${chartSpec.type} chart: ${title}`}
        data-chart-type={chartSpec.type}
      >
        <ResponsiveContainer width="100%" height={280}>
          {chartSpec.type === 'line' ? (
            <LineChart data={records} margin={{ top: 8, right: 16, bottom: 8, left: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" />
              <XAxis dataKey={x} tick={axisTick} />
              <YAxis tick={axisTick} tickFormatter={v => formatNumber(v)} width={72} />
              <Tooltip formatter={tooltipFmt} />
              <Line type="monotone" dataKey={y} stroke={COLORS[0]} strokeWidth={2} dot={false} />
            </LineChart>
          ) : chartSpec.type === 'pie' ? (
            <PieChart>
              <Tooltip formatter={tooltipFmt} />
              <Legend />
              <Pie data={records} dataKey={y} nameKey={x} outerRadius={100} label>
                {records.map((_, i) => (
                  <Cell key={i} fill={COLORS[i % COLORS.length]} />
                ))}
              </Pie>
            </PieChart>
          ) : chartSpec.type === 'scatter' ? (
            <ScatterChart margin={{ top: 8, right: 16, bottom: 8, left: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" />
              <XAxis dataKey={x} name={x} tick={axisTick} tickFormatter={v => formatNumber(v)} />
              <YAxis dataKey={y} name={y} tick={axisTick} tickFormatter={v => formatNumber(v)} width={72} />
              <Tooltip formatter={tooltipFmt} cursor={{ strokeDasharray: '3 3' }} />
              <Scatter data={records} fill={COLORS[0]} />
            </ScatterChart>
          ) : (
            <BarChart data={records} margin={{ top: 8, right: 16, bottom: 8, left: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f3f4f6" />
              <XAxis dataKey={x} tick={axisTick} />
              <YAxis tick={axisTick} tickFormatter={v => formatNumber(v)} width={72} />
              <Tooltip formatter={tooltipFmt} cursor={{ fill: '#f9fafb' }} />
              <Bar dataKey={y} radius={[4, 4, 0, 0]}>
                {records.map((_, i) => (
                  <Cell key={i} fill={COLORS[i % COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  )
}
