'use client'

// Optional deep-dive switch: sets `deep_dive: true` on the next /ask for a more
// thorough, multi-angle analysis (bounded server-side).

export function DeepDiveToggle({
  enabled,
  value,
  onChange,
}: {
  enabled: boolean
  value: boolean
  onChange: (v: boolean) => void
}) {
  return (
    <label
      data-testid="deep-dive-toggle"
      className={[
        'inline-flex items-center gap-2 text-sm',
        enabled ? 'cursor-pointer text-gray-700' : 'cursor-not-allowed text-gray-400',
      ].join(' ')}
    >
      <button
        type="button"
        role="switch"
        aria-checked={value}
        aria-label="Deep-dive mode"
        disabled={!enabled}
        onClick={() => enabled && onChange(!value)}
        className={[
          'relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-1',
          value ? 'bg-blue-600' : 'bg-gray-300',
          enabled ? '' : 'opacity-50',
        ].join(' ')}
      >
        <span
          className={[
            'inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform',
            value ? 'translate-x-4' : 'translate-x-0.5',
          ].join(' ')}
        />
      </button>
      <span className="font-medium">Deep-dive</span>
      <span className="text-xs text-gray-400">multi-angle analysis</span>
    </label>
  )
}
