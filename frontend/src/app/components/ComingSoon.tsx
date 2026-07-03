// Labelled, non-functional Phase 2 / Phase 3 placeholders.
//
// Each renders as a real, visibly-muted UI element with a "Coming soon" badge so
// the user sees the full product vision while knowing exactly what is not yet
// wired. A stub must NEVER look like a bug or a failed load: no error styling, no
// clickable-but-broken controls (aria-disabled + tabIndex -1).

export function ComingSoonBadge({ phase }: { phase: 'P2' | 'P3' }) {
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full bg-gray-100 px-2 py-0.5 text-[11px] font-medium text-gray-500 ring-1 ring-inset ring-gray-200"
      aria-label={`Coming soon in phase ${phase === 'P2' ? '2' : '3'}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-gray-400" aria-hidden="true" />
      Coming soon
    </span>
  )
}

function StubCard({
  title,
  phase,
  children,
}: {
  title: string
  phase: 'P2' | 'P3'
  children: React.ReactNode
}) {
  return (
    <div
      data-testid="coming-soon-stub"
      aria-disabled="true"
      tabIndex={-1}
      className="select-none rounded-xl border border-dashed border-gray-200 bg-gray-50/60 p-4 opacity-80"
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-gray-500">{title}</h3>
        <ComingSoonBadge phase={phase} />
      </div>
      <div className="text-xs leading-relaxed text-gray-400">{children}</div>
    </div>
  )
}

interface Stub {
  title: string
  phase: 'P2' | 'P3'
  blurb: string
}

const PHASE_2_STUBS: Stub[] = [
  { title: 'Interactive chart', phase: 'P2', blurb: 'Auto-chart the result — bar, line and pie, zoom and hover.' },
  { title: 'Rich sortable table', phase: 'P2', blurb: 'Sort, filter and paginate the full result set.' },
  { title: 'Live progress steps', phase: 'P2', blurb: 'Watch each analysis step stream in with an elapsed timer.' },
  { title: 'Cost meter', phase: 'P2', blurb: 'Tokens for this query plus your running daily total.' },
  { title: 'Data-quality flags', phase: 'P2', blurb: 'Nulls, duplicates and outliers surfaced per column.' },
  { title: 'Download derived CSV', phase: 'P2', blurb: 'Export the full result or save it as a new dataset.' },
  { title: 'Run history', phase: 'P2', blurb: 'Revisit every question and answer, newest first.' },
]

const PHASE_3_STUBS: Stub[] = [
  { title: 'Dataset library', phase: 'P3', blurb: 'Browse uploads and derived tables in a drawer.' },
  { title: 'Sessions & follow-ups', phase: 'P3', blurb: 'Keep a threaded conversation and return to it across days.' },
  { title: 'Multi-file / multi-sheet', phase: 'P3', blurb: 'Analyse several files and pick a sheet to join across.' },
  { title: 'PII masking review', phase: 'P3', blurb: 'Review and override which columns are masked before analysis.' },
  { title: 'Deep-dive mode', phase: 'P3', blurb: 'Let the agent explore further and propose next questions.' },
  { title: 'Clarification prompts', phase: 'P3', blurb: 'The agent asks a follow-up when a question is ambiguous.' },
]

export function ComingSoonSidebar() {
  return (
    <aside className="space-y-6" aria-label="Upcoming features">
      <section>
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-gray-400">
          Phase 2 · coming soon
        </h2>
        <div className="space-y-3">
          {PHASE_2_STUBS.map(s => (
            <StubCard key={s.title} title={s.title} phase={s.phase}>
              {s.blurb}
            </StubCard>
          ))}
        </div>
      </section>
      <section>
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-gray-400">
          Phase 3 · coming soon
        </h2>
        <div className="space-y-3">
          {PHASE_3_STUBS.map(s => (
            <StubCard key={s.title} title={s.title} phase={s.phase}>
              {s.blurb}
            </StubCard>
          ))}
        </div>
      </section>
    </aside>
  )
}
