import { useEffect, useRef } from 'react'
import { usePrefersReducedMotion } from '../../hooks/usePrefersReducedMotion'

const BARS = 29

/**
 * Bars driven by the real microphone (Web Audio AnalyserNode). Without an
 * analyser, or while paused, it draws a flat, dim line so it never suggests
 * the microphone is on. Draws on a canvas: no React re-render per frame.
 *
 * `onLevel` receives the speech level (0..1) each frame; use it to move
 * other visuals, never to set React state.
 */
export function AudioReactiveWaveform({
  analyser,
  active,
  onLevel,
  className,
}: {
  analyser: AnalyserNode | null
  active: boolean
  onLevel?: (level: number) => void
  className?: string
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const levelRef = useRef(onLevel)
  const reduced = usePrefersReducedMotion()

  useEffect(() => {
    levelRef.current = onLevel
  }, [onLevel])

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    const live = active && !!analyser
    const freq = analyser ? new Uint8Array(analyser.frequencyBinCount) : null
    const smooth = new Float32Array(BARS)
    let raf = 0
    let timer: ReturnType<typeof setInterval> | undefined

    const draw = () => {
      const dpr = window.devicePixelRatio || 1
      const w = canvas.clientWidth
      const h = canvas.clientHeight
      if (!w || !h) return
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr)
        canvas.height = Math.round(h * dpr)
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)

      if (live && analyser && freq) analyser.getByteFrequencyData(freq)
      const gap = Math.max(2, w / BARS / 2.4)
      const barW = Math.max(1.5, (w - gap * (BARS - 1)) / BARS)
      const centre = (BARS - 1) / 2
      const grad = ctx.createLinearGradient(0, 0, 0, h)
      grad.addColorStop(0, 'rgba(101,217,255,0.25)')
      grad.addColorStop(0.5, 'rgba(101,217,255,1)')
      grad.addColorStop(1, 'rgba(101,217,255,0.25)')

      let sum = 0
      for (let i = 0; i < BARS; i++) {
        let v = 0
        if (live && freq) {
          // Mirror around the centre; speech lives in the lower part of the spectrum.
          const dist = Math.abs(i - centre) / centre
          const bin = Math.min(freq.length - 1, Math.floor(dist * freq.length * 0.45))
          v = Math.min(1, (freq[bin] / 255) * 1.4) * (1 - dist * 0.35)
        }
        smooth[i] = smooth[i] * 0.55 + v * 0.45
        sum += smooth[i]
        const barH = Math.max(2, smooth[i] * (h - 4))
        ctx.fillStyle = live ? grad : 'rgba(145,174,194,0.28)'
        ctx.beginPath()
        const x = i * (barW + gap)
        const y = (h - barH) / 2
        if (ctx.roundRect) ctx.roundRect(x, y, barW, barH, barW / 2)
        else ctx.rect(x, y, barW, barH)
        ctx.fill()
      }
      levelRef.current?.(live ? Math.min(1, (sum / BARS) * 1.8) : 0)
    }

    if (!live) {
      draw()
      return
    }
    if (reduced) {
      timer = setInterval(draw, 400)
    } else {
      const loop = () => {
        draw()
        raf = requestAnimationFrame(loop)
      }
      raf = requestAnimationFrame(loop)
    }
    return () => {
      cancelAnimationFrame(raf)
      if (timer) clearInterval(timer)
      levelRef.current?.(0)
    }
  }, [analyser, active, reduced])

  return <canvas ref={canvasRef} className={className} aria-hidden />
}
