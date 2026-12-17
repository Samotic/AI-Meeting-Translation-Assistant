import { ArrowRight } from 'lucide-react'

export function LanguageBadge({ code, tone = 'sky' }: { code: string; tone?: 'sky' | 'violet' }) {
  return (
    <span
      className={
        tone === 'sky'
          ? 'rounded-md bg-cyan/12 px-1.5 py-0.5 font-mono text-[11px] font-semibold tracking-wide text-cyan'
          : 'rounded-md bg-teal/15 px-1.5 py-0.5 font-mono text-[11px] font-semibold tracking-wide text-teal'
      }
    >
      {code.toUpperCase()}
    </span>
  )
}

export function LanguagePairBadge({ source, target }: { source: string; target: string }) {
  return (
    <span className="inline-flex items-center gap-1.5" aria-label={`${source.toUpperCase()} to ${target.toUpperCase()}`}>
      <LanguageBadge code={source} />
      <ArrowRight aria-hidden className="size-3.5 text-muted" />
      <LanguageBadge code={target} tone="violet" />
    </span>
  )
}
