import { ArrowLeftRight, ChevronDown } from 'lucide-react'
import { useId } from 'react'
import { cx } from '../../lib/cx'
import { LANGUAGES, isLanguageCode, selectLanguage, swapPair, type LanguagePair } from '../../lib/languages'
import type { LanguageCode } from '../../types/api'

function LanguageSelect({
  label,
  value,
  onChange,
  disabled,
  tone,
  available,
}: {
  label: string
  value: string
  onChange: (code: string) => void
  disabled?: boolean
  tone: 'sky' | 'violet'
  available: readonly LanguageCode[]
}) {
  const id = useId()
  return (
    <div className="min-w-0 flex-1">
      <label htmlFor={id} className="mb-1 block text-[11px] font-medium tracking-wide text-muted uppercase">
        {label}
      </label>
      <div className="relative">
        <select
          id={id}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className={cx(
            'h-11 w-full appearance-none rounded-xl border border-line border-l-2 bg-surface/70 pr-8 pl-3 text-sm font-medium text-ink hover:border-line-hi disabled:cursor-not-allowed disabled:opacity-60',
            tone === 'sky' ? 'border-l-cyan/70' : 'border-l-teal/70',
          )}
        >
          {LANGUAGES.filter((l) => available.includes(l.code) || l.code === value).map((l) => (
            <option key={l.code} value={l.code}>
              {l.name}
            </option>
          ))}
        </select>
        <ChevronDown aria-hidden className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-muted" />
      </div>
    </div>
  )
}

export function LanguageControls({
  pair,
  onChange,
  disabled,
  available = ['en', 'tr'],
}: {
  pair: LanguagePair
  onChange: (pair: LanguagePair) => void
  disabled?: boolean
  /** Languages the server can handle (GET /health); Persian only when it can translate it. */
  available?: readonly LanguageCode[]
}) {
  return (
    <div className="flex w-full items-end gap-2" role="group" aria-label="Meeting languages">
      <LanguageSelect
        label="Spoken language"
        value={pair.source}
        tone="sky"
        available={available}
        disabled={disabled}
        onChange={(v) => isLanguageCode(v) && onChange(selectLanguage(pair, 'source', v))}
      />
      <button
        type="button"
        onClick={() => onChange(swapPair(pair))}
        disabled={disabled}
        className="grid size-11 shrink-0 place-items-center rounded-xl border border-line bg-card text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
        aria-label="Swap languages"
        title="Swap languages"
      >
        <ArrowLeftRight aria-hidden className="size-4" />
      </button>
      <LanguageSelect
        label="Translate to"
        value={pair.target}
        tone="violet"
        available={available}
        disabled={disabled}
        onChange={(v) => isLanguageCode(v) && onChange(selectLanguage(pair, 'target', v))}
      />
    </div>
  )
}
