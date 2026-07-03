import { defineConfig, devices } from '@playwright/test'

// The static export is served by FastAPI at http://localhost:8001/app/.
// This is the ONLY run/test path (never `pnpm dev` / :3000). The orchestrator's
// gate boots the backend BEFORE running these tests, so there is no `webServer`
// block here — we simply drive the already-running server.
export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: [['list']],
  // Asking runs the real LangGraph agent against real Gemini — allow a few seconds.
  timeout: 90_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: 'http://localhost:8001/app/',
    trace: 'on-first-retry',
    actionTimeout: 15_000,
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
