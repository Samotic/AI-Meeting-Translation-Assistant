import { formatClock } from './format'

/** id of a transcript part's row in the original-speech panel. */
export const segmentAnchor = (sequence: number) => `seg-${sequence}`

/**
 * Scroll the transcript to a cited part and highlight it briefly, so the
 * reader can check an extracted item or an answer against what was said.
 * Returns false when the part is not on this page.
 */
export function showEvidence(sequence: number): boolean {
  const el = document.getElementById(segmentAnchor(sequence))
  if (!el) return false
  const reduce = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  el.scrollIntoView?.({ behavior: reduce ? 'auto' : 'smooth', block: 'center' })
  el.classList.remove('evidence-flash')
  void el.offsetWidth // restart the animation
  el.classList.add('evidence-flash')
  el.focus?.({ preventScroll: true })
  window.setTimeout(() => el.classList.remove('evidence-flash'), 2400)
  return true
}

export const sourceTime = (ms: number) => formatClock(ms)
