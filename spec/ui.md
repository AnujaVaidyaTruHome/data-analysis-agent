# UI

Answer-first, clean, single-page web app. Next.js 15 static export (`output: 'export'`, `basePath: '/app'`, `trailingSlash: true`), served by FastAPI at **`http://localhost:8001/app/`** (the canonical run + test path — never `pnpm dev`/:3000). Replaces the skeleton `frontend/src/app/page.tsx` transform form.

**Stub discipline:** Phase 1 is visually complete. Every not-yet-real feature renders as a clearly-labelled, non-interactive placeholder with a "Coming soon" badge and muted styling — a stub must NEVER look like a bug or a failed load.

## UI Type

Web single-page app (answer-first analysis console).

## Views / Screens

### Screen: Analysis Console (single page) — Phase 1 REAL
**Purpose:** upload a file, ask a question, read the answer.

**Key elements (REAL in Phase 1):**
- **Upload zone** — drag/drop or pick a CSV/Excel → `POST /datasets`; on success shows dataset name + a compact profile (row count, column count, column list). If the file has extra sheets, a note says only the first is loaded (Phase 3).
- **Question box** — plain-English textarea + Ask button → `POST /ask`. Disabled until a dataset is loaded.
- **Answer panel (answer-first)** — the plain-English answer, prominent. Below it, a compact result preview (columns + a few rows) rendered as a simple table.
- **"View analysis code" disclosure** — collapsed by default; expands to show the recorded SQL for the run (production-trust). Real in Phase 1 (SQL is recorded).
- **Error / empty / loading states** — friendly messages (see below).

**Labelled NON-FUNCTIONAL stubs (Phase 1 — clearly marked "Coming soon"):**
- Interactive chart panel (P2)
- Rich sortable result table (P2 — P1 shows a basic preview table)
- Live progress steps + elapsed timer (P2 — P1 shows a simple spinner)
- Cost meter: tokens-this-query + running daily total (P2)
- Data-quality flags panel (P2)
- "Download cleaned/derived CSV" button (P2)
- Run history list (P2)
- Dataset Library drawer (P3)
- Sessions / follow-up thread + "return across days" (P3)
- Multi-file / multi-sheet selector (P3)
- PII masking review panel (P3)
- Deep-dive toggle (P3)
- Clarification prompt banner (P3)

Each stub is a real UI element (card/badge/disabled control) with a "Coming soon" tag so the user sees the full vision while knowing what is not yet wired.

## Error States

- **No dataset yet:** question box disabled with hint "Upload a file to begin."
- **Upload rejected (400/422):** inline red card with the server's reason; no crash.
- **Ask in progress:** Ask button shows a spinner ("Analyzing…"); input disabled.
- **Analysis failed (`status=failed`):** answer panel shows the honest "here's what I tried" message + (behind disclosure) the attempted SQL — framed as a result, not a browser error.
- **Network error:** "Network error — is the server running?" (matches skeleton pattern).

## Tech Stack

Next.js 15 + React 19 + Tailwind v4 (keep `frontend/src/app/globals.css` first two lines — `@import "tailwindcss";` and `@source "../";` — intact). Charts (Phase 2) via Recharts. E2E via Playwright (`frontend/tests/e2e/`). Build: `cd frontend && pnpm build`; served by FastAPI from `frontend/out/`.
