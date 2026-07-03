import { test, expect } from '@playwright/test'
import { existsSync } from 'node:fs'
import path from 'node:path'

// Resolve the sample CSV: prefer the repo-root sample_data/sales.csv, else the
// fixture bundled with this slice. Both have a `revenue` and `region` column.
function salesCsvPath(): string {
  const repoSample = path.resolve(__dirname, '../../..', 'sample_data', 'sales.csv')
  if (existsSync(repoSample)) return repoSample
  return path.resolve(__dirname, 'fixtures', 'sales.csv')
}

test('rich answers: chart, sortable table, cost meter, progress, quality, history', async ({
  page,
}) => {
  await page.goto('/app/')
  await expect(page.getByRole('heading', { name: 'Analysis Console' })).toBeVisible()

  // The Phase-2 surfaces are REAL now — the cost meter and run history render
  // before any ask (they read persisted server-side state).
  await expect(page.getByTestId('cost-meter')).toBeVisible()
  await expect(page.getByTestId('run-history')).toBeVisible()

  // Upload the sample dataset.
  await page.locator('input[type="file"]').setInputFiles(salesCsvPath())
  await expect(page.getByTestId('dataset-card')).toBeVisible({ timeout: 30_000 })

  // A data-quality panel appears for the uploaded dataset.
  await expect(page.getByTestId('quality-panel')).toBeVisible({ timeout: 30_000 })

  // Ask a group-by question that should yield a chart + multi-row table.
  await page.getByTestId('question-input').fill('What is the total revenue by region?')
  await page.getByTestId('ask-button').click()

  // The live progress panel appears during the ask.
  await expect(page.getByTestId('progress-panel')).toBeVisible({ timeout: 15_000 })

  // The answer arrives.
  const panel = page.getByTestId('answer-panel')
  await expect(panel).toBeVisible({ timeout: 90_000 })
  const answerText = (await page.getByTestId('answer-text').innerText()).trim()
  expect(answerText.length).toBeGreaterThan(0)

  // A chart renders (auto-selected from chart_spec).
  await expect(page.getByTestId('chart-panel')).toBeVisible({ timeout: 15_000 })

  // The rich result table is sortable: clicking a header changes row order.
  const table = page.getByTestId('result-table')
  await expect(table).toBeVisible()
  const headers = page.getByTestId('sortable-header')
  await expect(headers.first()).toBeVisible()

  const firstColBefore = await table.locator('tbody tr td:first-child').allInnerTexts()
  // Sort by the first column (click once = asc, twice = desc) to force reorder.
  await headers.first().locator('button').click()
  await headers.first().locator('button').click()
  const firstColAfterDesc = await table.locator('tbody tr td:first-child').allInnerTexts()
  // aria-sort reflects an active sort direction on the header.
  await expect(headers.first()).toHaveAttribute('aria-sort', /ascending|descending/)
  // Order changed for a multi-row result (or the single-row result is stable).
  if (firstColBefore.length > 1) {
    expect(firstColAfterDesc.join('|')).not.toEqual(firstColBefore.join('|'))
  }

  // The cost meter shows tokens-this-query and today's running total.
  const cost = page.getByTestId('cost-meter')
  await expect(cost).toContainText('Tokens (this query)')
  await expect(cost).toContainText('Tokens today')

  // A download-derived-CSV button is available for the run.
  await expect(page.getByTestId('export-button')).toBeVisible()

  // The run now appears in the run-history list.
  await expect(page.getByTestId('run-history-list')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByTestId('run-history-item').first()).toBeVisible()
})
