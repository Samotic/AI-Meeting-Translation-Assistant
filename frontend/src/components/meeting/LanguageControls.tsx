import { ArrowLeftRight, ChevronDown } from 'lucide-react'
import { useId } from 'react'
import { cx } from '../../lib/cx'
import { LANGUAGES, isLanguageCode, selectLanguage, swapPair, type LanguagePair } from '../../lib/languages'

function LanguageSelect({
  label,
  value,
  onChange,
  disabled,
  tone,
}: {
  label: string
  value: string
  onChange: (code: string) => void
  disabled?: boolean
  tone: 'sky' | 'violet'
}) {
  const id = useId()
  return (
    <div className="min-w-0 flex-1 sm:flex-none">
      <label htmlFor={id} className="mb-1 block text-[11px] font-medium tracking-wide text-muted uppercase">
        {label}
      </label>
      <div className="relative">
        <span
          aria-hidden
          className={cx(
            'pointer-events-none absolute top-1/2 left-3 hidden -translate-y-1/2 rounded-md sm:inline px-1.5 py-0.5 font-mono text-[11px] font-semibold',
            tone === 'sky' ? 'bg-sky-400/15 text-sky-200' : 'bg-violet-400/20 text-violet-200',
          )}
        >
          {value.toUpperCase()}
        </span>
        <select
          id={id}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className="h-11 w-full appearance-none rounded-xl border border-line bg-card pr-9 pl-3 text-sm sm:pl-14 font-medium text-ink hover:border-muted/50 disabled:cursor-not-allowed disabled:opacity-60 sm:w-48"
        >
          {LANGUAGES.map((l) => (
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
}: {
  pair: LanguagePair
  onChange: (pair: LanguagePair) => void
  disabled?: boolean
}) {
  return (
    <div className="flex items-end gap-2" role="group" aria-label="Meeting languages">
      <LanguageSelect
        label="Spoken language"
        value={pair.source}
        tone="sky"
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
        disabled={disabled}
        onChange={(v) => isLanguageCode(v) && onChange(selectLanguage(pair, 'target', v))}
      />
    </div>
  )
}
