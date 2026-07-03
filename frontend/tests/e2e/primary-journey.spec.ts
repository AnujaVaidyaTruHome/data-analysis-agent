import { test, expect } from '@playwright/test'
import { existsSync } from 'node:fs'
import path from 'node:path'

// Resolve the sample CSV: prefer the repo-root sample_data/sales.csv if the
// backend slice provides it, otherwise fall back to the fixture bundled with
// this slice. Both have a `revenue` column.
function salesCsvPath(): string {
  const repoSample = path.resolve(__dirname, '../../..', 'sample_data', 'sales.csv')
  if (existsSync(repoSample)) return repoSample
  return path.resolve(__dirname, 'fixtures', 'sales.csv')
}

test('primary journey: upload a dataset, ask a question, read the answer + SQL', async ({
  page,
}) => {
  // 1 · The console loads and is more than a blank page: the upload zone and at
  //     least one labelled "Coming soon" stub are visible (proves stubs render).
  await page.goto('/app/')

  await expect(page.getByRole('heading', { name: 'Analysis Console' })).toBeVisible()
  await expect(page.getByTestId('upload-button')).toBeVisible()
  const stubs = page.getByTestId('coming-soon-stub')
  await expect(stubs.first()).toBeVisible()
  await expect(page.getByText('Coming soon').first()).toBeVisible()

  // 2 · Upload the sample CSV and confirm the dataset card profiles it.
  await page.locator('input[type="file"]').setInputFiles(salesCsvPath())

  const card = page.getByTestId('dataset-card')
  await expect(card).toBeVisible({ timeout: 30_000 })

  // Numeric, non-zero row count.
  const rowCountText = (await page.getByTestId('row-count').innerText()).replace(/[^\d]/g, '')
  expect(Number(rowCountText)).toBeGreaterThan(0)

  // Column list includes the revenue column.
  await expect(page.getByTestId('column-list')).toContainText('revenue')

  // 3 · Ask a question and read the answer.
  await page.getByTestId('question-input').fill('What is the total revenue?')
  await page.getByTestId('ask-button').click()

  const panel = page.getByTestId('answer-panel')
  await expect(panel).toBeVisible({ timeout: 90_000 })

  // Real, non-empty answer content.
  const answerText = (await page.getByTestId('answer-text').innerText()).trim()
  expect(answerText.length).toBeGreaterThan(0)

  // 4 · "View analysis code" reveals the recorded SQL for the run.
  await page.getByTestId('view-code-toggle').click()
  const sql = page.getByTestId('sql-code')
  await expect(sql).toBeVisible()
  const sqlText = (await sql.innerText()).toLowerCase()
  expect(sqlText).toContain('select')
  expect(sqlText).toContain('revenue')
})
