import { test, expect, type Page } from '@playwright/test'
import { existsSync } from 'node:fs'
import path from 'node:path'

// These specs drive the REAL running backend at http://localhost:8001/app/
// (booted by the orchestrator's gate). They cover the Phase-3 surfaces:
// sessions + follow-ups, dataset library, PII masking, clarification, deep-dive.

function fixture(name: string): string {
  return path.resolve(__dirname, 'fixtures', name)
}

function salesCsvPath(): string {
  const repoSample = path.resolve(__dirname, '../../..', 'sample_data', 'sales.csv')
  if (existsSync(repoSample)) return repoSample
  return fixture('sales.csv')
}

async function upload(page: Page, file: string) {
  await page.locator('input[type="file"]').setInputFiles(file)
  await expect(page.getByTestId('dataset-card')).toBeVisible({ timeout: 30_000 })
}

async function ask(page: Page, question: string) {
  await page.getByTestId('question-input').fill(question)
  await page.getByTestId('ask-button').click()
}

test('session thread: a follow-up question is answered in context', async ({ page }) => {
  await page.goto('/app/')
  await expect(page.getByTestId('session-thread')).toBeVisible()

  // Start a fresh session so the conversation is threaded and persistent.
  await page.getByTestId('new-session').click()
  await upload(page, salesCsvPath())

  // First turn.
  await ask(page, 'What is the total revenue by region?')
  await expect(page.getByTestId('answer-panel')).toBeVisible({ timeout: 90_000 })

  // The thread now shows the turn.
  await expect(page.getByTestId('session-messages')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByTestId('turn-user').first()).toBeVisible()

  // Follow-up that refers to the prior result — answered in context.
  await ask(page, 'Now show only the highest one.')
  await expect(page.getByTestId('answer-text')).toBeVisible({ timeout: 90_000 })

  // Multiple user turns are recorded in the thread.
  await expect(page.getByTestId('turn-user')).toHaveCount(2, { timeout: 15_000 })
})

test('library drawer lists datasets and attach works', async ({ page }) => {
  await page.goto('/app/')
  await page.getByTestId('new-session').click()
  await upload(page, salesCsvPath())

  // Open the library drawer — the just-uploaded dataset is listed.
  await page.getByTestId('open-library').click()
  await expect(page.getByTestId('library-drawer')).toBeVisible()
  await expect(page.getByTestId('library-item').first()).toBeVisible({ timeout: 15_000 })

  // Attach the first library item to the current session.
  await page.getByTestId('library-attach').first().click()
  // No error surfaces; the drawer stays usable.
  await expect(page.getByTestId('library-drawer')).toBeVisible()
})

test('PII panel shows a masked column and supports override', async ({ page }) => {
  await page.goto('/app/')
  await upload(page, fixture('customers.csv'))

  // The PII panel appears for the dataset and flags the email/phone columns.
  await expect(page.getByTestId('pii-panel')).toBeVisible({ timeout: 30_000 })
  const item = page.getByTestId('pii-item').first()
  await expect(item).toBeVisible({ timeout: 30_000 })

  // At least one masked-sample indicator is shown.
  await expect(page.getByTestId('pii-masked-sample').first()).toBeVisible()

  // Toggling the override must ACTUALLY take effect (not just show the
  // transient "Saving…" label). After the click, the button settles to the new
  // stable label — the opposite of what it was, and never "Saving…".
  const toggle = page.getByTestId('pii-toggle').first()
  const before = (await toggle.innerText()).trim()
  const target = before === 'Masked' ? 'Unmasked' : 'Masked'
  await toggle.click()
  await expect(toggle).toHaveText(target, { timeout: 15_000 })

  // And it PERSISTS across a reload (GET after PUT reflects the new masked flag).
  await page.reload()
  await expect(page.getByTestId('pii-panel')).toBeVisible({ timeout: 30_000 })
  const toggleAfter = page.getByTestId('pii-toggle').first()
  await expect(toggleAfter).toHaveText(target, { timeout: 30_000 })
})

test('clarification banner appears and resumes (when the agent asks)', async ({ page }) => {
  await page.goto('/app/')
  await page.getByTestId('new-session').click()
  await upload(page, salesCsvPath())

  // A deliberately ambiguous question may trigger the clarification gate.
  await ask(page, 'Show me the top ones.')

  // Wait for either a clarification banner OR a direct answer (the agent may
  // proceed on a best-guess). If the banner appears, resume it.
  const banner = page.getByTestId('clarify-banner')
  const answer = page.getByTestId('answer-panel')
  await expect(banner.or(answer)).toBeVisible({ timeout: 90_000 })

  if (await banner.isVisible()) {
    await expect(page.getByTestId('clarify-question')).toBeVisible()
    await page.getByTestId('clarify-input').fill('Top 3 regions by total revenue.')
    await page.getByTestId('clarify-submit').click()
    await expect(page.getByTestId('answer-panel')).toBeVisible({ timeout: 90_000 })
  }
})

test('deep-dive toggle drives a multi-angle answer', async ({ page }) => {
  await page.goto('/app/')
  await upload(page, salesCsvPath())

  // Enable deep-dive, then ask.
  const toggle = page.getByTestId('deep-dive-toggle').locator('button[role="switch"]')
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-checked', 'true')

  await ask(page, 'Give me a thorough breakdown of revenue.')
  await expect(page.getByTestId('answer-panel')).toBeVisible({ timeout: 120_000 })
  const answerText = (await page.getByTestId('answer-text').innerText()).trim()
  expect(answerText.length).toBeGreaterThan(0)
})
