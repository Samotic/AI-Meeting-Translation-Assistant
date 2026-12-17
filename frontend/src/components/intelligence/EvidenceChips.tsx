import { Quote } from 'lucide-react'
import { showEvidence, sourceTime } from '../../lib/evidence'
import type { SourceRef } from '../../types/api'

/**
 * The transcript parts an item is based on. Each chip scrolls the transcript
 * to that part and highlights it; without a transcript on the page the time
 * is shown as plain text.
 */
export function EvidenceChips({ sources, label }: { sources: SourceRef[]; label: string }) {
  if (sources.length === 0) return null
  return (
    <span className="inline-flex flex-wrap items-center gap-1 align-middle" aria-label={`Evidence for: ${label}`}>
      {sources.slice(0, 4).map((s) => (
        <button
          key={s.segment_id}
          type="button"
          onClick={() => showEvidence(s.sequence_number)}
          className="inline-flex items-center gap-1 rounded-md border border-cyan/25 bg-cyan/[0.06] px-1.5 py-0.5 font-mono text-[10.5px] text-cyan/90 hover:border-cyan/50 hover:bg-cyan/10"
          title={`Show part #${s.sequence_number} in the transcript`}
          aria-label={`Show transcript part ${s.sequence_number} at ${sourceTime(s.start_ms)}`}
        >
          <Quote aria-hidden className="size-2.5" />
          {sourceTime(s.start_ms)}
        </button>
      ))}
      {sources.length > 4 && <span className="font-mono text-[10.5px] text-faint">+{sources.length - 4}</span>}
    </span>
  )
}
