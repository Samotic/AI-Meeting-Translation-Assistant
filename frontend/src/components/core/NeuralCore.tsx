import { useCallback, useRef } from 'react'
import { cx } from '../../lib/cx'
import type { CoreView } from '../../lib/coreState'
import { AudioReactiveWaveform } from './AudioReactiveWaveform'

const C = 200 // centre of the 400×400 view box

/** 120 radial ticks; every tenth is longer. Built once. */
const TICKS = Array.from({ length: 120 }, (_, i) => {
  const a = (i / 120) * Math.PI * 2
  const r1 = i % 10 === 0 ? 179 : 185
  const r2 = 191
  const p = (r: number) => `${(C + Math.cos(a) * r).toFixed(2)} ${(C + Math.sin(a) * r).toFixed(2)}`
  return `M${p(r1)}L${p(r2)}`
}).join('')

/**
 * The central visual. Its state comes from `coreView()` (real meeting
 * events), the waveform from the real microphone, and the pulse fires once
 * each time a processed part arrives from the backend.
 */
export function NeuralCore({
  view,
  analyser,
  pulseKey = 0,
  className,
}: {
  view: CoreView
  analyser: AnalyserNode | null
  /** Increase it when a translated part arrives; each change plays one pulse. */
  pulseKey?: number
  className?: string
}) {
  const rootRef = useRef<HTMLDivElement>(null)
  const setLevel = useCallback((level: number) => {
    rootRef.current?.style.setProperty('--level', level.toFixed(3))
  }, [])
  const { state } = view

  return (
    <div
      ref={rootRef}
      className={cx('core relative isolate aspect-square select-none', className)}
      data-state={state}
      data-testid="neural-core"
      role="img"
      aria-label={`AI core: ${view.label}. ${view.detail}.`}
    >
      {/* Halo: brightness follows the core state, size follows the voice level. */}
      <div
        aria-hidden
        className="core-halo absolute inset-[6%] -z-10 rounded-full"
        style={{ transform: 'scale(calc(0.92 + var(--level, 0) * 0.22))', transition: 'transform 120ms linear' }}
      />

      <svg viewBox="0 0 400 400" className="core-tone absolute inset-0 size-full" aria-hidden fill="none">
        <defs>
          <linearGradient id="core-sweep" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="currentColor" stopOpacity="0" />
            <stop offset="1" stopColor="currentColor" stopOpacity="1" />
          </linearGradient>
          <radialGradient id="core-disc" cx="50%" cy="50%" r="50%">
            <stop offset="0" stopColor="#0d2133" />
            <stop offset="0.8" stopColor="#081321" />
            <stop offset="1" stopColor="#060d17" />
          </radialGradient>
        </defs>

        {/* Radar crosshair */}
        <g stroke="currentColor" strokeOpacity="0.08" strokeWidth="1">
          <path d={`M${C} 4V396M4 ${C}H396`} />
          <circle cx={C} cy={C} r="196" />
        </g>

        {/* Tick ring */}
        <g className="core-ring core-spin-rev">
          <path d={TICKS} stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.2" />
        </g>

        {/* Segmented arcs */}
        <g className="core-ring core-spin">
          <circle cx={C} cy={C} r="167" stroke="currentColor" strokeOpacity="0.55" strokeWidth="3" strokeDasharray="96 22 30 22 180 22 54 22 150 22 60 22 120 22 50 22" strokeLinecap="round" />
        </g>

        {/* Processing sweep */}
        <g className="core-ring core-sweep">
          <circle cx={C} cy={C} r="157" stroke="url(#core-sweep)" strokeWidth="2.5" strokeDasharray="160 840" strokeLinecap="round" />
        </g>

        {/* Fine dashed ring */}
        <g className="core-ring core-spin-rev">
          <circle cx={C} cy={C} r="147" stroke="currentColor" strokeOpacity="0.3" strokeWidth="1" strokeDasharray="2 6" />
        </g>

        {/* Inner rings */}
        <g className="core-ring core-breathe">
          <circle cx={C} cy={C} r="124" stroke="currentColor" strokeOpacity="0.5" strokeWidth="1.2" />
        </g>
        <circle cx={C} cy={C} r="112" fill="url(#core-disc)" stroke="currentColor" strokeOpacity="0.22" strokeWidth="1" />
      </svg>

      {pulseKey > 0 && (
        <span key={pulseKey} aria-hidden className="core-pulse pointer-events-none absolute inset-[19%] rounded-full border border-teal/70" />
      )}

      {/* Centre: live waveform and state label */}
      <div className="absolute inset-[22%] flex flex-col items-center justify-center gap-[6%] text-center">
        <AudioReactiveWaveform analyser={analyser} active={state === 'listening'} onLevel={setLevel} className="h-[30%] w-[78%]" />
        <div>
          <p className="core-tone font-mono text-[11px] font-semibold tracking-[0.22em] uppercase sm:text-[13px]" data-testid="core-label">
            {view.label}
          </p>
          <p className="mt-1 max-w-[13rem] text-[11px] leading-snug text-muted sm:text-xs">{view.detail}</p>
        </div>
      </div>
    </div>
  )
}
