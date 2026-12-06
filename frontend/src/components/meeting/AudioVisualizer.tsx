import { Mic, MicOff } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { cx } from '../../lib/cx'

function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    if (!mq) return
    const fn = () => setReduced(mq.matches)
    mq.addEventListener('change', fn)
    return () => mq.removeEventListener('change', fn)
  }, [])
  return reduced
}

const BAR_COUNT = 56

/**
 * Draws the real microphone level from an AnalyserNode. With no analyser
 * (not recording) it shows a flat line, so it never suggests the mic is on.
 */
export function AudioVisualizer({ analyser, active, label }: { analyser: AnalyserNode | null; active: boolean; label: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const levelRef = useRef<HTMLDivElement>(null)
  const reduced = usePrefersReducedMotion()

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    let raf = 0
    const data = analyser ? new Uint8Array(analyser.frequencyBinCount) : null

    const draw = () => {
      const dpr = window.devicePixelRatio || 1
      const w = canvas.clientWidth
      const h = canvas.clientHeight
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr)
        canvas.height = Math.round(h * dpr)
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)

      const gap = 3
      const barW = Math.max(2, (w - gap * (BAR_COUNT - 1)) / BAR_COUNT)
      const grad = ctx.createLinearGradient(0, 0, w, 0)
      grad.addColorStop(0, '#38BDF8')
      grad.addColorStop(0.5, '#6366F1')
      grad.addColorStop(1, '#A78BFA')

      let peak = 0
      if (analyser && data && active) analyser.getByteFrequencyData(data)
      for (let i = 0; i < BAR_COUNT; i++) {
        let v = 0
        if (analyser && data && active) {
          // Mirror around the centre and use the lower (speech) half of the spectrum.
          const centre = (BAR_COUNT - 1) / 2
          const dist = Math.abs(i - centre) / centre
          const bin = Math.min(data.length - 1, Math.floor(dist * data.length * 0.55))
          v = Math.min(1, (data[bin] / 255) * 1.35)
          peak = Math.max(peak, v)
        }
        const barH = Math.max(3, v * (h - 6))
        const x = i * (barW + gap)
        const y = (h - barH) / 2
        ctx.fillStyle = active ? grad : 'rgba(148,163,184,0.25)'
        ctx.beginPath()
        ctx.roundRect?.(x, y, barW, barH, barW / 2)
        if (!ctx.roundRect) ctx.rect(x, y, barW, barH)
        ctx.fill()
      }
      if (levelRef.current) levelRef.current.style.width = `${Math.round(peak * 100)}%`
      if (active && analyser) raf = requestAnimationFrame(draw)
    }

    if (reduced && active && analyser) {
      // Fewer updates for reduced motion.
      const id = setInterval(draw, 400)
      return () => clearInterval(id)
    }
    draw()
    return () => cancelAnimationFrame(raf)
  }, [analyser, active, reduced])

  return (
    <div className="surface-card flex items-center gap-4 px-4 py-4 sm:px-6">
      <span
        className={cx(
          'grid size-11 shrink-0 place-items-center rounded-full border',
          active ? 'border-sky-400/50 bg-sky-400/15 text-sky-200 shadow-[0_0_24px_-4px_rgba(56,189,248,.6)]' : 'border-line bg-card text-muted',
        )}
        aria-hidden
      >
        {active ? <Mic className="size-5" /> : <MicOff className="size-5" />}
      </span>
      <div className="min-w-0 flex-1">
        <canvas ref={canvasRef} className="block h-14 w-full" aria-hidden />
        <div className="mt-1 flex items-center justify-between gap-3 text-xs text-muted">
          <span>{label}</span>
          <span className="hidden h-1 w-24 overflow-hidden rounded-full bg-white/10 sm:block" aria-hidden>
            <span ref={levelRef} className="block h-full w-0 rounded-full bg-sky-400" />
          </span>
        </div>
      </div>
    </div>
  )
}
